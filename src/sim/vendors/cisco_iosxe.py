"""Cisco IOS-XE vendor model.

Per `docs_netgraph/01-vendor_specs.md` § cisco_iosxe + `02-fault_catalogue_spec.md`
SNMP OID coverage table.

Roles covered: PE, CE, AGG_SW, LEAF, MGMT_SW, FW_VNF, VCPE, SDWAN_HUB.
"""

from __future__ import annotations

import re

from src.sim.vendors.base import (
    FACILITY_LOCAL7,
    SyslogContext,
    VendorModel,
    pri,
)

OS_VERSIONS = ("17.06.04", "17.09.05", "17.12.03", "17.15.01")
OS_VERSION_WEIGHTS = (10, 30, 40, 20)


# Cisco IOS-XE message body example:
#   "%LINK-3-UPDOWN: Interface GigabitEthernet0/0/1, changed state to down"
# Wire line:
#   "<189>Mar  5 14:32:11 PE-FRA-03 : %LINK-3-UPDOWN: Interface ..."
def _build(ctx: SyslogContext) -> str:
    pri_value = pri(ctx.facility, ctx.severity_num)
    return f"<{pri_value}>{ctx.ts_bsd} {ctx.hostname} : {ctx.message}"


_PARSER = re.compile(
    r"^<(?P<pri>\d+)>(?P<ts>\w{3}\s+\d+\s+\d+:\d+:\d+)\s+"
    r"(?P<hostname>\S+)\s+:\s+%"
    r"(?P<facility>[A-Z0-9_]+)-(?P<severity>\d)-(?P<mnemonic>[A-Z0-9_]+):\s+"
    r"(?P<message>.*)$"
)


_GRAMMAR = {
    "enter_config":             re.compile(r"^configure terminal$"),
    "enter_interface":          re.compile(r"^interface (?P<interface>\S+)$"),
    "interface_shutdown":       re.compile(r"^shutdown$"),
    "interface_no_shutdown":    re.compile(r"^no shutdown$"),
    "bgp_clear":                re.compile(
        r"^clear ip bgp (?P<neighbor>\S+) (?P<safi>soft|hard)$"
    ),
    "end_config":               re.compile(r"^end$"),
}


# Standard IF-MIB + Cisco enterprise OIDs per `02-fault_catalogue_spec.md`.
_SNMP_OIDS = {
    "interface_down":           "1.3.6.1.6.3.1.1.5.3",
    "interface_up":             "1.3.6.1.6.3.1.1.5.4",
    "cold_start":               "1.3.6.1.6.3.1.1.5.1",
    "warm_start":               "1.3.6.1.6.3.1.1.5.2",
    "authentication_failure":   "1.3.6.1.6.3.1.1.5.5",
    "bgp_backward_transition":  "1.3.6.1.2.1.15.7.2",
    "bgp_established":          "1.3.6.1.2.1.15.7.1",
    "ospf_nbr_state_change":    "1.3.6.1.2.1.14.16.2.2",
    "isis_adjacency_change":    "1.3.6.1.3.37.2.0.17",
    "linecard_status_change":   "1.3.6.1.4.1.9.9.117.2.0.2",
    "power_supply_change":      "1.3.6.1.4.1.9.9.13.1.5",
    "thermal_status_change":    "1.3.6.1.4.1.9.9.13.1.3",
    "fan_status_change":        "1.3.6.1.4.1.9.9.13.1.4",
    "mpls_te_tunnel_down":      "1.3.6.1.4.1.9.10.106",
    "mpls_ldp_session_down":    "1.3.6.1.4.1.9.10.65",
    "memory_pool_low":          "1.3.6.1.4.1.9.9.48.2",
    "config_change":            "1.3.6.1.4.1.9.9.43.2.0.1",
}


_COUNTERS = (
    "cpu_pct", "mem_pct", "temperature_c", "psu_voltage_v", "fan_speed_rpm",
    "if_in_bps", "if_out_bps", "if_in_errors", "if_out_errors",
    "if_in_discards", "if_out_discards",
    "bgp_peer_prefix_in", "bgp_peer_prefix_out",
)


MODEL = VendorModel(
    vendor_id="cisco_iosxe",
    display_name="Cisco IOS-XE",
    os_versions=OS_VERSIONS,
    os_version_weights=OS_VERSION_WEIGHTS,
    syslog_builder=_build,
    syslog_parser=_PARSER,
    command_grammar=_GRAMMAR,
    counter_names=_COUNTERS,
    snmp_oids=_SNMP_OIDS,
)


def _sanity() -> None:
    """Self-check: builder + parser round-trip a canonical line."""
    ctx = SyslogContext(
        hostname="PE-FRA-03", ts_iso="2026-03-05T14:32:11Z",
        ts_bsd="Mar  5 14:32:11",
        severity_num=3, facility=FACILITY_LOCAL7,
        process_name="", process_pid=0, sequence=0,
        message="%LINK-3-UPDOWN: Interface GigabitEthernet0/0/1, changed state to down",
    )
    line = _build(ctx)
    m = _PARSER.match(line)
    assert m is not None, f"parser failed on {line!r}"
    assert m.group("hostname") == "PE-FRA-03"
    assert m.group("mnemonic") == "UPDOWN"


_sanity()


__all__ = ["MODEL", "OS_VERSIONS", "OS_VERSION_WEIGHTS"]
