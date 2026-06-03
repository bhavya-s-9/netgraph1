"""Telemetry emitter tests."""

from __future__ import annotations

import asyncio

import pytest

from src.sim.device_registry import DeviceRegistry, get_registry, reset_registry
from src.sim.telemetry.counters import bootstrap_all
from src.sim.telemetry.emitter import (
    CounterSample,
    TelemetryEmitter,
    collect_samples,
)
from src.sim.topology.builder import generate
from src.sim.topology.ip_plan import build_plan


@pytest.fixture
def populated_registry() -> DeviceRegistry:
    reset_registry()
    t = generate(seed=1337)
    plan = build_plan(t.devices, t.links)
    reg = get_registry()
    reg.bootstrap(t.devices, t.links, plan.device_addressing)
    bootstrap_all(reg.all())
    return reg


@pytest.mark.fast
def test_collect_samples_one_per_counter(populated_registry: DeviceRegistry) -> None:
    sample = populated_registry.all()[:5]
    samples = collect_samples(sample, now_s=1700000000.0)
    assert samples
    for s in samples:
        assert isinstance(s, CounterSample)
        assert s.device
        assert s.metric
        assert s.ts_iso.endswith("+00:00") or s.ts_iso.endswith("Z")


@pytest.mark.asyncio
async def test_emitter_invokes_sink(populated_registry: DeviceRegistry) -> None:
    received: list[list[CounterSample]] = []

    async def sink(batch: list[CounterSample]) -> None:
        received.append(batch)

    emitter = TelemetryEmitter(interval_sec=0.05, sink=sink)
    await emitter.start()
    await asyncio.sleep(0.18)
    await emitter.stop()
    assert emitter.stats.ticks >= 2
    assert emitter.stats.samples_total > 0
    assert received
