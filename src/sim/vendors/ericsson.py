"""Ericsson 5G NF vendor model.

Per `docs_netgraph/01-vendor_specs.md` § ericsson + ADR-0018 telemetry
channel note: Ericsson NFs emit **Prometheus** metrics, not syslog. The
syslog builder is None; the emitter routes Ericsson alarms through the
Prometheus exposition path instead.

Roles covered: AMF, SMF, UPF, NSSF, AUSF, UDM, UDR, PCF, NRF.
"""

from __future__ import annotations

import re

from src.sim.vendors.base import VendorModel

OS_VERSIONS = ("CNIS-23.4.0", "CNIS-24.1.0", "CNIS-24.3.0")
OS_VERSION_WEIGHTS = (15, 40, 45)


_GRAMMAR = {
    "config_terminal":              re.compile(r"^config terminal$"),
    "amf_overload_control_enable":  re.compile(
        r"^amf overload-control enable target-reduction (?P<target_pct>\d+)$"
    ),
    "amf_overload_control_disable": re.compile(
        r"^amf overload-control disable$"
    ),
    "commit":                       re.compile(r"^commit$"),
}


# Per 02-fault_catalogue_spec.md: 5G core faults use 3GPP TS 28.532 alarm-IRP,
# not SNMP. OID map intentionally empty — the SNMP emitter will skip Ericsson
# devices. Alarms surface via gNMI/Prometheus paths instead.
_SNMP_OIDS: dict[str, str] = {}


# Per-NF counters per `01-counter_matrix.md` + vendor_specs.md § ericsson.
_COUNTERS = (
    "cpu_pct", "mem_pct",
    "request_rate_per_sec", "error_rate_per_sec", "p95_latency_ms",
    "registration_rate_per_sec", "n1_nas_reject_count",       # AMF
    "pdu_session_count", "session_fail_count",                # SMF
    "bytes_in_per_sec", "bytes_out_per_sec", "gtpu_errors",   # UPF
    "lookup_rate_per_sec", "registration_count",              # NRF
)


MODEL = VendorModel(
    vendor_id="ericsson",
    display_name="Ericsson 5G CNIS",
    os_versions=OS_VERSIONS,
    os_version_weights=OS_VERSION_WEIGHTS,
    syslog_builder=None,
    syslog_parser=None,
    command_grammar=_GRAMMAR,
    counter_names=_COUNTERS,
    snmp_oids=_SNMP_OIDS,
)


__all__ = ["MODEL", "OS_VERSIONS", "OS_VERSION_WEIGHTS"]
