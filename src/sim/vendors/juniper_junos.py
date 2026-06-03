"""Juniper Junos vendor model.

Per `docs_netgraph/01-vendor_specs.md` § juniper_junos.

Roles covered: P, RR, PE.
"""

from __future__ import annotations

import re

from src.sim.vendors.base import (
    FACILITY_LOCAL7,
    SyslogContext,
    VendorModel,
    pri,
)
from src.sim.vendors.sr_grammar_loader import merge_sr_grammar

OS_VERSIONS = ("21.4R3", "22.2R3", "22.4R2", "23.2R1")
OS_VERSION_WEIGHTS = (10, 25, 35, 30)


# Junos RFC 5424-shaped header:
#   <PRI>TIMESTAMP HOSTNAME PROCESS[PID]: TAG: MESSAGE
def _build(ctx: SyslogContext) -> str:
    pri_value = pri(ctx.facility, ctx.severity_num)
    return (
        f"<{pri_value}>{ctx.ts_iso} {ctx.hostname} "
        f"{ctx.process_name}[{ctx.process_pid}]: {ctx.message}"
    )


_PARSER = re.compile(
    r"^<(?P<pri>\d+)>(?P<ts>\S+)\s+"
    r"(?P<hostname>\S+)\s+"
    r"(?P<process>[\w\-]+)\[(?P<pid>\d+)\]:\s+"
    # Some Junos lines embed a secondary daemon name before the canonical
    # uppercase TAG (e.g. `mgd: UI_COMMIT: ...`, `kernel: out of memory:`,
    # `sshd: Failed password ...`). Allow that prefix to be present.
    r"(?:(?P<subprocess>[a-z][\w\-]*):\s+)?"
    r"(?P<tag>[A-Za-z][\w]*):\s+"
    r"(?P<message>.*)$"
)


_GRAMMAR = {
    "configure_exclusive":      re.compile(r"^configure exclusive$"),
    "set_interface_disable":    re.compile(
        r"^set interfaces (?P<interface>\S+) disable$"
    ),
    "delete_interface_disable": re.compile(
        r"^delete interfaces (?P<interface>\S+) disable$"
    ),
    "set_isis_metric":          re.compile(
        r"^set protocols isis interface (?P<interface>\S+) "
        r"level (?P<level>1|2) metric (?P<metric>\d+)$"
    ),
    "commit":                   re.compile(r"^commit$"),
}


# Standard MIB OIDs + Juniper enterprise OIDs (jnxMibs: 2636).
_SNMP_OIDS = {
    "interface_down":           "1.3.6.1.4.1.2636.4.1.6",
    "interface_up":             "1.3.6.1.4.1.2636.4.1.7",
    "bgp_backward_transition":  "1.3.6.1.4.1.2636.5.1.1.2",
    "bgp_established":          "1.3.6.1.4.1.2636.5.1.1.1",
    "ospf_nbr_state_change":    "1.3.6.1.2.1.14.16.2.2",
    "isis_adjacency_change":    "1.3.6.1.3.37.2.0.17",
    "linecard_status_change":   "1.3.6.1.4.1.2636.4.5.6",
    "power_supply_change":      "1.3.6.1.4.1.2636.3.1.13",
    "thermal_status_change":    "1.3.6.1.4.1.2636.3.1.13.1.6",
    "mpls_te_tunnel_down":      "1.3.6.1.4.1.2636.3.36",
    "mpls_ldp_session_down":    "1.3.6.1.4.1.2636.3.36.1",
    "bfd_session_down":         "1.3.6.1.4.1.2636.4.18",
}


_COUNTERS = (
    "cpu_pct", "mem_pct", "temperature_c", "psu_voltage_v", "fan_speed_rpm",
    "re_cpu_pct", "re_mem_pct",
    "bgp_peer_count", "mpls_lsp_count", "isis_adj_count",
    "if_in_bps", "if_out_bps", "if_in_errors", "if_out_errors",
)


# Iter 5 deep-gap C (2026-06-01) — merge `juniper_junos_sr_grammar.yaml`
# at import so SR-MPLS / SR Policy / FlexAlgo / SRv6 commands match.
_GRAMMAR = merge_sr_grammar("juniper_junos", _GRAMMAR)


MODEL = VendorModel(
    vendor_id="juniper_junos",
    display_name="Juniper Junos",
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
        hostname="PE-AMS-04", ts_iso="2026-03-05T14:32:11.123Z",
        ts_bsd="Mar  5 14:32:11",
        severity_num=5, facility=FACILITY_LOCAL7,
        process_name="rpd", process_pid=1453, sequence=0,
        message=(
            "RPD_BGP_NEIGHBOR_STATE_CHANGED: BGP peer 10.0.2.5 "
            "(External AS 65010) changed state from Established to Idle "
            "(event HoldTime)"
        ),
    )
    line = _build(ctx)
    m = _PARSER.match(line)
    assert m is not None, f"parser failed on {line!r}"
    assert m.group("hostname") == "PE-AMS-04"
    assert m.group("process") == "rpd"
    assert m.group("tag") == "RPD_BGP_NEIGHBOR_STATE_CHANGED"


_sanity()


__all__ = ["MODEL", "OS_VERSIONS", "OS_VERSION_WEIGHTS"]
