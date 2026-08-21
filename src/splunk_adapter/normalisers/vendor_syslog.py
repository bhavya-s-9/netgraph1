"""Vendor syslog normaliser — Cisco IOS-XR / IOS, Juniper JUNOS, Nokia SR-OS.

All four vendors emit similar HEC envelopes: host = device, event.code carries
the platform error mnemonic, event.facility groups by subsystem. We map facility
to a coarser category so downstream agents don't have to know vendor vocab.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from src.splunk_adapter.models import (
    Category,
    NormalisationError,
    Severity,
    TwinEvent,
    derive_site,
)

# Facility -> category mapping. Anything unmapped falls to "unknown" rather
# than guessing; downstream rules should not silently misclassify.
_FACILITY_CATEGORY: dict[str, Category] = {
    # Routing protocols
    "ROUTING-BGP": "routing",
    "ISIS": "routing",
    "OSPF": "routing",
    "RPD": "routing",  # JUNOS routing process daemon
    # Interfaces / link layer
    "LINK": "interface",
    "LINEPROTO": "interface",
    "BUNDLEMGR": "interface",
    # MPLS / SR
    "MPLS-TE": "mpls",
    "SR-POLICY": "sr_policy",
    # BFD straddles routing/interface; treat as interface (data-plane liveness).
    "BFD": "interface",
}

_VALID_SEVERITIES = {"debug", "info", "notice", "warning", "error", "critical"}


def _severity(raw: str) -> Severity:
    s = (raw or "").strip().lower()
    if s in _VALID_SEVERITIES:
        return s  # type: ignore[return-value]
    if s in ("warn",):
        return "warning"
    if s in ("err", "fault"):
        return "error"
    return "info"


def _occurred_at(raw: dict[str, Any]) -> datetime:
    """Splunk HEC `time` is unix seconds (float). Default to now if missing."""
    t = raw.get("time")
    if isinstance(t, int | float):
        return datetime.fromtimestamp(float(t), tz=UTC)
    return datetime.now(UTC)


def normalise_vendor_syslog(raw: dict[str, Any]) -> TwinEvent:
    if not isinstance(raw, dict):
        raise NormalisationError("payload not a dict")
    host = raw.get("host")
    sourcetype = raw.get("sourcetype")
    body = raw.get("event")
    if not isinstance(host, str) or not isinstance(sourcetype, str):
        raise NormalisationError("missing host or sourcetype")
    if not isinstance(body, dict):
        raise NormalisationError("missing event body")

    facility = str(body.get("facility", "")).upper()
    code = str(body.get("code", "UNKNOWN"))
    severity = _severity(str(body.get("severity", "")))
    category: Category = _FACILITY_CATEGORY.get(facility, "unknown")

    interface = body.get("interface")
    if interface is not None and not isinstance(interface, str):
        interface = str(interface)

    # Keep all body fields in attrs; drop ones we promoted to top level.
    promoted = {"severity", "facility", "code", "message", "interface"}
    attrs: dict[str, Any] = {k: v for k, v in body.items() if k not in promoted}

    return TwinEvent(
        occurred_at=_occurred_at(raw),
        source="splunk_webhook",
        sourcetype=sourcetype,
        device=host,
        site=derive_site(host),
        interface=interface,
        severity=severity,
        code=code,
        category=category,
        message=str(body.get("message", "")),
        attrs=attrs,
    )
