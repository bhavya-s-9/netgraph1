"""Huawei VRP vendor model.

Per `docs_netgraph/01-vendor_specs.md` § huawei_vrp.

Roles covered: PE, CE, AGG_SW.
"""

from __future__ import annotations

import re

from src.sim.vendors.base import (
    FACILITY_LOCAL7,
    SyslogContext,
    VendorModel,
    pri,
)

OS_VERSIONS = ("V800R022C00", "V800R022C10", "V800R023C00", "V800R023C10")
OS_VERSION_WEIGHTS = (15, 25, 30, 30)


# Huawei VRP header:
#   <PRI>TIMESTAMP HOSTNAME %%FACILITY/SEVERITY/MNEMONIC(SOURCE): MESSAGE
# Source code: single-char (l = log, t = trap, d = debug)
def _build(ctx: SyslogContext) -> str:
    pri_value = pri(ctx.facility, ctx.severity_num)
    return f"<{pri_value}>{ctx.ts_bsd} {ctx.hostname} {ctx.message}"


_PARSER = re.compile(
    r"^<(?P<pri>\d+)>(?P<ts>\w{3}\s+\d+\s+\d+:\d+:\d+)\s+"
    r"(?P<hostname>\S+)\s+"
    r"%%(?P<version>\d+)"
    r"(?P<facility>[A-Z0-9_]+)/(?P<severity>\d)/(?P<mnemonic>[A-Z0-9_]+)"
    r"\((?P<source>[ltdc])\):\s+"
    r"(?P<message>.*)$"
)


_GRAMMAR = {
    "enter_system_view":    re.compile(r"^system-view$"),
    "enter_interface":      re.compile(r"^interface (?P<interface>\S+)$"),
    "shutdown":             re.compile(r"^shutdown$"),
    "undo_shutdown":        re.compile(r"^undo shutdown$"),
    "isis_cost":            re.compile(
        r"^isis cost (?P<metric>\d+) level-(?P<level>1|2)$"
    ),
    "quit":                 re.compile(r"^quit$"),
}


# Huawei enterprise OIDs (huawei: 2011).
_SNMP_OIDS = {
    "interface_down":           "1.3.6.1.4.1.2011.5.25.41.1.1.4",
    "interface_up":             "1.3.6.1.4.1.2011.5.25.41.1.1.5",
    "bgp_backward_transition":  "1.3.6.1.4.1.2011.5.25.177.1.1",
    "ospf_nbr_state_change":    "1.3.6.1.2.1.14.16.2.2",
    "isis_adjacency_change":    "1.3.6.1.3.37.2.0.17",
    "linecard_status_change":   "1.3.6.1.4.1.2011.5.25.31.1",
    "power_supply_change":      "1.3.6.1.4.1.2011.5.25.31.1.4",
    "thermal_status_change":    "1.3.6.1.4.1.2011.5.25.31.1.1",
    "fan_status_change":        "1.3.6.1.4.1.2011.5.25.31.2.0.3",
    "mpls_te_tunnel_down":      "1.3.6.1.4.1.2011.5.25.121",
    "mpls_ldp_session_down":    "1.3.6.1.4.1.2011.5.25.121.4",
}


_COUNTERS = (
    "cpu_pct", "mem_pct", "temperature_c", "psu_voltage_v", "fan_speed_rpm",
    "bgp_peer_count", "isis_adj_count",
    "if_in_bps", "if_out_bps", "if_in_errors", "if_out_errors",
)


MODEL = VendorModel(
    vendor_id="huawei_vrp",
    display_name="Huawei VRP",
    os_versions=OS_VERSIONS,
    os_version_weights=OS_VERSION_WEIGHTS,
    syslog_builder=_build,
    syslog_parser=_PARSER,
    command_grammar=_GRAMMAR,
    counter_names=_COUNTERS,
    snmp_oids=_SNMP_OIDS,
)


def _sanity() -> None:
    ctx = SyslogContext(
        hostname="PE-BJ-02", ts_iso="2026-03-05T14:32:11Z",
        ts_bsd="Mar  5 14:32:11",
        severity_num=3, facility=FACILITY_LOCAL7,
        process_name="", process_pid=0, sequence=0,
        message=(
            "%%01IFNET/3/LINK_STATE(l): The line protocol IP on the "
            "interface GigabitEthernet0/0/1 has entered the DOWN state."
        ),
    )
    line = _build(ctx)
    m = _PARSER.match(line)
    assert m is not None, f"parser failed on {line!r}"
    assert m.group("hostname") == "PE-BJ-02"
    assert m.group("mnemonic") == "LINK_STATE"
    assert m.group("source") == "l"


_sanity()


__all__ = ["MODEL", "OS_VERSIONS", "OS_VERSION_WEIGHTS"]
