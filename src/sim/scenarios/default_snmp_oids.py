"""Default SNMP OID mappings for fault catalogue entries missing inline OIDs.

Per `docs_netgraph/02-fault_catalogue_spec.md` § validation gate 3: "Every
applicable vendor has a syslog_template and an snmp_oid entry." The seed
catalogue files (`catalogue_*.py`) carry OIDs for the obvious cases
(interface_down, BGP, chassis); this module supplies the rest so the
catalogue lint can enforce coverage across all 55 faults.

Conventions:
- 5G core faults (`amf_overload`, `smf_session_failure`, etc.) intentionally
  carry an empty tuple — per `02-fault_catalogue_spec.md` SNMP coverage
  table, Ericsson uses **3GPP TS 28.532 alarm IRP**, not SNMP. The lint
  exempts Ericsson-only faults from the per-vendor SNMP requirement.
- Security faults where SNMP has no real trap (e.g. `bgp_hijack`,
  `arp_spoofing`) reuse the standard `authenticationFailure` /
  `configChange` OIDs as the closest semantic match — annotated in the
  varbinds with an `evidence` field that points to the underlying signal.

OID sources: vendor enterprise MIBs cited in `01-vendor_specs.md` and the
coverage table in `02-fault_catalogue_spec.md`.
"""

from __future__ import annotations

from typing import Any

# Helper: standard MIB OIDs reused across vendors.
_AUTH_FAIL = "1.3.6.1.6.3.1.1.5.5"          # authenticationFailure (SNMPv2-MIB)
_CONFIG_CHANGE_CISCO = "1.3.6.1.4.1.9.9.43.2.0.1"   # ccmCLIRunningConfigChanged
_BGP_BACK_TRANS = "1.3.6.1.2.1.15.7.2"      # bgpBackwardTransition (BGP4-MIB)
_OSPF_NBR_CHANGE = "1.3.6.1.2.1.14.16.2.2"  # ospfNbrStateChange (OSPF-MIB)
_ISIS_ADJ_CHANGE = "1.3.6.1.3.37.2.0.17"    # isisAdjacencyChange (ISIS-MIB)


# fault_id -> list of {vendor, oid, varbinds} dicts.
DEFAULTS: dict[str, tuple[dict[str, Any], ...]] = {

    # ─── Physical ────────────────────────────────────────────────────────
    "chassis_fault": (
        {"vendor": "cisco_iosxe",   "oid": "1.3.6.1.4.1.9.9.117.2.0.2",
         "varbinds": {"cefcModuleOperStatus": 6}},
        {"vendor": "cisco_iosxr",   "oid": "1.3.6.1.4.1.9.9.117.2.0.2",
         "varbinds": {"cefcModuleOperStatus": 6}},
        {"vendor": "nokia_sros",    "oid": "1.3.6.1.4.1.6527.3.1.3.5",
         "varbinds": {"tmnxHwCardStatus": "failed"}},
        {"vendor": "juniper_junos", "oid": "1.3.6.1.4.1.2636.4.5.6",
         "varbinds": {"jnxFruState": 7}},
        {"vendor": "huawei_vrp",    "oid": "1.3.6.1.4.1.2011.5.25.31.1",
         "varbinds": {"hwEntityFault": 2}},
    ),

    # ─── L2 ───────────────────────────────────────────────────────────────
    "vlan_misconfig": (
        # BRIDGE-MIB newRoot/topologyChange covers most VLAN admin faults
        {"vendor": "cisco_iosxe",   "oid": "1.3.6.1.2.1.17.0.2",   # topologyChange
         "varbinds": {"vlanId": "<INTERFACE>"}},
        {"vendor": "nokia_sros",    "oid": "1.3.6.1.4.1.6527.3.1.3.4.1.0.10",
         "varbinds": {"vlanId": "<INTERFACE>"}},
        {"vendor": "juniper_junos", "oid": "1.3.6.1.4.1.2636.3.40.1.4.1.1.1",
         "varbinds": {"vlanId": "<INTERFACE>"}},
        {"vendor": "huawei_vrp",    "oid": "1.3.6.1.4.1.2011.5.25.42.5.1",
         "varbinds": {"vlanId": "<INTERFACE>"}},
    ),
    "bpdu_guard_trigger": (
        {"vendor": "cisco_iosxe",   "oid": "1.3.6.1.4.1.9.9.82.2.0.1",   # cpsxStpInBadBpduCount
         "varbinds": {"port": "<INTERFACE>"}},
        {"vendor": "juniper_junos", "oid": "1.3.6.1.4.1.2636.3.40.1.4.1.1.2",
         "varbinds": {"ifName": "<INTERFACE>"}},
        {"vendor": "huawei_vrp",    "oid": "1.3.6.1.4.1.2011.5.25.42.4.1",
         "varbinds": {"ifName": "<INTERFACE>"}},
    ),

    # ─── L3 Routing ──────────────────────────────────────────────────────
    "bgp_route_dampening": (
        {"vendor": "cisco_iosxe",   "oid": _BGP_BACK_TRANS,
         "varbinds": {"bgpPeerLastError": "dampening", "peer": "<INTERFACE>"}},
        {"vendor": "cisco_iosxr",   "oid": _BGP_BACK_TRANS,
         "varbinds": {"bgpPeerLastError": "dampening"}},
        {"vendor": "nokia_sros",    "oid": "1.3.6.1.4.1.6527.3.1.3.14.1.0.9",
         "varbinds": {"event": "bgpDampenedRoute"}},
        {"vendor": "juniper_junos", "oid": "1.3.6.1.4.1.2636.5.1.1.2",
         "varbinds": {"event": "RPD_BGP_DAMP"}},
        {"vendor": "huawei_vrp",    "oid": "1.3.6.1.4.1.2011.5.25.177.1.4",
         "varbinds": {"event": "hwBgpPeerRouteDampened"}},
    ),
    "bgp_hijack": (
        # No standard hijack trap; correlator uses prefix-origin-AS evidence
        # and `authenticationFailure` is the closest semantic match.
        {"vendor": "cisco_iosxe",   "oid": _AUTH_FAIL,
         "varbinds": {"evidence": "unexpected_prefix_origin"}},
        {"vendor": "cisco_iosxr",   "oid": _AUTH_FAIL,
         "varbinds": {"evidence": "unexpected_prefix_origin"}},
        {"vendor": "juniper_junos", "oid": _AUTH_FAIL,
         "varbinds": {"evidence": "unexpected_prefix_origin"}},
    ),
    "ospf_lsa_storm": (
        {"vendor": "cisco_iosxe",   "oid": _OSPF_NBR_CHANGE,
         "varbinds": {"event": "ospfMaxAgeLsa"}},
        {"vendor": "cisco_iosxr",   "oid": _OSPF_NBR_CHANGE,
         "varbinds": {"event": "ospfMaxAgeLsa"}},
        {"vendor": "juniper_junos", "oid": _OSPF_NBR_CHANGE,
         "varbinds": {"event": "ospfMaxAgeLsa"}},
    ),
    "isis_metric_misconfig": (
        {"vendor": "cisco_iosxr",   "oid": _ISIS_ADJ_CHANGE,
         "varbinds": {"event": "metricMismatch"}},
        {"vendor": "nokia_sros",    "oid": _ISIS_ADJ_CHANGE,
         "varbinds": {"event": "metricMismatch"}},
        {"vendor": "juniper_junos", "oid": _ISIS_ADJ_CHANGE,
         "varbinds": {"event": "metricMismatch"}},
        {"vendor": "huawei_vrp",    "oid": _ISIS_ADJ_CHANGE,
         "varbinds": {"event": "metricMismatch"}},
    ),
    "route_loop": (
        # Cisco IP-FORWARD-MIB ipCidrRouteEntry change; loop visible as ttl=0 spikes
        {"vendor": "cisco_iosxe",   "oid": "1.3.6.1.2.1.4.24.2.1",
         "varbinds": {"evidence": "ttl_zero_drop"}},
        {"vendor": "cisco_iosxr",   "oid": "1.3.6.1.2.1.4.24.2.1",
         "varbinds": {"evidence": "ttl_zero_drop"}},
        {"vendor": "nokia_sros",    "oid": "1.3.6.1.4.1.6527.3.1.3.9.1.0.2",
         "varbinds": {"evidence": "ttl_zero_drop"}},
        {"vendor": "juniper_junos", "oid": "1.3.6.1.4.1.2636.5.1.1.2",
         "varbinds": {"evidence": "ttl_zero_drop"}},
        {"vendor": "huawei_vrp",    "oid": "1.3.6.1.4.1.2011.5.25.177.1.5",
         "varbinds": {"evidence": "ttl_zero_drop"}},
    ),
    "black_hole_route": (
        {"vendor": "cisco_iosxe",   "oid": _BGP_BACK_TRANS,
         "varbinds": {"evidence": "unreachable_destination"}},
        {"vendor": "cisco_iosxr",   "oid": _BGP_BACK_TRANS,
         "varbinds": {"evidence": "unreachable_destination"}},
        {"vendor": "nokia_sros",    "oid": "1.3.6.1.4.1.6527.3.1.3.14.1.0.6",
         "varbinds": {"evidence": "unreachable_destination"}},
        {"vendor": "juniper_junos", "oid": "1.3.6.1.4.1.2636.5.1.1.2",
         "varbinds": {"evidence": "unreachable_destination"}},
        {"vendor": "huawei_vrp",    "oid": "1.3.6.1.4.1.2011.5.25.177.1.6",
         "varbinds": {"evidence": "unreachable_destination"}},
    ),

    # ─── MPLS ────────────────────────────────────────────────────────────
    "te_tunnel_reoptimization": (
        # MPLS-TE-STD-MIB mplsTunnelReoptimized 1.3.6.1.2.1.10.166.4
        {"vendor": "cisco_iosxe",   "oid": "1.3.6.1.2.1.10.166.4",
         "varbinds": {"tunnelName": "<INTERFACE>"}},
        {"vendor": "cisco_iosxr",   "oid": "1.3.6.1.2.1.10.166.4",
         "varbinds": {"tunnelName": "<INTERFACE>"}},
        {"vendor": "juniper_junos", "oid": "1.3.6.1.4.1.2636.3.36.2",
         "varbinds": {"tunnelName": "<INTERFACE>"}},
    ),

    # ─── Capacity / Performance ──────────────────────────────────────────
    "qos_drops": (
        {"vendor": "cisco_iosxe",   "oid": "1.3.6.1.4.1.9.9.166.2",     # CISCO-CLASS-BASED-QOS-MIB
         "varbinds": {"className": "<INTERFACE>"}},
        {"vendor": "cisco_iosxr",   "oid": "1.3.6.1.4.1.9.9.166.2",
         "varbinds": {"className": "<INTERFACE>"}},
        {"vendor": "nokia_sros",    "oid": "1.3.6.1.4.1.6527.3.1.3.4.3.0.1",
         "varbinds": {"qosQueue": "<INTERFACE>"}},
        {"vendor": "juniper_junos", "oid": "1.3.6.1.4.1.2636.3.15.1",
         "varbinds": {"qosQueue": "<INTERFACE>"}},
        {"vendor": "huawei_vrp",    "oid": "1.3.6.1.4.1.2011.5.25.41.5",
         "varbinds": {"qosQueue": "<INTERFACE>"}},
    ),
    "jitter_spike": (
        # No native trap; IP-SLA-MIB rttMonNotificationsPrefix is closest.
        {"vendor": "cisco_iosxe",   "oid": "1.3.6.1.4.1.9.9.42.2",
         "varbinds": {"jitter_ms": 50}},
        {"vendor": "cisco_iosxr",   "oid": "1.3.6.1.4.1.9.9.42.2",
         "varbinds": {"jitter_ms": 50}},
        {"vendor": "nokia_sros",    "oid": "1.3.6.1.4.1.6527.3.1.3.49.1",
         "varbinds": {"jitter_ms": 50}},
        {"vendor": "juniper_junos", "oid": "1.3.6.1.4.1.2636.3.41.1",
         "varbinds": {"jitter_ms": 50}},
        {"vendor": "huawei_vrp",    "oid": "1.3.6.1.4.1.2011.5.25.49.1",
         "varbinds": {"jitter_ms": 50}},
    ),

    # ─── Security ────────────────────────────────────────────────────────
    "arp_spoofing": (
        # cIetfDhcpv6SrvErrorTrap is the closest standard match.
        {"vendor": "cisco_iosxe",   "oid": "1.3.6.1.4.1.9.10.16.1.1.0.1",
         "varbinds": {"evidence": "dynamicArpInspectionDeny",
                      "ifName": "<INTERFACE>"}},
        {"vendor": "juniper_junos", "oid": "1.3.6.1.4.1.2636.4.7.0.1",
         "varbinds": {"evidence": "arpInspectionDeny",
                      "ifName": "<INTERFACE>"}},
        {"vendor": "huawei_vrp",    "oid": "1.3.6.1.4.1.2011.5.25.165.1",
         "varbinds": {"evidence": "arpInspectionDeny",
                      "ifName": "<INTERFACE>"}},
    ),
    "syn_flood": (
        # TCP-MIB tcpConnectionState 1.3.6.1.2.1.6.19 + vendor anomaly
        {"vendor": "cisco_iosxe",   "oid": "1.3.6.1.4.1.9.9.491.2",
         "varbinds": {"evidence": "synFloodDetected"}},
        {"vendor": "juniper_junos", "oid": "1.3.6.1.4.1.2636.4.7.0.2",
         "varbinds": {"evidence": "synFloodDetected"}},
    ),
    "unauthorized_access_attempt": (
        {"vendor": "cisco_iosxe",   "oid": _AUTH_FAIL,
         "varbinds": {"evidence": "loginFailure"}},
        {"vendor": "cisco_iosxr",   "oid": _AUTH_FAIL,
         "varbinds": {"evidence": "loginFailure"}},
        {"vendor": "nokia_sros",    "oid": _AUTH_FAIL,
         "varbinds": {"evidence": "loginFailure"}},
        {"vendor": "juniper_junos", "oid": _AUTH_FAIL,
         "varbinds": {"evidence": "loginFailure"}},
        {"vendor": "huawei_vrp",    "oid": _AUTH_FAIL,
         "varbinds": {"evidence": "loginFailure"}},
    ),

    # ─── Virtual / VNF ───────────────────────────────────────────────────
    # ciscoMemoryPoolLowMemoryNotif used as proxy for VNF instability;
    # Ericsson NFs have no SNMP — 3GPP TS 28.532 alarm IRP.
    "vnf_crash": (
        {"vendor": "cisco_iosxe",   "oid": "1.3.6.1.4.1.9.9.48.2",
         "varbinds": {"evidence": "processRespawnedAbnormal"}},
    ),
    "vnf_memory_leak": (
        {"vendor": "cisco_iosxe",   "oid": "1.3.6.1.4.1.9.9.48.2",
         "varbinds": {"evidence": "memoryPoolLowMonotonic"}},
    ),
    "hypervisor_lost": (
        {"vendor": "cisco_iosxe",   "oid": "1.3.6.1.6.3.1.1.5.4",     # warmStart approximation
         "varbinds": {"evidence": "hostUnreachable"}},
    ),
    "vnf_resource_starvation": (
        {"vendor": "cisco_iosxe",   "oid": "1.3.6.1.4.1.9.9.48.2",
         "varbinds": {"evidence": "cpuStarvation"}},
    ),

    # ─── 5G core ── Ericsson NFs use 3GPP TS 28.532 alarm IRP, not SNMP.
    # Empty tuples document the intentional gap; lint exempts these.
    "amf_overload": (),
    "smf_session_failure": (),
    "upf_dataplane_drop": (),
    "nrf_service_unavailable": (),
    "ausf_auth_failure": (),
    "network_slice_breach": (),

    # ─── Configuration ───────────────────────────────────────────────────
    "config_drift": (
        {"vendor": "cisco_iosxe",   "oid": _CONFIG_CHANGE_CISCO,
         "varbinds": {"evidence": "runningConfigDiverged"}},
        {"vendor": "cisco_iosxr",   "oid": _CONFIG_CHANGE_CISCO,
         "varbinds": {"evidence": "runningConfigDiverged"}},
        {"vendor": "nokia_sros",    "oid": "1.3.6.1.4.1.6527.3.1.3.1.1.0.1",
         "varbinds": {"evidence": "runningConfigDiverged"}},
        {"vendor": "juniper_junos", "oid": "1.3.6.1.4.1.2636.4.5.0.5",
         "varbinds": {"evidence": "runningConfigDiverged"}},
        {"vendor": "huawei_vrp",    "oid": "1.3.6.1.4.1.2011.5.25.191.3.1",
         "varbinds": {"evidence": "runningConfigDiverged"}},
    ),
    "unauthorized_config_change": (
        {"vendor": "cisco_iosxe",   "oid": _CONFIG_CHANGE_CISCO,
         "varbinds": {"evidence": "configChangedOutOfBand"}},
        {"vendor": "cisco_iosxr",   "oid": _CONFIG_CHANGE_CISCO,
         "varbinds": {"evidence": "configChangedOutOfBand"}},
        {"vendor": "nokia_sros",    "oid": "1.3.6.1.4.1.6527.3.1.3.1.1.0.2",
         "varbinds": {"evidence": "configChangedOutOfBand"}},
        {"vendor": "juniper_junos", "oid": "1.3.6.1.4.1.2636.4.5.0.6",
         "varbinds": {"evidence": "configChangedOutOfBand"}},
        {"vendor": "huawei_vrp",    "oid": "1.3.6.1.4.1.2011.5.25.191.3.2",
         "varbinds": {"evidence": "configChangedOutOfBand"}},
    ),
}


# Faults that legitimately have no SNMP trap path — lint exempts them from
# the per-vendor SNMP coverage requirement.
SNMP_EXEMPT_FAULTS: frozenset[str] = frozenset({
    # 5G NFs (Ericsson uses 3GPP TS 28.532 alarm IRP)
    "amf_overload", "smf_session_failure", "upf_dataplane_drop",
    "nrf_service_unavailable", "ausf_auth_failure", "network_slice_breach",
    # Hypothetical / non-trap virtual faults (Ericsson-leg has no SNMP)
    "vnf_crash", "vnf_memory_leak", "hypervisor_lost", "vnf_resource_starvation",
    # Security non-trap events (no native trap; rely on syslog evidence)
    "bgp_hijack", "syn_flood",
})


def apply_defaults(raw_faults: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Merge DEFAULTS into faults that lack `snmp_oids`."""
    out: list[dict[str, Any]] = []
    for fault in raw_faults:
        if not fault.get("snmp_oids"):
            override = DEFAULTS.get(fault["fault_id"])
            if override is not None:
                out.append({**fault, "snmp_oids": override})
                continue
        out.append(fault)
    return out


__all__ = ["DEFAULTS", "SNMP_EXEMPT_FAULTS", "apply_defaults"]
