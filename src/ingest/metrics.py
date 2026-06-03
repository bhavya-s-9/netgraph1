"""Prometheus metrics for the Ingest pipeline.

Per `docs_netgraph/09-operations_runtime.md` § Metrics. Counters + gauges
exposed at `GET /metrics` by the shared app factory; this module owns the
labels + names.
"""

from __future__ import annotations

from prometheus_client import Counter, Gauge, Histogram

ALARMS_RECEIVED = Counter(
    "ingest_alarms_received_total",
    "Total alarms accepted by the normalizer",
    labelnames=("protocol",),
)

ALARMS_DEDUPED = Counter(
    "ingest_dedup_dropped_total",
    "Alarms suppressed by dedup",
)

SITUATIONS_NEW = Counter(
    "ingest_situations_new_total",
    "Situations newly created",
)

SITUATIONS_PROMOTED = Counter(
    "ingest_situations_promoted_total",
    "Situations transitioned to PROMOTED",
)

SITUATIONS_CLOSED = Counter(
    "ingest_situations_closed_total",
    "Situations transitioned to CLOSED",
)

SITUATIONS_FLAPPING = Counter(
    "ingest_situations_flapping_total",
    "Situations marked metadata.flapping=true",
)

TELEMETRY_SAMPLES = Counter(
    "ingest_telemetry_samples_total",
    "Counter samples persisted",
)

CORRELATOR_OPEN_CLUSTERS = Gauge(
    "ingest_correlator_open_clusters",
    "Number of currently-open correlation clusters",
)

TWIN_SYNC_OUTCOME = Counter(
    "ingest_twin_sync_outcome_total",
    "Outcomes of /twin/sync attempts",
    labelnames=("outcome",),
)

NORMALIZE_LATENCY = Histogram(
    "ingest_normalize_seconds",
    "Seconds spent normalising one frame",
    labelnames=("protocol",),
    buckets=(0.0001, 0.0005, 0.001, 0.005, 0.01, 0.05, 0.1, 0.5),
)


__all__ = [
    "ALARMS_DEDUPED",
    "ALARMS_RECEIVED",
    "CORRELATOR_OPEN_CLUSTERS",
    "NORMALIZE_LATENCY",
    "SITUATIONS_CLOSED",
    "SITUATIONS_FLAPPING",
    "SITUATIONS_NEW",
    "SITUATIONS_PROMOTED",
    "TELEMETRY_SAMPLES",
    "TWIN_SYNC_OUTCOME",
]
