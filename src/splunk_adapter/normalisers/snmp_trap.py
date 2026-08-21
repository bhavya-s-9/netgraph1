"""SNMP-trap normaliser — hardware, optical, environmental, license traps."""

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

_FACILITY_CATEGORY: dict[str, Category] = {
    "OPTICAL": "optical",
    "SYSTEM": "hardware",
    "ENVMON": "hardware",
    "LICENSE": "license",
}

_VALID_SEVERITIES = {"debug", "info", "notice", "warning", "error", "critical"}


def _severity(raw: str) -> Severity:
    s = (raw or "").strip().lower()
    if s in _VALID_SEVERITIES:
        return s  # type: ignore[return-value]
    return "info"


def _occurred_at(raw: dict[str, Any]) -> datetime:
    t = raw.get("time")
    if isinstance(t, int | float):
        return datetime.fromtimestamp(float(t), tz=UTC)
    return datetime.now(UTC)


def normalise_snmp_trap(raw: dict[str, Any]) -> TwinEvent:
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
    category: Category = _FACILITY_CATEGORY.get(facility, "unknown")
    code = str(body.get("code", "UNKNOWN"))
    severity = _severity(str(body.get("severity", "")))

    interface = body.get("interface")
    if interface is not None and not isinstance(interface, str):
        interface = str(interface)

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
