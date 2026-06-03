"""In-memory dedup engine.

Per `docs_netgraph/06-algorithm_notes.md` § Dedup + Iter 3 decision #3
(NetoAI uses in-memory; Postgres-backed deferred).

Key: `(device, alarm_type, interface_or_*)`.
Window: 60 s default, override-able per alarm type.

The dedup window starts at the first sighting and counts down; subsequent
alarms with the same key inside the window are dropped. Counter on every
drop so the pipeline metric `ingest_dedup_dropped_total` is accurate.

Sweeping: when the cache reaches `MAX_ENTRIES`, the oldest 10% is purged.
"""

from __future__ import annotations

import threading
from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Final

from src.ingest.types import NormalizedAlarm

DEFAULT_WINDOW_SEC: Final[int] = 60
MAX_ENTRIES: Final[int] = 50_000


# Per-alarm-type override map. Empty by default — caller can pass overrides.
_DEFAULT_OVERRIDES: Mapping[str, int] = {
    # Recovery alarms — short window so close-events don't get suppressed
    "interface_up":            10,
    "bgp_established":         10,
    "ospf_adjacency_up":       10,
    "isis_adjacency_up":       10,
    "lsp_up":                  10,
    # Flap-prone alarm types — slightly tighter to keep counters honest
    "bgp_flapping":            30,
    "mac_flapping":            30,
}


@dataclass(slots=True)
class _Entry:
    last_seen: datetime
    hit_count: int = 0


@dataclass(slots=True)
class DedupStats:
    """Process-local dedup counters."""

    accepted: int = 0
    suppressed: int = 0
    overrides_applied: int = 0
    purged: int = 0

    def reset(self) -> None:
        self.accepted = 0
        self.suppressed = 0
        self.overrides_applied = 0
        self.purged = 0


class DedupEngine:
    """Thread-safe in-memory dedup."""

    def __init__(
        self,
        *,
        default_window_sec: int = DEFAULT_WINDOW_SEC,
        overrides: Mapping[str, int] | None = None,
    ) -> None:
        self._window = timedelta(seconds=default_window_sec)
        self._overrides = dict(overrides if overrides is not None else _DEFAULT_OVERRIDES)
        # H29: OrderedDict gives O(1) LRU eviction via move_to_end + popitem.
        self._cache: OrderedDict[tuple[str, str, str], _Entry] = OrderedDict()
        self._lock = threading.RLock()
        self.stats = DedupStats()

    def window_for(self, alarm_type: str) -> timedelta:
        if alarm_type in self._overrides:
            return timedelta(seconds=self._overrides[alarm_type])
        return self._window

    def should_emit(self, alarm: NormalizedAlarm) -> bool:
        """Return True if the alarm passes dedup and the caller should
        proceed; False if suppressed."""
        key = alarm.dedup_key
        now = alarm.detected_at if alarm.detected_at.tzinfo else (
            alarm.detected_at.replace(tzinfo=UTC)
        )
        window = self.window_for(alarm.alarm_type)
        if window != self._window:
            self.stats.overrides_applied += 1
        with self._lock:
            entry = self._cache.get(key)
            if entry is not None and (now - entry.last_seen) < window:
                entry.hit_count += 1
                entry.last_seen = now
                self._cache.move_to_end(key)  # mark as recently used
                self.stats.suppressed += 1
                return False
            self._cache[key] = _Entry(last_seen=now, hit_count=0)
            self.stats.accepted += 1
            if len(self._cache) > MAX_ENTRIES:
                self._purge_oldest()
            return True

    def _purge_oldest(self) -> None:
        # H29: O(1) per eviction via popitem(last=False) on the OrderedDict.
        to_evict = MAX_ENTRIES // 10
        for _ in range(to_evict):
            if not self._cache:
                break
            self._cache.popitem(last=False)
            self.stats.purged += 1

    def hit_count(self, alarm: NormalizedAlarm) -> int:
        with self._lock:
            entry = self._cache.get(alarm.dedup_key)
            return entry.hit_count if entry else 0

    def reset(self) -> None:
        with self._lock:
            self._cache.clear()
            self.stats.reset()

    def __len__(self) -> int:
        return len(self._cache)


_ENGINE: DedupEngine | None = None


def get_dedup() -> DedupEngine:
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = DedupEngine()
    return _ENGINE


def reset_dedup() -> None:
    global _ENGINE
    if _ENGINE is not None:
        _ENGINE.reset()
    _ENGINE = None


# Suppress unused-import on `field` when ruff/mypy disagree about
# dataclass internals across versions.
_ = field


__all__ = [
    "DEFAULT_WINDOW_SEC",
    "DedupEngine",
    "DedupStats",
    "get_dedup",
    "reset_dedup",
]
