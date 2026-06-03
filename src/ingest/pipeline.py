"""End-to-end ingest pipeline orchestrator.

Stitches normalize → dedup → correlate → state machine → store + flap +
WS publish + twin sync into one async entrypoint per protocol.

Each `ingest_*` helper takes the wire payload, normalises, and (if the
alarm passes dedup) feeds it through the correlator. The result is
persisted, fanned out to WS subscribers, and — on PROMOTED — pushed to
Twin via `TwinSyncClient`.
"""

from __future__ import annotations

import asyncio
import time
from datetime import UTC, datetime
from typing import Any

from src.common.logging import logger
from src.ingest.correlator import get_correlator
from src.ingest.dedup import get_dedup
from src.ingest.flap import get_flap_detector
from src.ingest.metrics import (
    ALARMS_DEDUPED,
    ALARMS_RECEIVED,
    CORRELATOR_OPEN_CLUSTERS,
    NORMALIZE_LATENCY,
    SITUATIONS_CLOSED,
    SITUATIONS_FLAPPING,
    SITUATIONS_NEW,
    SITUATIONS_PROMOTED,
    TELEMETRY_SAMPLES,
    TWIN_SYNC_OUTCOME,
)
from src.ingest.normalizers import (
    normalize_gnmi_update,
    normalize_snmp_trap,
    normalize_syslog_line,
)
from src.common.config import settings
from src.ingest.historian_backend import get_backend as get_telemetry_backend
from src.ingest.link_state_events import record_state_event
from src.ingest.state_machine import get_state_machine
from src.ingest.store import TelemetrySample, get_store
from src.ingest.twin_sync import get_twin_sync, make_payload
from src.ingest.types import NormalizedAlarm, Situation
from src.ingest.ws_hub import get_hub


async def ingest_syslog_line(
    line: str,
    *,
    tenant_id: str | None = None,
    received_at: datetime | None = None,
) -> NormalizedAlarm | None:
    start = time.perf_counter()
    alarm = normalize_syslog_line(
        line, received_at=received_at, tenant_id=tenant_id,
    )
    NORMALIZE_LATENCY.labels("syslog").observe(time.perf_counter() - start)
    if alarm is None:
        return None
    ALARMS_RECEIVED.labels("syslog").inc()
    await _process_alarm(alarm)
    return alarm


async def ingest_snmp_trap(
    trap: dict[str, Any],
    *,
    tenant_id: str | None = None,
    received_at: datetime | None = None,
) -> NormalizedAlarm | None:
    start = time.perf_counter()
    alarm = normalize_snmp_trap(
        trap, received_at=received_at, tenant_id=tenant_id,
    )
    NORMALIZE_LATENCY.labels("snmp").observe(time.perf_counter() - start)
    if alarm is None:
        return None
    ALARMS_RECEIVED.labels("snmp").inc()
    await _process_alarm(alarm)
    return alarm


async def ingest_gnmi_update(
    update: dict[str, Any],
    *,
    tenant_id: str | None = None,
    received_at: datetime | None = None,
) -> NormalizedAlarm | None:
    start = time.perf_counter()
    alarm = normalize_gnmi_update(
        update, received_at=received_at, tenant_id=tenant_id,
    )
    NORMALIZE_LATENCY.labels("gnmi").observe(time.perf_counter() - start)
    if alarm is None:
        return None
    ALARMS_RECEIVED.labels("gnmi").inc()
    await _process_alarm(alarm)
    return alarm


async def ingest_telemetry_batch(
    samples: list[dict[str, Any]],
    *,
    tenant_id: str | None = None,
) -> int:
    """Counter-sample stream — bypasses the alarm pipeline. Writes to the
    historian backend (memory or postgres per
    ``settings.telemetry_backend``, Iter 4 deep-gap C) and emits one
    Prometheus counter per accepted sample."""
    backend = get_telemetry_backend()
    written = 0
    for s in samples:
        device = s.get("device")
        metric = s.get("metric")
        value = s.get("value")
        if device is None or metric is None or value is None:
            continue
        try:
            value_f = float(value)
        except (TypeError, ValueError):
            continue
        ts_raw = s.get("ts") or s.get("recorded_at")
        recorded_at = _parse_ts(ts_raw) or datetime.now(tz=UTC)
        backend.add_telemetry(TelemetrySample(
            device=str(device),
            metric_name=str(metric),
            metric_value=value_f,
            recorded_at=recorded_at,
            labels=dict(s.get("labels") or {}),
            tenant_id=tenant_id or "00000000-0000-0000-0000-000000000001",
        ))
        written += 1
    TELEMETRY_SAMPLES.inc(written)
    return written


def _parse_ts(raw: object) -> datetime | None:
    if raw is None:
        return None
    if isinstance(raw, datetime):
        return raw if raw.tzinfo else raw.replace(tzinfo=UTC)
    if isinstance(raw, str):
        try:
            ts = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            return ts if ts.tzinfo else ts.replace(tzinfo=UTC)
        except ValueError:
            return None
    return None


async def _process_alarm(alarm: NormalizedAlarm) -> None:
    store = get_store()
    store.add_alarm(alarm)
    # Iter 10 A2/A4 (2026-06-01) — persist interface_up/_down transitions
    # to link_state_events so the link-metrics refresh job can roll up
    # 30/180-day downtime + 90-day reliability per link. Best-effort:
    # PG outages must not stall the alarm hot path.
    if settings.telemetry_backend == "postgres":
        # H35: record_state_event uses blocking psycopg.connect; run off
        # the event loop so it doesn't stall the alarm hot path.
        await asyncio.to_thread(record_state_event, alarm)
    dedup = get_dedup()
    if not dedup.should_emit(alarm):
        ALARMS_DEDUPED.inc()
        return

    correlator = get_correlator()
    correlation = correlator.correlate(alarm)
    CORRELATOR_OPEN_CLUSTERS.set(correlator.open_clusters())

    state_machine = get_state_machine()
    situation, transitioned = state_machine.on_correlated(
        correlation.situation, alarm,
        is_new_cluster=correlation.is_new_cluster,
    )

    if get_flap_detector().record(alarm):
        situation.metadata["flapping"] = True
        SITUATIONS_FLAPPING.inc()

    store.upsert_situation(situation)
    await _emit_events(situation, alarm, transitioned, correlation.is_new_cluster)
    if transitioned == "PROMOTED":
        await _push_twin_sync(situation, alarm)


async def _emit_events(
    situation: Situation,
    alarm: NormalizedAlarm,
    transitioned: str | None,
    is_new_cluster: bool,
) -> None:
    hub = get_hub()
    if is_new_cluster:
        SITUATIONS_NEW.inc()
        await hub.publish(
            "situation.new", _envelope(situation), tenant_id=situation.tenant_id
        )
    if transitioned == "PROMOTED":
        SITUATIONS_PROMOTED.inc()
        await hub.publish(
            "situation.promoted",
            _envelope(situation, headline_alarm=alarm.alarm_type),
            tenant_id=situation.tenant_id,
        )
    elif transitioned == "CLOSED":
        SITUATIONS_CLOSED.inc()
        await hub.publish(
            "situation.closed", _envelope(situation, verdict=situation.verdict),
            tenant_id=situation.tenant_id,
        )


def _envelope(situation: Situation, **extras: Any) -> dict[str, Any]:
    base = {
        "situation_id": situation.situation_id,
        "status": situation.status,
        "severity": situation.severity,
        "headline_alarm": situation.headline_alarm,
        "primary_device": situation.primary_device,
        "primary_interface": situation.primary_interface,
        "alarm_count": situation.alarm_count,
        "detected_at": situation.detected_at.isoformat(),
        "metadata": situation.metadata,
    }
    base.update({k: v for k, v in extras.items() if v is not None})
    return base


async def _push_twin_sync(situation: Situation, alarm: NormalizedAlarm) -> None:
    if not situation.primary_device:
        return
    property_name, value = _property_for(situation.headline_alarm)
    if property_name is None:
        return
    client = get_twin_sync()
    payload = make_payload(
        device=situation.primary_device,
        property=property_name,
        value=value,
        source_alarm_id=alarm.alarm_id,
        tenant_id=situation.tenant_id,
        observed_at=alarm.detected_at,
    )
    try:
        ok = await asyncio.wait_for(client.sync(payload), timeout=10.0)
        TWIN_SYNC_OUTCOME.labels("ok" if ok else "queued").inc()
    except (TimeoutError, asyncio.CancelledError):
        TWIN_SYNC_OUTCOME.labels("timeout").inc()
        logger.bind(process="ingest").warning(
            "twin sync timed out", device=situation.primary_device,
        )


_TWIN_PROPERTY_MAP: dict[str, tuple[str, Any]] = {
    "interface_down":     ("oper_status", "DOWN"),
    "interface_up":       ("oper_status", "UP"),
    "bgp_session_drop":   ("bgp_session_status", "DOWN"),
    "bgp_lost":           ("bgp_session_status", "DOWN"),
    "bgp_established":    ("bgp_session_status", "UP"),
    "device_unreachable": ("oper_status", "DOWN"),
    "chassis_degraded":   ("oper_status", "DOWN"),
    "device_reachable":   ("oper_status", "UP"),
}


def _property_for(alarm_type: str) -> tuple[str | None, Any]:
    """Map headline alarm to (twin property, value)."""
    mapped = _TWIN_PROPERTY_MAP.get(alarm_type)
    if mapped is None:
        return None, None
    return mapped


__all__ = [
    "ingest_gnmi_update",
    "ingest_snmp_trap",
    "ingest_syslog_line",
    "ingest_telemetry_batch",
]
