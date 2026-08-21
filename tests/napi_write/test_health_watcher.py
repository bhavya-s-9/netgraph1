"""Health watcher — verification window + regression detection."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from src.napi.write.health_watcher import (
    ServiceProbeSnapshot,
    VerificationRequest,
    run_verification,
)


class _Clock:
    def __init__(self, start: datetime, step: float) -> None:
        self.t = start
        self.step = step

    def __call__(self) -> datetime:
        cur = self.t
        self.t = self.t + timedelta(seconds=self.step)
        return cur


async def _no_sleep(_s: float) -> None:
    """Awaitable no-op sleep — fast-forwards the loop in tests. The
    `_Clock` stub advances synthetic time so the deadline is reached
    without real wall-clock waiting."""


@pytest.mark.asyncio
async def test_window_outside_acceptance_range_raises() -> None:
    with pytest.raises(ValueError):
        await run_verification(VerificationRequest(
            services_to_watch=("svc-1",),
            window_seconds=120,  # below 300
            probe_interval_seconds=30,
            degraded_threshold_seconds=120,
            degraded_services_threshold=2,
        ))


@pytest.mark.asyncio
async def test_healthy_window_returns_no_regression() -> None:
    start = datetime(2026, 6, 12, 12, 0, tzinfo=UTC)
    clock = _Clock(start=start, step=30.0)
    healthy = [
        ServiceProbeSnapshot("svc-1", "healthy", start),
        ServiceProbeSnapshot("svc-2", "healthy", start),
    ]
    result = await run_verification(
        VerificationRequest(
            services_to_watch=("svc-1", "svc-2"),
            window_seconds=300,
            probe_interval_seconds=30,
            degraded_threshold_seconds=120,
            degraded_services_threshold=2,
        ),
        probe_reader=lambda _: list(healthy),
        clock=clock,
        sleep=_no_sleep,
    )
    assert result.regression_detected is False
    assert result.services_observed == 2


@pytest.mark.asyncio
async def test_one_long_degraded_below_threshold_no_regression() -> None:
    start = datetime(2026, 6, 12, 12, 0, tzinfo=UTC)
    clock = _Clock(start=start, step=30.0)
    # One service degraded throughout, but threshold is ≥2.
    def reader(_):
        return [
            ServiceProbeSnapshot("svc-1", "degraded", start),
            ServiceProbeSnapshot("svc-2", "healthy", start),
        ]
    result = await run_verification(
        VerificationRequest(
            services_to_watch=("svc-1", "svc-2"),
            window_seconds=300,
            probe_interval_seconds=30,
            degraded_threshold_seconds=120,
            degraded_services_threshold=2,
        ),
        probe_reader=reader, clock=clock, sleep=_no_sleep,
    )
    assert result.regression_detected is False


@pytest.mark.asyncio
async def test_two_long_degraded_triggers_regression() -> None:
    start = datetime(2026, 6, 12, 12, 0, tzinfo=UTC)
    clock = _Clock(start=start, step=30.0)
    def reader(_):
        return [
            ServiceProbeSnapshot("svc-1", "degraded", start),
            ServiceProbeSnapshot("svc-2", "down", start),
            ServiceProbeSnapshot("svc-3", "healthy", start),
        ]
    result = await run_verification(
        VerificationRequest(
            services_to_watch=("svc-1", "svc-2", "svc-3"),
            window_seconds=300,
            probe_interval_seconds=30,
            degraded_threshold_seconds=120,
            degraded_services_threshold=2,
        ),
        probe_reader=reader, clock=clock, sleep=_no_sleep,
    )
    assert result.regression_detected is True
    assert "≥120s" in (result.regression_reason or "")


@pytest.mark.asyncio
async def test_maintenance_verdict_does_not_count_as_degraded() -> None:
    """A service whose path is under active maintenance reports
    `verdict='maintenance'` — that's a pause, NOT a regression."""
    start = datetime(2026, 6, 12, 12, 0, tzinfo=UTC)
    clock = _Clock(start=start, step=30.0)
    def reader(_):
        return [
            ServiceProbeSnapshot("svc-1", "maintenance", start),
            ServiceProbeSnapshot("svc-2", "maintenance", start),
        ]
    result = await run_verification(
        VerificationRequest(
            services_to_watch=("svc-1", "svc-2"),
            window_seconds=300,
            probe_interval_seconds=30,
            degraded_threshold_seconds=120,
            degraded_services_threshold=2,
        ),
        probe_reader=reader, clock=clock, sleep=_no_sleep,
    )
    assert result.regression_detected is False
