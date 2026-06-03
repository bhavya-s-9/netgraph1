"""Nokia SR-OS vendor model.

Per `docs_netgraph/01-vendor_specs.md` § nokia_sros.

Roles covered: P, PE, ROADM. (UPF removed per doc-consistency pass —
Ericsson is the sole 5G NF vendor.)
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

OS_VERSIONS = ("22.10.R4", "23.3.R3", "23.7.R2", "23.10.R1")
OS_VERSION_WEIGHTS = (10, 25, 35, 30)


# Nokia header:
#   <PRI>TIMESTAMP HOSTNAME EVENT_SEQUENCE Base FACILITY-SEVERITY-EVENT_NAME
#   [SUBJECT]: MESSAGE
def _build(ctx: SyslogContext) -> str:
    pri_value = pri(ctx.facility, ctx.severity_num)
    return (
        f"<{pri_value}>{ctx.ts_bsd} {ctx.hostname} {ctx.sequence} Base "
        f"{ctx.message}"
    )


_PARSER = re.compile(
    r"^<(?P<pri>\d+)>(?P<ts>\w{3}\s+\d+\s+\d+:\d+:\d+)\s+"
    r"(?P<hostname>\S+)\s+(?P<sequence>\d+)\s+Base\s+"
    r"(?P<facility>[A-Z_]+)-(?P<severity>\d)-(?P<event_name>\w+)"
    r"(?:\s+\[(?P<subject>[^\]]+)\])?:\s+"
    r"(?P<message>.*)$"
)


_GRAMMAR = {
    "edit_config":                              re.compile(
        r"^edit-config exclusive$"
    ),
    "configure_router_interface_shutdown":      re.compile(
        r'^/configure router interface "(?P<interface>[^"]+)" shutdown$'
    ),
    "configure_router_interface_no_shutdown":   re.compile(
        r'^/configure router interface "(?P<interface>[^"]+)" no shutdown$'
    ),
    "configure_isis_interface_metric":          re.compile(
        r'^/configure router isis interface "(?P<interface>[^"]+)" '
        r"level-(?P<level>1|2) metric (?P<metric>\d+)$"
    ),
    "commit":                                   re.compile(r"^commit$"),
}


_SNMP_OIDS = {
    "interface_down":           "1.3.6.1.4.1.6527.3.1.3.4.1.0.4",
    "interface_up":             "1.3.6.1.4.1.6527.3.1.3.4.1.0.5",
    "bgp_backward_transition":  "1.3.6.1.4.1.6527.3.1.3.14.1.0.4",
    "ospf_nbr_state_change":    "1.3.6.1.2.1.14.16.2.2",
    "isis_adjacency_change":    "1.3.6.1.3.37.2.0.17",
    "linecard_status_change":   "1.3.6.1.4.1.6527.3.1.3.5",
    "power_supply_change":      "1.3.6.1.4.1.6527.3.1.3.13.1",
    "thermal_status_change":    "1.3.6.1.4.1.6527.3.1.3.10",
    "mpls_te_tunnel_down":      "1.3.6.1.4.1.6527.3.1.3.6",
    "mpls_ldp_session_down":    "1.3.6.1.4.1.6527.3.1.3.6.2",
    "optical_low_power":        "1.3.6.1.4.1.6527.3.1.3.4.2.0.7",
}


_COUNTERS = (
    "cpu_pct", "mem_pct", "temperature_c", "psu_voltage_v", "fan_speed_rpm",
    "optical_tx_power_dbm", "optical_rx_power_dbm",
    "if_utilisation_pct",
    "isis_adj_count", "bgp_peer_count",
    "if_in_bps", "if_out_bps", "if_in_errors", "if_out_errors",
)


# Iter 5 deep-gap C (2026-06-01) — merge `nokia_sros_sr_grammar.yaml`
# at import so SR-MPLS / SR Policy / FlexAlgo / SRv6 commands match.
_GRAMMAR = merge_sr_grammar("nokia_sros", _GRAMMAR)


MODEL = VendorModel(
    vendor_id="nokia_sros",
    display_name="Nokia SR-OS",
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
        hostname="PE-PAR-01", ts_iso="2026-03-05T14:32:11Z",
        ts_bsd="Mar  5 14:32:11",
        severity_num=3, facility=FACILITY_LOCAL7,
        process_name="", process_pid=0, sequence=472,
        message=(
            "PORT-3-tmnxPortStateChangeProcessed [Port 1/1/c1]: "
            "Port state changed to down"
        ),
    )
    line = _build(ctx)
    m = _PARSER.match(line)
    assert m is not None, f"parser failed on {line!r}"
    assert m.group("hostname") == "PE-PAR-01"
    assert m.group("event_name") == "tmnxPortStateChangeProcessed"
    assert m.group("subject") == "Port 1/1/c1"


_sanity()


__all__ = ["MODEL", "OS_VERSIONS", "OS_VERSION_WEIGHTS"]
