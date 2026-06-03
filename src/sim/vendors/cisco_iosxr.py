"""Cisco IOS-XR vendor model.

Per `docs_netgraph/01-vendor_specs.md` § cisco_iosxr.

Roles covered: P, RR, ROADM-adjacent transport, LEAF, SPINE.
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

OS_VERSIONS = ("7.5.4", "7.8.2", "7.10.2", "7.11.2")
OS_VERSION_WEIGHTS = (10, 25, 35, 30)


# IOS-XR header:
#   <PRI>TIMESTAMP HOSTNAME RP/0/RP0/CPU0:TIMESTAMP : <process>[<pid>]:
#   %FACILITY-MODULE-SEVERITY-MNEMONIC : MESSAGE
def _build(ctx: SyslogContext) -> str:
    pri_value = pri(ctx.facility, ctx.severity_num)
    proc = f"{ctx.process_name}[{ctx.process_pid}]" if ctx.process_name else ""
    proc_part = f": {proc}" if proc else ""
    return (
        f"<{pri_value}>{ctx.ts_bsd} {ctx.hostname} "
        f"RP/0/RP0/CPU0:{ctx.ts_bsd}.000 UTC{proc_part}: {ctx.message}"
    )


_PARSER = re.compile(
    r"^<(?P<pri>\d+)>(?P<ts>\w{3}\s+\d+\s+\d+:\d+:\d+)\s+"
    r"(?P<hostname>\S+)\s+"
    r"RP/0/RP0/CPU0:(?P<ts2>[A-Za-z]{3}\s+\d+\s+\d+:\d+:\d+\.\d+)\s+UTC"
    r"(?::\s+(?P<process>\w+)\[(?P<pid>\d+)\])?:\s+"
    r"(?P<message>.*)$"
)


_GRAMMAR = {
    "enter_config":     re.compile(r"^configure$"),
    "enter_interface":  re.compile(r"^interface (?P<interface>\S+)$"),
    "shutdown":         re.compile(r"^shutdown$"),
    "no_shutdown":      re.compile(r"^no shutdown$"),
    "isis_metric":      re.compile(
        r"^router isis (?P<process>\S+) interface (?P<interface>\S+) "
        r"address-family ipv4 unicast metric (?P<metric>\d+) "
        r"level (?P<level>1|2|1-2)$"
    ),
    "commit":           re.compile(r"^commit$"),
}


_SNMP_OIDS = {
    "interface_down":           "1.3.6.1.6.3.1.1.5.3",
    "interface_up":             "1.3.6.1.6.3.1.1.5.4",
    "cold_start":               "1.3.6.1.6.3.1.1.5.1",
    "bgp_backward_transition":  "1.3.6.1.2.1.15.7.2",
    "bgp_established":          "1.3.6.1.2.1.15.7.1",
    "ospf_nbr_state_change":    "1.3.6.1.2.1.14.16.2.2",
    "isis_adjacency_change":    "1.3.6.1.3.37.2.0.17",
    "linecard_status_change":   "1.3.6.1.4.1.9.9.117.2.0.2",
    "power_supply_change":      "1.3.6.1.4.1.9.9.13.1.5",
    "thermal_status_change":    "1.3.6.1.4.1.9.9.13.1.3",
    "mpls_te_tunnel_down":      "1.3.6.1.4.1.9.10.106",
    "mpls_ldp_session_down":    "1.3.6.1.4.1.9.10.65",
}


_COUNTERS = (
    "cpu_pct", "mem_pct", "temperature_c", "psu_voltage_v", "fan_speed_rpm",
    "process_cpu_pct", "process_mem_kb",
    "isis_adj_hellos_in", "isis_adj_hellos_out",
    "mpls_lsp_signalled", "mpls_lsp_protected",
    "if_in_bps", "if_out_bps", "if_in_errors", "if_out_errors",
)


# Iter 5 deep-gap C (2026-06-01) — merge `cisco_iosxr_sr_grammar.yaml`
# at import so SR-MPLS / SR-TE / FlexAlgo / SRv6 commands match.
_GRAMMAR = merge_sr_grammar("cisco_iosxr", _GRAMMAR)


MODEL = VendorModel(
    vendor_id="cisco_iosxr",
    display_name="Cisco IOS-XR",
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
        hostname="P-LON-02", ts_iso="2026-03-05T14:32:11Z",
        ts_bsd="Mar  5 14:32:11",
        severity_num=5, facility=FACILITY_LOCAL7,
        process_name="bgp", process_pid=1056, sequence=0,
        message=(
            "%ROUTING-BGP-5-ADJCHANGE : neighbor 10.0.1.2 Down - "
            "Hold time expired"
        ),
    )
    line = _build(ctx)
    m = _PARSER.match(line)
    assert m is not None, f"parser failed on {line!r}"
    assert m.group("hostname") == "P-LON-02"
    assert m.group("process") == "bgp"
    assert m.group("pid") == "1056"


_sanity()


__all__ = ["MODEL", "OS_VERSIONS", "OS_VERSION_WEIGHTS"]
