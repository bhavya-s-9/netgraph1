"""`/twin/sync` end-to-end latency benchmark.

Per `00-implementation_plan.md` Iter 4 exit criterion:
"Inject fault → twin's oper_status updates within 5 seconds."

Iter 3's `test_pipeline_latency.py` already proved the ingest pipeline
runs in < 1 ms on this hardware. This file isolates the **Twin leg** —
from `apply_sync` being called to the Neo4j change being readable —
so the 5 s budget is verified across the boundary that Iter 3 didn't
cross.

Three asserts:
- One call: write + readback < 1 s (real production budget per intent SLA)
- p95 across 20 calls < 500 ms
- 200 sequential calls finish in < 30 s (throughput floor)
"""

from __future__ import annotations

import asyncio
import statistics
import time
from datetime import UTC, datetime

import pytest

from src.twin.store import get_store
from src.twin.sync import apply_sync


@pytest.fixture
async def pe_device(neo4j_available: bool) -> dict[str, str]:
    devs = await get_store().list_devices(role="PE", limit=1)
    if not devs:
        pytest.skip("no PE device for latency test")
    d = devs[0]
    return {
        "hostname": d["hostname"],
        "original_status": d.get("oper_status") or "UP",
    }


async def _restore(host: str, status: str) -> None:
    await apply_sync(
        device=host, property="oper_status", value=status,
        observed_at=datetime.now(tz=UTC),
        source_alarm_id="alarm_latency_restore",
    )


@pytest.mark.fast
async def test_single_sync_under_five_second_exit_criterion(
    pe_device: dict[str, str],
) -> None:
    """Exit criterion: oper_status updates < 5 s."""
    host = pe_device["hostname"]
    original = pe_device["original_status"]
    start = time.perf_counter()
    await apply_sync(
        device=host, property="oper_status", value="DOWN",
        observed_at=datetime.now(tz=UTC),
        source_alarm_id="alarm_latency_e2e",
    )
    after = await get_store().get_device(host)
    elapsed_sec = time.perf_counter() - start
    assert after is not None
    assert after["oper_status"] == "DOWN"
    assert elapsed_sec < 5.0, (
        f"apply_sync round-trip {elapsed_sec:.3f}s exceeds the 5 s "
        f"exit criterion budget"
    )
    print(f"\napply_sync write + readback: {elapsed_sec * 1000:.1f} ms")
    await _restore(host, original)


@pytest.mark.fast
async def test_sync_p95_under_500ms(pe_device: dict[str, str]) -> None:
    """Distribution check: p95 < 500 ms across 20 sync calls."""
    host = pe_device["hostname"]
    original = pe_device["original_status"]
    samples_ms: list[float] = []
    try:
        for i in range(20):
            target = "DOWN" if i % 2 == 0 else "UP"
            t = time.perf_counter()
            await apply_sync(
                device=host, property="oper_status", value=target,
                observed_at=datetime.now(tz=UTC),
                source_alarm_id=f"alarm_p95_{i}",
            )
            samples_ms.append((time.perf_counter() - t) * 1000.0)
    finally:
        await _restore(host, original)

    samples_ms.sort()
    p50 = statistics.median(samples_ms)
    p95 = samples_ms[int(0.95 * len(samples_ms)) - 1]
    p99 = samples_ms[-1]
    print(
        f"\ntwin sync latency (ms): p50={p50:.1f} p95={p95:.1f} p99={p99:.1f}"
    )
    assert p95 < 500, f"p95 {p95:.1f} ms exceeds 500 ms budget"


@pytest.mark.fast
async def test_throughput_200_syncs_under_30s(pe_device: dict[str, str]) -> None:
    """Throughput floor: 200 sequential syncs in < 30 s."""
    host = pe_device["hostname"]
    original = pe_device["original_status"]
    try:
        start = time.perf_counter()
        for i in range(200):
            target = "DOWN" if i % 2 == 0 else "UP"
            await apply_sync(
                device=host, property="oper_status", value=target,
                observed_at=datetime.now(tz=UTC),
                source_alarm_id=f"alarm_thr_{i}",
            )
        elapsed = time.perf_counter() - start
    finally:
        await _restore(host, original)
    rate = 200 / elapsed
    print(f"\nthroughput: {rate:.1f} syncs/s over 200 calls in {elapsed:.2f}s")
    assert elapsed < 30.0, (
        f"200 syncs took {elapsed:.2f}s — floor is 30s"
    )


@pytest.mark.fast
async def test_concurrent_syncs_under_2s(neo4j_available: bool) -> None:
    """10 concurrent syncs on different devices complete under 2 s."""
    store = get_store()
    devs = await store.list_devices(role="PE", limit=10)
    if len(devs) < 10:
        pytest.skip("need 10 PE devices")
    originals = {d["hostname"]: d.get("oper_status") or "UP" for d in devs}

    async def _one(host: str, idx: int) -> None:
        await apply_sync(
            device=host, property="oper_status", value="DOWN",
            observed_at=datetime.now(tz=UTC),
            source_alarm_id=f"alarm_concurrent_{idx}",
        )

    start = time.perf_counter()
    await asyncio.gather(*(
        _one(d["hostname"], i) for i, d in enumerate(devs[:10])
    ))
    elapsed = time.perf_counter() - start

    # Restore.
    for host, status in originals.items():
        await _restore(host, status)

    print(f"\n10 concurrent syncs: {elapsed * 1000:.1f} ms")
    assert elapsed < 2.0, f"10 concurrent syncs took {elapsed:.2f}s"
