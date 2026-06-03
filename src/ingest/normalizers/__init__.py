"""Per-protocol normalizers turning raw wire frames into NormalizedAlarm.

Per `docs_netgraph/03-transport_contracts.md` Sim → Ingest sections + Iter 3
spec in `00-implementation_plan.md`. One module per protocol; all return
the same `NormalizedAlarm` shape so the dedup/correlator stack stays
protocol-agnostic.
"""

from __future__ import annotations

from src.ingest.normalizers.gnmi import normalize_gnmi_update
from src.ingest.normalizers.snmp import normalize_snmp_trap
from src.ingest.normalizers.syslog import normalize_syslog_line

__all__ = [
    "normalize_gnmi_update",
    "normalize_snmp_trap",
    "normalize_syslog_line",
]
