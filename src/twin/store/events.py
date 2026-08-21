"""Twin event bus — in-memory pub/sub for normalised events.

Phase 1 stand-in for what becomes a Redis/NATS stream in v3. The Splunk
Adapter publishes here; agents and the historian pull.

Audit gap #6 — hot/cold split. A deque-with-maxlen evicts oldest; under a
storm that's exactly the incident-trigger events you want to keep. Instead:

  hot ring  (always kept)   — composite=True, severity in {error, critical},
                              SOAR action results, ITSI notables. Small cap.
  cold ring (reservoir)     — everything else. When full, falls back to
                              reservoir sampling so every event has equal
                              chance of survival (Algorithm R).

Audit gap #28 — degraded-mode: if a downstream consumer is unhealthy and
publishes fail, we increment `publish_failures` and continue serving
producers. The bus never raises on publish; consumers poll, they don't push.

Audit gap #30 — tenant_id keying. Each event is stored with the publishing
tenant; `recent()` filters by tenant.

Audit gap #29 — singleton boundary. The module-level `bus()` accessor is the
v2 shortcut. v3 will replace it with an HTTP+Redis client behind the same
interface; producers should always go through `bus()` rather than touching
the singleton directly so the swap is contained.
"""

from __future__ import annotations

import collections
import random
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

DEFAULT_HOT_CAPACITY = 2_048
DEFAULT_COLD_CAPACITY = 16_384

_HOT_SEVERITIES = frozenset({"error", "critical"})


def _is_hot(event: dict[str, Any]) -> bool:
    if event.get("composite") is True:
        return True
    if str(event.get("severity", "")).lower() in _HOT_SEVERITIES:
        return True
    return str(event.get("source", "")) in ("itsi_notable", "soar_action")


@dataclass
class EventBusStats:
    published: int = 0
    published_hot: int = 0
    published_cold: int = 0
    evicted_hot: int = 0
    reservoir_replaced_cold: int = 0
    reservoir_skipped_cold: int = 0
    publish_failures: int = 0
    last_published_at: datetime | None = None


@dataclass
class EventBus:
    hot_capacity: int = DEFAULT_HOT_CAPACITY
    cold_capacity: int = DEFAULT_COLD_CAPACITY
    _hot: collections.deque[dict[str, Any]] = field(init=False)
    _cold: list[dict[str, Any]] = field(default_factory=list)
    _cold_seen: int = 0  # total cold-tier events ever offered (for reservoir R)
    stats: EventBusStats = field(default_factory=EventBusStats)

    def __post_init__(self) -> None:
        self._hot = collections.deque(maxlen=self.hot_capacity)

    def _publish_hot(self, event: dict[str, Any]) -> None:
        was_full = len(self._hot) >= self.hot_capacity
        self._hot.append(event)
        self.stats.published_hot += 1
        if was_full:
            self.stats.evicted_hot += 1

    def _publish_cold(self, event: dict[str, Any]) -> None:
        self._cold_seen += 1
        if len(self._cold) < self.cold_capacity:
            self._cold.append(event)
            self.stats.published_cold += 1
            return
        # Reservoir sampling (Algorithm R): each new event has cold_capacity /
        # cold_seen probability of replacing a random existing event.
        j = random.randint(0, self._cold_seen - 1)
        if j < self.cold_capacity:
            self._cold[j] = event
            self.stats.published_cold += 1
            self.stats.reservoir_replaced_cold += 1
        else:
            self.stats.reservoir_skipped_cold += 1

    def publish(self, event: dict[str, Any], *, tenant_id: str = "default") -> bool:
        """Publish an event. Returns True on accept, False on degraded-mode drop.

        Note: in v2 in-memory bus we always accept. Returning a bool keeps the
        contract honest for the v3 swap when a real backend can fail.
        """
        try:
            tagged = dict(event)
            tagged.setdefault("tenant_id", tenant_id)
            if _is_hot(tagged):
                self._publish_hot(tagged)
            else:
                self._publish_cold(tagged)
            self.stats.published += 1
            self.stats.last_published_at = datetime.now(UTC)
            return True
        except Exception:
            self.stats.publish_failures += 1
            return False

    def recent(
        self,
        limit: int = 100,
        *,
        since_event_id: str | None = None,
        tenant_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """Most-recent events. Hot first (last-N hot), then cold to fill.

        Cold tier under reservoir sampling has no useful ordering by index;
        callers wanting strict recency should poll the hot tier.
        """
        merged = list(self._hot) + list(self._cold)
        if tenant_id is not None:
            merged = [e for e in merged if e.get("tenant_id") == tenant_id]
        if since_event_id is not None:
            for i, ev in enumerate(merged):
                if ev.get("event_id") == since_event_id:
                    merged = merged[i + 1 :]
                    break
        return merged[-limit:]

    def hot(self, limit: int = 100) -> list[dict[str, Any]]:
        return list(self._hot)[-limit:]

    def cold_sample(self, limit: int = 100) -> list[dict[str, Any]]:
        return self._cold[-limit:]

    def size(self) -> int:
        return len(self._hot) + len(self._cold)

    def is_healthy(self) -> bool:
        """Degraded-mode predicate. In v2 the in-memory bus is always healthy;
        v3 will probe Redis liveness."""
        return True

    def reset(self) -> None:
        self._hot.clear()
        self._cold.clear()
        self._cold_seen = 0
        self.stats = EventBusStats()


_BUS = EventBus()


def bus() -> EventBus:
    return _BUS
