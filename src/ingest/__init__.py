"""Ingest pipeline process.

Normalises raw telemetry (syslog / SNMP / gNMI) into TMF-642 alarms, dedups,
correlates by primacy, emits Situations. Per
`docs_netgraph/02-cascade_resolution.md` + `02-primacy_table.md`.
"""
