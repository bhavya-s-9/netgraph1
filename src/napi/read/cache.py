"""Per-query-type TTL cache.

Prevents hammering devices (and the sim) when the same query is repeated.
TTLs are per-query-type because the underlying cost differs by orders of
magnitude — config (RESTCONF) is expensive, show interfaces is cheap.

  config             5 min  — RESTCONF get-config is the heaviest
  bgp_table          30 s   — BGP table can be megabytes
  isis_state         30 s
  interface_counters 5 s    — fresh enough for dashboards, light enough on devs
  show_interfaces    5 s

Audit gap #13 — unify on monotonic time. TTL is always evaluated against
`time.monotonic()` so process pauses + wall-clock skew can't drift entries
into a fake-fresh state. The wall-clock `cached_at` is preserved as an
informational field on the cache entry for display, never for expiry checks.

Audit gap #14 — bounded `_locks`. We LRU-bound the lock map and lazily evict
locks that are no longer held; previously the map grew by one entry per
unique `(query, hostname)` pair forever.

Audit gap #30 — tenant key. All cache ops carry `tenant_id` (default "default")
so tenants don't read each other's cached BGP tables.
"""

from __future__ import annotations

import asyncio
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from src.napi.read.drivers.base import QueryType

DEFAULT_TTL_SECONDS: dict[QueryType, float] = {
    "config": 300.0,
    "bgp_table": 30.0,
    "isis_state": 30.0,
    "interface_counters": 5.0,
    "show_interfaces": 5.0,
}

DEFAULT_MAX_LOCKS = 10_000


@dataclass(frozen=True, slots=True)
class _Entry:
    value: Any
    expires_at_mono: float
    cached_at_wall: datetime


@dataclass
class CacheStats:
    hits: int = 0
    misses: int = 0
    invalidations: int = 0
    coalesced_waits: int = 0
    lock_evictions: int = 0


CacheKey = tuple[str, QueryType, str]  # (tenant_id, query, hostname)


@dataclass
class TtlCache:
    ttl_seconds: dict[QueryType, float] = field(
        default_factory=lambda: dict(DEFAULT_TTL_SECONDS)
    )
    max_locks: int = DEFAULT_MAX_LOCKS
    _store: dict[CacheKey, _Entry] = field(default_factory=dict)
    _locks: OrderedDict[CacheKey, asyncio.Lock] = field(default_factory=OrderedDict)
    stats: CacheStats = field(default_factory=CacheStats)

    def _now(self) -> float:
        return time.monotonic()

    def _lock_for(self, key: CacheKey) -> asyncio.Lock:
        lock = self._locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[key] = lock
        else:
            self._locks.move_to_end(key)
        # Evict unheld locks if we're over cap.
        while len(self._locks) > self.max_locks:
            oldest_key, oldest_lock = next(iter(self._locks.items()))
            if oldest_lock.locked():
                # Cycle through to find an unheld one.
                self._locks.move_to_end(oldest_key)
                continue
            self._locks.popitem(last=False)
            self.stats.lock_evictions += 1
        return lock

    async def get_or_fetch(
        self,
        query: QueryType,
        hostname: str,
        fetcher: Callable[[], Awaitable[Any]],
        *,
        tenant_id: str = "default",
    ) -> Any:
        key: CacheKey = (tenant_id, query, hostname)
        now = self._now()
        entry = self._store.get(key)
        if entry is not None and entry.expires_at_mono > now:
            self.stats.hits += 1
            return entry.value

        lock = self._lock_for(key)
        if lock.locked():
            self.stats.coalesced_waits += 1
        async with lock:
            entry = self._store.get(key)
            now = self._now()
            if entry is not None and entry.expires_at_mono > now:
                self.stats.hits += 1
                return entry.value
            self.stats.misses += 1
            value = await fetcher()
            ttl = self.ttl_seconds.get(query, 30.0)
            self._store[key] = _Entry(
                value=value,
                expires_at_mono=now + ttl,
                cached_at_wall=datetime.now(UTC),
            )
            return value

    def invalidate(
        self,
        query: QueryType,
        hostname: str,
        *,
        tenant_id: str = "default",
    ) -> None:
        if self._store.pop((tenant_id, query, hostname), None) is not None:
            self.stats.invalidations += 1

    def invalidate_hostname(
        self, hostname: str, *, tenant_id: str | None = None
    ) -> None:
        keys = [
            k
            for k in self._store
            if k[2] == hostname and (tenant_id is None or k[0] == tenant_id)
        ]
        for k in keys:
            self._store.pop(k, None)
            self.stats.invalidations += 1

    def reset(self) -> None:
        self._store.clear()
        self._locks.clear()
        self.stats = CacheStats()
