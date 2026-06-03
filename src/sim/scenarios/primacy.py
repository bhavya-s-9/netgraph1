"""Primacy table — alarm-type → primacy value.

Source: `docs_netgraph/02-primacy_table.md`. The Ingest correlator (Iter 3)
uses this to elect the headline alarm within a Situation cluster. Catalogue
cascade entries also reference these values directly; this module is the
authoritative lookup.

Per ADR-0011 + maintenance principle in `02-primacy_table.md`: once
assigned, a primacy value does not change.
"""

from __future__ import annotations

from typing import Final

# Primacy 95 — physical optical degradation; preempts interface_down.
PRIMACY_TABLE: Final[dict[str, int]] = {
    # 95
    "transceiver_low_power": 95,
    "transceiver_removed": 95,
    # 90 — physical L1/L2 root for link faults
    "interface_down": 90,
    "roadm_optical_loss": 90,
    "optical_signal_loss": 90,
    # 85 — platform / device-level
    "device_unreachable": 85,
    "chassis_degraded": 85,
    "thermal_critical": 85,
    # 80
    "psu_fail": 80,
    "hypervisor_unreachable": 80,
    # 78
    "thermal_warn": 78,
    "transceiver_low_power_warning": 78,
    # 75
    "fan_fail": 75,
    # 70
    "linecard_down": 70,
    "nrf_unavailable": 70,
    # 65
    "memory_exhaustion": 65,
    "mpls_label_exhaustion": 65,
    # 60
    "lsp_down": 60,
    "amp_gain_fault": 60,
    "amplifier_gain_fault": 60,
    "bgp_rpki_invalid": 60,
    "bpdu_guard_triggered": 60,
    "unauthorized_commit": 60,
    # 55
    "bgp_session_drop": 55,
    "ldp_session_drop": 55,
    "rsvp_session_fail": 55,
    # 50
    "ospf_adjacency_loss": 50,
    "ospf_lsa_flood": 50,
    "ddos_detected": 50,
    "arp_spoofing": 50,
    "syn_flood": 50,
    "login_fail_spike": 50,
    "unauthorized_access_attempt": 50,
    "mac_table_overflow": 50,
    "amf_overload": 50,
    "smf_session_fail": 50,
    "upf_dataplane_drop": 60,    # ↑ per fault_id consistency with cascade docs
    "vnf_unreachable": 50,
    "prefix_leak_detected": 50,
    # 45
    "isis_adjacency_loss": 45,
    "lacp_member_down": 45,
    "ausf_auth_fail_rate": 45,
    # 40
    "mac_flapping": 40,
    "vlan_mismatch": 40,
    # 35
    "stp_topology_change": 35,
    "isis_metric_mismatch": 35,
    # 30
    "bgp_lost": 30,
    "slice_sla_breach": 30,
    "bgp_flapping": 30,
    # 25
    "route_loop_detected": 25,
    "bgp_dampened": 25,
    "blackhole_detected": 25,
    # 20
    "interface_congestion": 20,
    "qos_drops": 20,
    "buffer_overrun": 20,
    "jitter_spike": 20,
    "te_reoptimization": 20,
    "vnf_resource_throttle": 20,
    "wavelength_drift": 20,
    # 15
    "high_cpu": 15,
    "vnf_memory_trend": 15,
    "config_drift_detected": 15,
    "bgp_queue_depth_growing": 15,
    # 5 — recoveries (never headline)
    "interface_up": 5,
    "bgp_established": 5,
    "bgp_stable": 5,
    "bgp_undampened": 5,
    "ospf_adjacency_up": 5,
    "ospf_normal": 5,
    "isis_adjacency_up": 5,
    "isis_metric_consistent": 5,
    "lsp_up": 5,
    "lacp_member_up": 5,
    "mac_stable": 5,
    "mac_table_normal": 5,
    "transceiver_recovered": 5,
    "transceiver_present": 5,
    "psu_recovered": 5,
    "fan_recovered": 5,
    "thermal_normal": 5,
    "route_normal": 5,
    "service_restored": 5,
    "device_reachable": 5,
    "bgp_rpki_valid": 5,
    "linecard_up": 5,
    "stp_converged": 5,
    "vlan_consistent": 5,
    "qos_normal": 5,
    "buffer_normal": 5,
    "jitter_normal": 5,
    "utilisation_normal": 5,
    "cpu_normal": 5,
    "memory_normal": 5,
    "mpls_label_available": 5,
    "ldp_session_up": 5,
    "rsvp_session_up": 5,
    "ddos_cleared": 5,
    "arp_normal": 5,
    "syn_normal": 5,
    "access_normal": 5,
    "amf_normal": 5,
    "smf_normal": 5,
    "upf_dataplane_normal": 5,
    "nrf_available": 5,
    "ausf_normal": 5,
    "slice_sla_restored": 5,
    "vnf_running": 5,
    "vnf_memory_normal": 5,
    "vnf_resource_normal": 5,
    "hypervisor_reachable": 5,
    "config_aligned": 5,
    "config_reviewed": 5,
    "optical_signal_restored": 5,
    "amplifier_normal": 5,
    "wavelength_locked": 5,
    "prefix_filter_applied": 5,
    "bgp_lost_cleared": 5,
    "ospf_dead": 50,           # cascade-only — equal to ospf_adjacency_loss
    "isis_dead": 45,           # cascade-only — equal to isis_adjacency_loss
    # Aliases used in catalogue cascades (seed-file naming):
    "linecard_crash": 70,      # alias for linecard_down
    "network_slice_breach": 30,  # alias for slice_sla_breach
    # Iter 2 closing pass — cascade alarms on bgp/ospf/isis/lsp/5g faults.
    # Cascade primacies sit below the corresponding root alarm's primacy.
    "route_withdrawal": 35,
    "ospf_spf_recompute": 20,
    "isis_spf_recompute": 20,
    "fast_reroute_active": 25,
    "n1_nas_reject_spike": 35,
    "pdu_session_drop_spike": 30,
    "registration_reject_spike": 30,
    "slice_qos_violation": 25,
    # Recovery counterparts (primacy 5).
    "route_reannounce": 5,
    "ospf_spf_converged": 5,
    "isis_spf_converged": 5,
    "fast_reroute_cleared": 5,
    "n1_nas_reject_normal": 5,
    "pdu_session_normal": 5,
    "registration_reject_normal": 5,
    "slice_qos_normal": 5,
    "te_reoptimization_complete": 5,
}


def primacy_of(alarm_type: str) -> int:
    """Return primacy level for an alarm type. KeyError if unregistered."""
    if alarm_type not in PRIMACY_TABLE:
        raise KeyError(f"unregistered alarm type: {alarm_type!r}")
    return PRIMACY_TABLE[alarm_type]


def is_recovery(alarm_type: str) -> bool:
    """Recovery alarms all share primacy 5 per `02-primacy_table.md`."""
    return PRIMACY_TABLE.get(alarm_type, -1) == 5


def validate_against_catalogue() -> None:
    """Cross-check: every alarm referenced in fault cascades exists here."""
    from src.sim.scenarios.loader import load_catalogue

    missing: set[str] = set()
    for fault in load_catalogue().faults:
        if fault.primary_alarm.type not in PRIMACY_TABLE:
            missing.add(fault.primary_alarm.type)
        for step in (*fault.cascade, *fault.recovery_cascade):
            if step.alarm not in PRIMACY_TABLE:
                missing.add(step.alarm)
    if missing:
        raise ValueError(
            f"primacy table missing entries: {sorted(missing)}"
        )


__all__ = ["PRIMACY_TABLE", "is_recovery", "primacy_of", "validate_against_catalogue"]
