"""In-memory store for alarms, situations, and historian samples.

Per `docs_netgraph/04-data_model.md` schemas (`raw_alarms`, `situations`,
`raw_telemetry`) + Iter 3 decision #7 (non-partitioned tables for v1; the
in-memory store mirrors the same shape so the Postgres-backed
implementation in Iter 4+ can swap behind the same protocol).

This module deliberately keeps the API tiny: `add_alarm`, `upsert_situation`,
`get_situation`, `list_situations`, `add_telemetry`. Postgres support is a
sibling implementation hidden behind `SIM_SKIP_DB_WRITES=1` for v1.
"""

from __future__ import annotations

import threading
from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from src.ingest.types import NormalizedAlarm, Situation, SituationStatus

MAX_ALARMS = 100_000
MAX_TELEMETRY = 1_000_000


@dataclass(slots=True)
class TelemetrySample:
    """Single counter datapoint — mirrors `raw_telemetry`."""

    device: str
    metric_name: str
    metric_value: float
    recorded_at: datetime
    labels: dict[str, Any] = field(default_factory=dict)
    tenant_id: str = "00000000-0000-0000-0000-000000000001"


class InMemoryStore:
    """Per-process store. Thread-safe; idempotent inserts where possible."""

    def __init__(self) -> None:
        self._alarms: dict[str, NormalizedAlarm] = {}
        self._alarm_order: deque[str] = deque(maxlen=MAX_ALARMS)
        self._situations: dict[str, Situation] = {}
        self._telemetry: deque[TelemetrySample] = deque(maxlen=MAX_TELEMETRY)
        self._lock = threading.RLock()

    # ---- alarms ---------------------------------------------------------

    def add_alarm(self, alarm: NormalizedAlarm) -> None:
        with self._lock:
            if alarm.alarm_id in self._alarms:
                return
            if len(self._alarm_order) == MAX_ALARMS:
                evicted = self._alarm_order.popleft()
                self._alarms.pop(evicted, None)
            self._alarms[alarm.alarm_id] = alarm
            self._alarm_order.append(alarm.alarm_id)

    def get_alarm(self, alarm_id: str) -> NormalizedAlarm | None:
        with self._lock:
            return self._alarms.get(alarm_id)

    def list_alarms(self, *, limit: int = 100) -> list[NormalizedAlarm]:
        with self._lock:
            ids = list(self._alarm_order)[-limit:]
            return [self._alarms[i] for i in ids if i in self._alarms]

    # ---- situations -----------------------------------------------------

    def upsert_situation(self, situation: Situation) -> None:
        with self._lock:
            self._situations[situation.situation_id] = situation

    def get_situation(self, situation_id: str) -> Situation | None:
        with self._lock:
            return self._situations.get(situation_id)

    def list_situations(
        self,
        *,
        statuses: Iterable[SituationStatus] | None = None,
        limit: int = 100,
    ) -> list[Situation]:
        with self._lock:
            allowed = set(statuses) if statuses is not None else None
            out = [
                s for s in self._situations.values()
                if allowed is None or s.status in allowed
            ]
            out.sort(key=lambda s: s.detected_at, reverse=True)
            return out[:limit]

    def active_situations(self) -> list[Situation]:
        return self.list_situations(
            statuses=("NEW", "ENRICHING", "PROMOTED",
                      "AWAITING_APPROVAL", "APPROVED", "EXECUTING"),
            limit=10_000,
        )

    # ---- telemetry ------------------------------------------------------

    def add_telemetry(self, sample: TelemetrySample) -> None:
        with self._lock:
            self._telemetry.append(sample)

    def telemetry_for(
        self,
        device: str,
        metric: str,
        *,
        limit: int = 1024,
    ) -> list[TelemetrySample]:
        with self._lock:
            # H28: sort oldest-first by recorded_at; Python's stable sort
            # preserves insertion order for same-timestamp ties, giving
            # deterministic microsecond ordering without a sequence field.
            out = sorted(
                (s for s in self._telemetry
                 if s.device == device and s.metric_name == metric),
                key=lambda s: s.recorded_at,
            )
            return out[-limit:]  # most-recent `limit` samples, oldest first

    # ---- maintenance ----------------------------------------------------

    def reset(self) -> None:
        with self._lock:
            self._alarms.clear()
            self._alarm_order.clear()
            self._situations.clear()
            self._telemetry.clear()

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {
                "alarms": len(self._alarms),
                "situations": len(self._situations),
                "telemetry_samples": len(self._telemetry),
            }


_STORE: InMemoryStore | None = None


def get_store() -> InMemoryStore:
    global _STORE
    if _STORE is None:
        _STORE = InMemoryStore()
    return _STORE


def reset_store() -> None:
    global _STORE
    if _STORE is not None:
        _STORE.reset()
    _STORE = None


__all__ = [
    "InMemoryStore",
    "TelemetrySample",
    "get_store",
    "reset_store",
]
