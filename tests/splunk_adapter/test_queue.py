"""Bounded async queue — back-pressure + worker drain."""

from __future__ import annotations

import asyncio

import pytest

from src.splunk_adapter.queue import BoundedEventQueue


@pytest.mark.asyncio
async def test_queue_processes_events() -> None:
    seen: list[dict] = []

    async def proc(payload: dict) -> None:
        seen.append(payload)

    q = BoundedEventQueue(capacity=8)
    await q.start(proc)
    for i in range(5):
        assert q.submit({"i": i}) is True
    await q.drain(timeout=1.0)
    await q.stop()

    assert q.stats.enqueued == 5
    assert q.stats.processed == 5
    assert q.stats.overflow == 0
    assert len(seen) == 5


@pytest.mark.asyncio
async def test_queue_overflows_when_full() -> None:
    block_event = asyncio.Event()

    async def proc(payload: dict) -> None:
        await block_event.wait()

    q = BoundedEventQueue(capacity=4)
    await q.start(proc)
    # Worker drains the first immediately and then blocks. Queue fills
    # at 4 items. Items 6+ should hit overflow.
    accepted = 0
    rejected = 0
    for i in range(20):
        if q.submit({"i": i}):
            accepted += 1
        else:
            rejected += 1
    # Worker has one in flight + 4 buffered = 5 total accepted upper bound.
    assert accepted <= 5
    assert rejected >= 15
    assert q.stats.overflow == rejected
    block_event.set()
    await q.drain(timeout=1.0)
    await q.stop()


@pytest.mark.asyncio
async def test_queue_high_watermark_tracked() -> None:
    gate = asyncio.Event()

    async def proc(payload: dict) -> None:
        await gate.wait()

    q = BoundedEventQueue(capacity=100)
    await q.start(proc)
    for i in range(50):
        q.submit({"i": i})
    assert q.stats.high_watermark >= 49  # one may be in flight
    gate.set()
    await q.drain(timeout=1.0)
    await q.stop()


@pytest.mark.asyncio
async def test_processor_exception_does_not_kill_worker() -> None:
    """Audit gap #7: failures retry with backoff, then mark `failed` once
    `max_retries` is exhausted. The worker must survive the retries."""
    calls = {"ok": 0, "err": 0}

    async def proc(payload: dict) -> None:
        if payload.get("bad"):
            calls["err"] += 1
            raise RuntimeError("simulated downstream failure")
        calls["ok"] += 1

    # Use small backoff so retries finish quickly.
    q = BoundedEventQueue(capacity=16, max_retries=2, retry_base_seconds=0.001)
    await q.start(proc)
    q.submit({"bad": True})
    q.submit({"bad": False})
    q.submit({"bad": True})
    q.submit({"bad": False})
    await q.drain(timeout=2.0)
    await q.stop()
    assert calls["ok"] == 2
    assert q.stats.processed == 2
    assert q.stats.failed == 2
    # Each bad event got max_retries+1 attempts = 3, so 2 retries each = 4 total.
    assert q.stats.retries == 4


@pytest.mark.asyncio
async def test_worker_pool_drains_concurrently() -> None:
    """Audit gap #5: configurable worker pool — multiple workers drain in
    parallel so a slow processor doesn't head-of-line block."""
    import asyncio

    in_flight = {"max": 0, "now": 0}
    gate = asyncio.Event()

    async def proc(payload: dict) -> None:
        in_flight["now"] += 1
        in_flight["max"] = max(in_flight["max"], in_flight["now"])
        await gate.wait()
        in_flight["now"] -= 1

    q = BoundedEventQueue(capacity=32, worker_count=4)
    await q.start(proc)
    for i in range(8):
        q.submit({"i": i})
    # Let the workers pick up; the first 4 should be in-flight together.
    await asyncio.sleep(0.05)
    assert in_flight["max"] == 4
    gate.set()
    await q.drain(timeout=2.0)
    await q.stop()
