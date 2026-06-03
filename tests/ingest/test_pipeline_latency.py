"""Pipeline latency benchmark.

Per `docs_netgraph/00-implementation_plan.md` Iter 3 exit criterion 3:
"100% of injected faults produce a Situation within 10 seconds".

`tests/ingest/test_pipeline_e2e.py` confirms semantics (the Situation
emerges); this file enforces the **timing budget**:

- Per-alarm pipeline latency (normalize -> dedup -> correlate -> state
  machine -> publish): median < 50 ms, p95 < 200 ms, p99 < 1 s.
- End-to-end fiber-cut -> `PROMOTED` Situation: wall-clock < 10 s.

Twin sync runs in the same task and would normally make an outbound
HTTP request; tests patch the sync to a no-op to keep the benchmark
hermetic. The producer's retry + breaker behaviour is covered separately
by unit tests under `tests/ingest/test_*.py`.
"""

from __future__ import annotations

import statistics
import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime

import pytest

from src.ingest.correlator import reset_correlator
from src.ingest.dedup import reset_dedup
from src.ingest.flap import reset_flap_detector
from src.ingest.pipeline import ingest_syslog_line
from src.ingest.state_machine import reset_state_machine
from src.ingest.store import get_store, reset_store
from src.ingest.topology_view import (
    reset_topology_view,
    set_topology_view_loader,
)
from src.ingest.twin_sync import reset_twin_sync


@pytest.fixture(autouse=True)
async def _reset() -> AsyncIterator[None]:
    reset_store()
    reset_dedup()
    reset_correlator()
    reset_state_machine()
    reset_flap_detector()
    await reset_twin_sync()
    reset_topology_view()
    set_topology_view_loader(lambda: [])
    yield


def _fiber_cut_line(idx: int) -> str:
    # Distinct interface per iteration so dedup doesn't suppress.
    return (
        f"<187>Mar  5 14:32:11 FRA-P-01 : %LINK-3-UPDOWN: "
        f"Interface HundredGigE 1/1/c{idx}, changed state to down"
    )


@pytest.mark.fast
async def test_per_alarm_pipeline_latency(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each alarm should complete the in-process pipeline in well under 1 s.

    Twin sync is patched to a no-op so the measurement reflects normalize
    + dedup + correlate + state machine + WS publish only.
    """
    async def _noop(*_args: object, **_kwargs: object) -> bool:
        return True

    monkeypatch.setattr(
        "src.ingest.pipeline._push_twin_sync",
        _noop,
    )

    samples_ms: list[float] = []
    n = 50
    for i in range(n):
        start = time.perf_counter()
        alarm = await ingest_syslog_line(_fiber_cut_line(i))
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        assert alarm is not None
        samples_ms.append(elapsed_ms)

    samples_ms.sort()
    median = statistics.median(samples_ms)
    p95 = samples_ms[int(0.95 * n) - 1]
    p99 = samples_ms[-1]
    print(
        f"\nper-alarm latency (ms): median={median:.2f} "
        f"p95={p95:.2f} p99={p99:.2f}"
    )
    # Generous CI headroom: median < 50 ms, p95 < 200 ms, p99 < 1 000 ms.
    assert median < 50, f"median {median:.2f} ms exceeds 50 ms budget"
    assert p95 < 200, f"p95 {p95:.2f} ms exceeds 200 ms budget"
    assert p99 < 1000, f"p99 {p99:.2f} ms exceeds 1 000 ms budget"


@pytest.mark.fast
async def test_fiber_cut_to_promoted_under_10s(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """End-to-end: raw syslog line -> PROMOTED Situation within 10 s.

    Per Iter 3 exit criterion 3. Wall-clock is measured from the
    `received_at` timestamp on the inbound line to the moment the
    Situation transitions to PROMOTED.
    """
    async def _noop(*_args: object, **_kwargs: object) -> bool:
        return True

    monkeypatch.setattr(
        "src.ingest.pipeline._push_twin_sync",
        _noop,
    )

    received_at = datetime.now(tz=UTC)
    wall_start = time.perf_counter()
    alarm = await ingest_syslog_line(
        _fiber_cut_line(0), received_at=received_at,
    )
    elapsed_sec = time.perf_counter() - wall_start
    assert alarm is not None

    sits = get_store().active_situations()
    assert len(sits) == 1
    sit = sits[0]
    assert sit.status == "PROMOTED"
    assert sit.promoted_at is not None

    # Promotion timestamp - inbound `received_at` is the contract budget.
    budget_sec = (sit.promoted_at - received_at).total_seconds()
    print(
        f"\nfiber-cut -> PROMOTED: wall {elapsed_sec * 1000:.1f} ms; "
        f"received_at->promoted_at {budget_sec:.3f} s"
    )
    assert elapsed_sec < 10.0, (
        f"wall-clock {elapsed_sec:.2f} s exceeds 10 s exit criterion"
    )
    assert budget_sec < 10.0, (
        f"received->promoted {budget_sec:.2f} s exceeds 10 s exit criterion"
    )


@pytest.mark.fast
async def test_throughput_floor(monkeypatch: pytest.MonkeyPatch) -> None:
    """Sustained alarms per second floor — 200 alarms must finish in < 2 s."""
    async def _noop(*_args: object, **_kwargs: object) -> bool:
        return True

    monkeypatch.setattr(
        "src.ingest.pipeline._push_twin_sync",
        _noop,
    )

    n = 200
    start = time.perf_counter()
    for i in range(n):
        await ingest_syslog_line(_fiber_cut_line(i))
    elapsed = time.perf_counter() - start
    rate = n / elapsed
    print(f"\nthroughput: {rate:.1f} alarms/s over {n} alarms in {elapsed:.2f} s")
    assert elapsed < 2.0, (
        f"{n} alarms took {elapsed:.2f} s — floor is 2 s "
        f"(rate {rate:.1f}/s, need ≥ {n / 2.0:.0f}/s)"
    )
