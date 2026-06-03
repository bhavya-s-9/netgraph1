"""SNMP trap → NormalizedAlarm.

Per `docs_netgraph/03-transport_contracts.md` § "Sim → Ingest: SNMP traps".
The forwarder POSTs a small JSON envelope:

    { "trap_oid": "1.3.6.1.6.3.1.1.5.3",
      "varbinds": {...},
      "source_hostname": "PE-FRA-03",
      "received_at": "..." }

We reverse-look up the OID against vendor MODEL.snmp_oids to recover the
canonical alarm type. Unknown OIDs become `vendor_<oid>` evidence-only
records (primacy 0).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Final

from src.ingest.types import NormalizedAlarm, Severity
from src.sim.scenarios.primacy import PRIMACY_TABLE
from src.sim.vendors import all_vendor_models

# Canonical OID-key → primacy alarm type. The OID-key is the dict key under
# `VendorModel.snmp_oids` (e.g. "interface_down").
_OID_KEY_TO_ALARM: Final[dict[str, str]] = {
    "interface_down":          "interface_down",
    "interface_up":            "interface_up",
    "bgp_backward_transition": "bgp_session_drop",
    "bgp_established":         "bgp_established",
    "ospf_nbr_state_change":   "ospf_adjacency_loss",
    "isis_adjacency_change":   "isis_adjacency_loss",
    "linecard_status_change":  "linecard_down",
    "power_supply_change":     "psu_fail",
    "thermal_status_change":   "thermal_warn",
    "fan_status_change":       "fan_fail",
    "mpls_te_tunnel_down":     "lsp_down",
    "mpls_ldp_session_down":   "ldp_session_drop",
    "optical_low_power":       "transceiver_low_power",
    "memory_pool_low":         "memory_exhaustion",
    "config_change":           "config_drift",
    "cold_start":              "device_reachable",
    "warm_start":              "device_reachable",
    "authentication_failure":  "unauthorized_access_attempt",
}


def _build_oid_index() -> dict[str, tuple[str, str]]:
    """Reverse map: (oid → (vendor_id, oid_key))."""
    out: dict[str, tuple[str, str]] = {}
    for model in all_vendor_models():
        for key, oid in model.snmp_oids.items():
            if oid not in out:
                out[oid] = (model.vendor_id, key)
    return out


_OID_INDEX: Final[dict[str, tuple[str, str]]] = _build_oid_index()


def _alarm_type_from_oid(oid: str) -> tuple[str, str | None]:
    """Return (alarm_type, vendor_id)."""
    hit = _OID_INDEX.get(oid)
    if hit is None:
        return f"vendor_oid_{oid.replace('.', '_')}", None
    vendor_id, oid_key = hit
    canonical = _OID_KEY_TO_ALARM.get(oid_key, oid_key)
    return canonical, vendor_id


def _severity_from_alarm(alarm_type: str) -> Severity:
    primacy = PRIMACY_TABLE.get(alarm_type, 0)
    if primacy >= 80:
        return "critical"
    if primacy >= 50:
        return "high"
    if primacy >= 30:
        return "medium"
    return "low"


def normalize_snmp_trap(
    trap: dict[str, Any],
    *,
    received_at: datetime | None = None,
    tenant_id: str | None = None,
) -> NormalizedAlarm | None:
    """Convert one trap envelope into a NormalizedAlarm.

    Expected keys: `trap_oid`, `varbinds`, `source_hostname`.
    Returns None when the envelope misses required fields.
    """
    oid = trap.get("trap_oid")
    hostname = trap.get("source_hostname")
    if not oid or not hostname:
        return None
    alarm_type, vendor_id = _alarm_type_from_oid(str(oid))
    primacy = PRIMACY_TABLE.get(alarm_type, 0)
    severity = _severity_from_alarm(alarm_type)
    varbinds = dict(trap.get("varbinds") or {})
    interface = (
        varbinds.get("ifName")
        or varbinds.get("tmnxPortName")
        or varbinds.get("interface")
    )
    if interface is None or isinstance(interface, str):
        iface: str | None = interface
    else:
        iface = str(interface)
    return NormalizedAlarm.new(
        device=str(hostname),
        alarm_type=alarm_type,
        severity=severity,
        primacy=primacy,
        interface=iface,
        source_protocol="snmp",
        probable_cause=str(oid),
        raw_payload={
            "vendor": vendor_id or "unknown",
            "trap_oid": str(oid),
            "varbinds": varbinds,
        },
        tenant_id=tenant_id,
        detected_at=received_at,
    )


__all__ = ["normalize_snmp_trap"]
