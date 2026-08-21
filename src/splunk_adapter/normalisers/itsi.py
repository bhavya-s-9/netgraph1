"""ITSI notable normaliser — distinct composite-event path.

ITSI episodes already collapse thousands of underlying syslog/SNMP events into
one composite. Ingesting them as raw events doubles correlation work, so we
keep `composite=True` and carry `underlying_event_ids` from the notable payload.
The notable's `entity` field tells us which device/site the composite is about.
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

_VALID_SEVERITIES = {"debug", "info", "notice", "warning", "error", "critical"}


def _severity(raw: str) -> Severity:
    s = (raw or "").strip().lower()
    if s in _VALID_SEVERITIES:
        return s  # type: ignore[return-value]
    return "warning"


def _occurred_at(raw: dict[str, Any]) -> datetime:
    t = raw.get("time")
    if isinstance(t, int | float):
        return datetime.fromtimestamp(float(t), tz=UTC)
    return datetime.now(UTC)


def normalise_itsi(raw: dict[str, Any]) -> TwinEvent:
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
    # Most notables are correlation; a few are per-entity (flapping interface).
    if facility == "CORRELATION":
        category: Category = "correlation"
    elif facility == "NETWORK":
        category = "interface"
    else:
        category = "unknown"

    code = str(body.get("code", "ITSI_NOTABLE"))
    severity = _severity(str(body.get("severity", "")))

    interface = body.get("interface")
    if interface is not None and not isinstance(interface, str):
        interface = str(interface)

    underlying = body.get("underlying_event_ids") or []
    if not isinstance(underlying, list):
        underlying = []

    promoted = {"severity", "facility", "code", "message", "interface", "underlying_event_ids"}
    attrs: dict[str, Any] = {k: v for k, v in body.items() if k not in promoted}

    return TwinEvent(
        occurred_at=_occurred_at(raw),
        source="itsi_notable",
        sourcetype=sourcetype,
        device=host,
        site=derive_site(host),
        interface=interface,
        severity=severity,
        code=code,
        category=category,
        message=str(body.get("message", "")),
        attrs=attrs,
        composite=True,
        underlying_event_ids=[str(x) for x in underlying],
    )
