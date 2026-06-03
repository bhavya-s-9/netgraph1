"""gNMI / OpenConfig update → NormalizedAlarm.

Per `docs_netgraph/03-transport_contracts.md` § "Sim → Ingest: gNMI" and
ADR-0018 (Ericsson NFs surface via the gNMI/Prometheus channel rather than
syslog). The forwarder posts one or more update records:

    { "device":   "PE-FRA-03",
      "path":     "/interfaces/interface[name=Gig0/0/1]/state/oper-status",
      "value":    "DOWN",
      "ts":       "..." }

Only path leaves that imply alarm transitions are converted:
- oper-status DOWN / UP                  → interface_down / interface_up
- BGP session-state IDLE / ESTABLISHED   → bgp_session_drop / bgp_established
- 5G NF specific paths                   → amf_overload, smf_session_failure, ...

Other paths (counters) flow to the historian instead — see
`src/ingest/historian.py`.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Final

from src.ingest.types import NormalizedAlarm, Severity
from src.sim.scenarios.primacy import PRIMACY_TABLE

_INTERFACE_OPER_RE: Final[re.Pattern[str]] = re.compile(
    r"^/interfaces/interface\[name=(?P<name>[^]]+)\]/state/oper-status$"
)
_BGP_STATE_RE: Final[re.Pattern[str]] = re.compile(
    r"^/network-instances/network-instance\[name=(?P<ni>[^]]+)\]/"
    r"protocols/protocol\[identifier=BGP\]/bgp/"
    r"neighbors/neighbor\[neighbor-address=(?P<peer>[^]]+)\]/state/session-state$"
)
_AMF_OVERLOAD_RE: Final[re.Pattern[str]] = re.compile(
    r"^/5gc/amf\[id=(?P<id>[^]]+)\]/state/overload$"
)
_SMF_SESSION_FAIL_RE: Final[re.Pattern[str]] = re.compile(
    r"^/5gc/smf\[id=(?P<id>[^]]+)\]/state/session-failure-rate$"
)
_UPF_DROP_RE: Final[re.Pattern[str]] = re.compile(
    r"^/5gc/upf\[id=(?P<id>[^]]+)\]/state/gtp-u-drops-per-sec$"
)
_SLICE_BREACH_RE: Final[re.Pattern[str]] = re.compile(
    r"^/5gc/network-slices/slice\[snssai=(?P<snssai>[^]]+)\]/state/qos-violation$"
)


def _severity_from_primacy(primacy: int) -> Severity:
    if primacy >= 80:
        return "critical"
    if primacy >= 50:
        return "high"
    if primacy >= 30:
        return "medium"
    return "low"


# Sequence of (regex, on_truthy_or_state, fixed_interface_extractor).
_TRUTHY_RULES: Final[tuple[tuple[re.Pattern[str], str], ...]] = (
    (_AMF_OVERLOAD_RE,      "amf_overload"),
    (_SMF_SESSION_FAIL_RE,  "smf_session_failure"),
    (_UPF_DROP_RE,          "upf_dataplane_drop"),
    (_SLICE_BREACH_RE,      "network_slice_breach"),
)


def _resolve_oper_status(path: str, value: Any) -> tuple[str, str | None] | None:
    m = _INTERFACE_OPER_RE.match(path)
    if not m:
        return None
    v = str(value).upper()
    if v == "DOWN":
        return "interface_down", m.group("name")
    if v == "UP":
        return "interface_up", m.group("name")
    return None


def _resolve_bgp_state(path: str, value: Any) -> tuple[str, str | None] | None:
    if not _BGP_STATE_RE.match(path):
        return None
    v = str(value).upper()
    if v in ("IDLE", "ACTIVE", "CONNECT"):
        return "bgp_session_drop", None
    if v == "ESTABLISHED":
        return "bgp_established", None
    return None


def _resolve_truthy(path: str, value: Any) -> tuple[str, str | None] | None:
    for pattern, alarm_type in _TRUTHY_RULES:
        if pattern.match(path) and _is_truthy(value):
            return alarm_type, None
    return None


def _resolve(path: str, value: Any) -> tuple[str, str | None] | None:
    """Map (path, value) → (alarm_type, interface). None ⇒ not an alarm."""
    for resolver in (_resolve_oper_status, _resolve_bgp_state, _resolve_truthy):
        result = resolver(path, value)
        if result is not None:
            return result
    return None


def _is_truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, int | float):
        return value != 0
    if isinstance(value, str):
        return value.strip().lower() not in {"", "0", "false", "no"}
    return value is not None


def normalize_gnmi_update(
    update: dict[str, Any],
    *,
    received_at: datetime | None = None,
    tenant_id: str | None = None,
) -> NormalizedAlarm | None:
    """Map one gNMI update to a NormalizedAlarm or None for non-alarm leaves."""
    device = update.get("device")
    path = update.get("path")
    if not device or not path:
        return None
    resolved = _resolve(str(path), update.get("value"))
    if resolved is None:
        return None
    alarm_type, interface = resolved
    primacy = PRIMACY_TABLE.get(alarm_type, 0)
    return NormalizedAlarm.new(
        device=str(device),
        alarm_type=alarm_type,
        severity=_severity_from_primacy(primacy),
        primacy=primacy,
        interface=interface,
        source_protocol="gnmi",
        probable_cause=str(path),
        raw_payload={"path": path, "value": update.get("value")},
        tenant_id=tenant_id,
        detected_at=received_at,
    )


__all__ = ["normalize_gnmi_update"]
