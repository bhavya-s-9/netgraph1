"""Post-push verification — runs a probe sweep over the affected services
and decides whether the change regressed anything.

Round-5 acceptance:
  - Verification window: 5–10 minutes, NOT 3 minutes (3 probes is too weak).
  - Explicit regression ruleset, not binary: regression = ≥2 services
    degraded for ≥120 s post-push.
  - The watcher is a synchronous-but-tickable construct in v2 so tests can
    drive it deterministically. v3 spawns it on the async task queue.

The watcher leans on the existing `health_prober` + sim probe machinery. It
reads back the latest probe verdicts and counts those that regressed since
the freeze point.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

from src.napi.write.change_state_store import VerificationResult


@dataclass(frozen=True, slots=True)
class ServiceProbeSnapshot:
    service_id: str
    verdict: Literal["healthy", "degraded", "down", "maintenance", "unknown"]
    observed_at: datetime


@dataclass(frozen=True, slots=True)
class VerificationRequest:
    services_to_watch: tuple[str, ...]
    window_seconds: int  # 300–600 per acceptance
    probe_interval_seconds: int  # 30s default
    degraded_threshold_seconds: int  # 120s per acceptance
    degraded_services_threshold: int  # ≥2 per acceptance


_STATUS_TO_VERDICT = {
    "HEALTHY": "healthy",
    "DEGRADED": "degraded",
    "DOWN": "down",
    "FLAPPING": "degraded",
    "MAINTENANCE": "maintenance",
    "UNKNOWN": "unknown",
}


def _default_probe_reader(service_ids: tuple[str, ...]) -> list[ServiceProbeSnapshot]:
    """Default probe-result reader — pulls from the in-process service_health
    store. v3 swap: call NAPI-Read."""
    from src.twin.store.service_health import store as health_store
    now = datetime.now(UTC)
    out: list[ServiceProbeSnapshot] = []
    for sid in service_ids:
        sh = health_store().get(sid)
        if sh is None:
            out.append(ServiceProbeSnapshot(
                service_id=sid, verdict="unknown", observed_at=now,
            ))
            continue
        verdict = _STATUS_TO_VERDICT.get(sh.status, "unknown")
        observed = sh.last_probe_at or now
        if observed.tzinfo is None:
            observed = observed.replace(tzinfo=UTC)
        out.append(ServiceProbeSnapshot(
            service_id=sid,
            verdict=verdict,  # type: ignore[arg-type]
            observed_at=observed,
        ))
    return out


async def run_verification(
    req: VerificationRequest,
    *,
    probe_reader: Callable[[tuple[str, ...]], list[ServiceProbeSnapshot]] | None = None,
    clock: Callable[[], datetime] | None = None,
    sleep: Callable[[float], Awaitable[None]] | None = None,
) -> VerificationResult:
    """Run the verification window. Audit 4.2: this is now `async def` —
    the production sleep is `asyncio.sleep(...)`, NOT a no-op lambda
    (which busy-spun under default wiring). The executor `await`s it
    directly instead of `to_thread`-offloading the sync version.

    Tests pass a fast-forward `sleep` (e.g. an awaitable that returns
    immediately) plus a stubbed `clock` that advances by
    `probe_interval_seconds` per call so the loop terminates
    deterministically without real wall-clock sleeps."""
    if not 300 <= req.window_seconds <= 600:
        raise ValueError("window_seconds must be 300–600 per Round-5 acceptance")
    reader = probe_reader or _default_probe_reader
    clock = clock or (lambda: datetime.now(UTC))
    if sleep is None:
        # Real production default: cooperative await on the event loop.
        async def _real_sleep(s: float) -> None:
            await asyncio.sleep(s)
        sleep = _real_sleep
    started = clock()
    deadline = started + timedelta(seconds=req.window_seconds)
    # Track how long each service has been continuously degraded.
    degraded_since: dict[str, datetime] = {}
    probes_run = 0
    while clock() < deadline:
        snaps = reader(req.services_to_watch)
        probes_run += 1
        for s in snaps:
            if s.verdict in ("degraded", "down"):
                degraded_since.setdefault(s.service_id, s.observed_at)
            else:
                degraded_since.pop(s.service_id, None)
        now = clock()
        long_degraded = [
            sid for sid, since in degraded_since.items()
            if (now - since).total_seconds() >= req.degraded_threshold_seconds
        ]
        if len(long_degraded) >= req.degraded_services_threshold:
            return VerificationResult(
                started_at=started,
                ended_at=now,
                window_seconds=req.window_seconds,
                probes_run=probes_run,
                services_observed=len(req.services_to_watch),
                services_degraded=len(long_degraded),
                degraded_threshold_seconds=req.degraded_threshold_seconds,
                regression_detected=True,
                regression_reason=(
                    f"{len(long_degraded)} services degraded "
                    f"for ≥{req.degraded_threshold_seconds}s "
                    f"({long_degraded[:5]}…)"
                ),
            )
        await sleep(req.probe_interval_seconds)
    ended = clock()
    return VerificationResult(
        started_at=started,
        ended_at=ended,
        window_seconds=req.window_seconds,
        probes_run=probes_run,
        services_observed=len(req.services_to_watch),
        services_degraded=len(degraded_since),
        degraded_threshold_seconds=req.degraded_threshold_seconds,
        regression_detected=False,
        regression_reason=None,
    )
