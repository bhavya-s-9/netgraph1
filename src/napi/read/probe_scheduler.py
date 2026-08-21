"""Probe scheduler — multi-vantage probing with rate limit + rotation.

Round-5 acceptance + post-audit:
  * 3-strike × 60s cadence ≥ 180s detection
  * 15–30 min hold-down (class-dependent) before declaring RESOLVED
  * Multi-vantage probing + correlation — K vantage POPs per service
  * Per-device probe-rate limit + stagger — avoid control-plane DDoS
  * DSCP-marked probes per service class  (handled in health_prober)
  * Cloud Connect → DX_VISIBILITY          (handled in health_prober)

Audit gap #21 — vantage rotation. Each service has a rotating *pool* of
candidate vantages; every `VANTAGE_ROTATION_PERIOD` cadences the active K
vantages shift by one in the pool. If a vantage shares fate with the
service path (same carrier / cable), the rotation eventually exposes that
blind spot rather than keeping it forever.

Audit gap #22 — vantage load balancing. `pick_vantages_balanced` walks the
candidate pool in least-loaded-first order so hot POPs (Paris) don't
silently saturate while quieter POPs sit idle.

Audit gap #25 — defensive pool. Pool entries are filtered for non-empty
strings and uniqueness; if the pool ends up smaller than K, we warn through
`pool_too_small` stat and probe with what we have rather than silently
returning zero vantages.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from src.napi.read.health_prober import (
    ProbeResult,
    fault_injector,
    link_fault_injector,
    probe,
)
from src.twin.store.service_health import ServiceHealthStore, store

DEFAULT_CADENCE_SECONDS = 60.0
DEFAULT_VANTAGES_PER_SERVICE = 2
DEFAULT_PROBES_PER_POP_PER_SECOND = 50
DEFAULT_VANTAGE_POOL_SIZE = 4   # K active + 2 spares per service for rotation
VANTAGE_ROTATION_PERIOD = 30    # rotate active set every 30 cadences (~30 min @ 60s)


@dataclass(frozen=True, slots=True)
class ServiceProbeTarget:
    service_id: str
    service_class: str
    endpoint_a_pop: str
    endpoint_b_pop: str
    has_cloud_endpoint: bool
    vantage_pops: tuple[str, ...]                       # active K
    vantage_pool: tuple[str, ...] = ()                  # full pool for rotation
    path_link_ids: tuple[str, ...] = ()
    path_device_hostnames: tuple[str, ...] = ()
    tenant_id: str = "default"


@dataclass
class ProbeSchedulerStats:
    cadences: int = 0
    probes_issued: int = 0
    probes_rate_limited: int = 0
    services_tracked: int = 0
    vantage_rotations: int = 0
    pool_too_small: int = 0
    last_cadence_at: datetime | None = None


@dataclass
class _PopRateLimiter:
    """Token-bucket-style per-POP rate limiter."""

    capacity_per_second: int
    _ring: dict[str, deque[float]] = field(default_factory=dict)

    def try_acquire(self, pop: str, *, now: float | None = None) -> bool:
        moment = now if now is not None else time.monotonic()
        bucket = self._ring.setdefault(pop, deque())
        cutoff = moment - 1.0
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= self.capacity_per_second:
            return False
        bucket.append(moment)
        return True

    def load(self, pop: str, *, now: float | None = None) -> int:
        moment = now if now is not None else time.monotonic()
        bucket = self._ring.get(pop)
        if not bucket:
            return 0
        cutoff = moment - 1.0
        return sum(1 for ts in bucket if ts >= cutoff)


def _defensive_pool(candidate_pops: Iterable[str], exclude: set[str]) -> list[str]:
    """Audit gap #25 — filter null/empty + dedupe; preserve sort for determinism."""
    seen: set[str] = set()
    out: list[str] = []
    for pop in candidate_pops:
        if not pop or not isinstance(pop, str):
            continue
        if pop in exclude or pop in seen:
            continue
        seen.add(pop)
        out.append(pop)
    return sorted(out)


def pick_vantages(
    candidate_pops: Iterable[str],
    exclude: set[str],
    *,
    k: int,
    seed_token: str,
) -> tuple[str, ...]:
    """Original (non-balanced) picker — kept for backwards-compat tests."""
    pool = _defensive_pool(candidate_pops, exclude)
    if not pool:
        return ()
    offset = sum(ord(c) for c in seed_token) % len(pool)
    rotated = pool[offset:] + pool[:offset]
    return tuple(rotated[:k])


def build_vantage_pool(
    candidate_pops: Iterable[str],
    exclude: set[str],
    *,
    pool_size: int = DEFAULT_VANTAGE_POOL_SIZE,
    seed_token: str,
) -> tuple[str, ...]:
    """Build a rotatable pool. Audit gap #21 + #25."""
    pool = _defensive_pool(candidate_pops, exclude)
    if not pool:
        return ()
    offset = sum(ord(c) for c in seed_token) % len(pool)
    rotated = pool[offset:] + pool[:offset]
    return tuple(rotated[:pool_size])


def active_vantages(
    pool: tuple[str, ...], *, k: int, rotation_step: int
) -> tuple[str, ...]:
    """Active K from the pool, shifted by `rotation_step`. Audit gap #21."""
    if not pool:
        return ()
    n = len(pool)
    actual_k = min(k, n)
    start = rotation_step % n
    return tuple(pool[(start + i) % n] for i in range(actual_k))


@dataclass
class ProbeScheduler:
    targets: list[ServiceProbeTarget] = field(default_factory=list)
    cadence_seconds: float = DEFAULT_CADENCE_SECONDS
    probes_per_pop_per_second: int = DEFAULT_PROBES_PER_POP_PER_SECOND
    rotation_period: int = VANTAGE_ROTATION_PERIOD
    k_active: int = DEFAULT_VANTAGES_PER_SERVICE
    health_store: ServiceHealthStore = field(default_factory=store)
    stats: ProbeSchedulerStats = field(default_factory=ProbeSchedulerStats)
    _task: asyncio.Task[None] | None = field(init=False, default=None)
    _rate_limiter: _PopRateLimiter = field(init=False)

    def __post_init__(self) -> None:
        self._rate_limiter = _PopRateLimiter(self.probes_per_pop_per_second)

    def add_target(self, target: ServiceProbeTarget) -> None:
        # Defensive: if the pool is smaller than the K we want, record + warn.
        pool = target.vantage_pool or target.vantage_pops
        if pool and len(pool) < self.k_active:
            self.stats.pool_too_small += 1
        self.targets.append(target)
        self.health_store.register(
            target.service_id, target.service_class, tenant_id=target.tenant_id
        )
        self.stats.services_tracked = len(self.targets)

    def _vantages_for_cadence(
        self, target: ServiceProbeTarget, cadence_idx: int
    ) -> tuple[str, ...]:
        # Use the pool if present; rotate on every `rotation_period` cadences.
        pool = target.vantage_pool or target.vantage_pops
        if not pool:
            return ()
        rotation_step = cadence_idx // max(1, self.rotation_period)
        active = active_vantages(pool, k=self.k_active, rotation_step=rotation_step)
        if not active:
            return ()
        # Audit gap #22 — sort active by current load so the limiter doesn't
        # always hit the same POP first.
        return tuple(sorted(active, key=self._rate_limiter.load))

    async def tick_once(self, *, now: datetime | None = None) -> list[ProbeResult]:
        moment = now or datetime.now(UTC)
        cadence_idx_before = self.stats.cadences
        self.stats.cadences += 1
        self.stats.last_cadence_at = moment
        results: list[ProbeResult] = []
        seen_rotation_step = cadence_idx_before // max(1, self.rotation_period)
        new_rotation_step = self.stats.cadences // max(1, self.rotation_period)
        if new_rotation_step != seen_rotation_step:
            self.stats.vantage_rotations += 1

        for target in self.targets:
            vantage_results = {}
            chosen = self._vantages_for_cadence(target, cadence_idx_before)
            for vantage in chosen:
                if not self._rate_limiter.try_acquire(vantage):
                    self.stats.probes_rate_limited += 1
                    continue
                result = probe(
                    service_id=target.service_id,
                    service_class=target.service_class,
                    vantage_pop=vantage,
                    has_cloud_endpoint=target.has_cloud_endpoint,
                    measured_at=moment,
                    path_link_ids=target.path_link_ids,
                    path_device_hostnames=target.path_device_hostnames,
                )
                vantage_results[vantage] = result.verdict
                results.append(result)
                self.stats.probes_issued += 1
            if vantage_results:
                health = self.health_store.register(
                    target.service_id,
                    target.service_class,
                    tenant_id=target.tenant_id,
                )
                health.apply_probe_results(vantage_results, now=moment)
        return results

    async def start(self) -> None:
        if self._task is not None and not self._task.done():
            return
        self._task = asyncio.create_task(self._run(), name="probe_scheduler")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    async def _run(self) -> None:
        while True:
            await self.tick_once()
            await asyncio.sleep(self.cadence_seconds)


def build_targets_from_services(
    services: list[dict[str, Any]],
    candidate_vantage_pops: Iterable[str],
    *,
    k: int = DEFAULT_VANTAGES_PER_SERVICE,
    pool_size: int = DEFAULT_VANTAGE_POOL_SIZE,
    tenant_id: str = "default",
) -> list[ServiceProbeTarget]:
    pops = list(candidate_vantage_pops)
    out: list[ServiceProbeTarget] = []
    for svc in services:
        endpoints = {svc.get("endpoint_a_pop", ""), svc.get("endpoint_b_pop", "")}
        has_cloud = bool(svc.get("overlay_class")) and "cloud_connect" in str(
            svc.get("overlay_class")
        )
        seed = str(svc.get("id", ""))
        pool = build_vantage_pool(pops, endpoints, pool_size=pool_size, seed_token=seed)
        if not pool:
            continue
        active = active_vantages(pool, k=k, rotation_step=0)
        # Derive path identifiers (string lists) from the service manifest.
        path = svc.get("service_path") or ()
        path_devices = tuple(d for d in path if isinstance(d, str))
        path_segments = svc.get("path_segments") or ()
        path_links: tuple[str, ...] = tuple(
            seg["link_id"]
            for seg in path_segments
            if isinstance(seg, dict) and isinstance(seg.get("link_id"), str)
        )
        out.append(
            ServiceProbeTarget(
                service_id=str(svc["id"]),
                service_class=str(svc["service_class"]),
                endpoint_a_pop=str(svc.get("endpoint_a_pop", "")),
                endpoint_b_pop=str(svc.get("endpoint_b_pop", "")),
                has_cloud_endpoint=has_cloud,
                vantage_pops=active,
                vantage_pool=pool,
                path_link_ids=path_links,
                path_device_hostnames=path_devices,
                tenant_id=tenant_id,
            )
        )
    return out


def reset_for_tests() -> None:
    fault_injector().reset()
    link_fault_injector().reset()
    store().reset()
