"""SOAR / Phantom normaliser — playbook action results.

SOAR fires when a Splunk-or-ITSI alert triggered an automated playbook
(e.g. quarantine an interface, run a diagnostic). We tag these as `security`
category by default — they're not raw faults, they're response artefacts that
the mitigation agent needs to be aware of (don't propose a remediation if one
already ran).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from src.splunk_adapter.models import (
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
    # SOAR results default to info when the action succeeded, warning otherwise.
    return "info"


def _occurred_at(raw: dict[str, Any]) -> datetime:
    t = raw.get("time")
    if isinstance(t, int | float):
        return datetime.fromtimestamp(float(t), tz=UTC)
    return datetime.now(UTC)


def normalise_soar(raw: dict[str, Any]) -> TwinEvent:
    if not isinstance(raw, dict):
        raise NormalisationError("payload not a dict")
    host = raw.get("host", "soar")
    sourcetype = raw.get("sourcetype")
    body = raw.get("event")
    if not isinstance(host, str) or not isinstance(sourcetype, str):
        raise NormalisationError("missing host or sourcetype")
    if not isinstance(body, dict):
        raise NormalisationError("missing event body")

    code = str(body.get("action_name") or body.get("code") or "SOAR_ACTION")
    status = str(body.get("status", "")).lower()
    severity: Severity = "warning" if status in ("failed", "error", "timeout") else _severity(
        str(body.get("severity", ""))
    )

    target_device = str(body.get("target_device") or body.get("entity") or host)
    interface = body.get("interface")
    if interface is not None and not isinstance(interface, str):
        interface = str(interface)

    underlying = body.get("triggering_event_ids") or []
    if not isinstance(underlying, list):
        underlying = []

    promoted = {
        "severity",
        "code",
        "message",
        "interface",
        "target_device",
        "triggering_event_ids",
    }
    attrs: dict[str, Any] = {k: v for k, v in body.items() if k not in promoted}

    return TwinEvent(
        occurred_at=_occurred_at(raw),
        source="soar_action",
        sourcetype=sourcetype,
        device=target_device,
        site=derive_site(target_device),
        interface=interface,
        severity=severity,
        code=code,
        category="security",
        message=str(body.get("message", "")),
        attrs=attrs,
        composite=True,
        underlying_event_ids=[str(x) for x in underlying],
    )
