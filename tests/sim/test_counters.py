"""Counter + drift tests."""

from __future__ import annotations

import math

import pytest

from src.sim.device_registry import DeviceRegistry, get_registry, reset_registry
from src.sim.telemetry.counters import (
    UNIVERSAL_COUNTERS,
    bootstrap_all,
    initial_counters_for,
    step,
    step_all,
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
def test_initial_counters_have_universals(populated_registry: DeviceRegistry) -> None:
    sample = populated_registry.all()[0]
    counters = initial_counters_for(sample)
    for spec in UNIVERSAL_COUNTERS:
        assert spec.name in counters


@pytest.mark.fast
def test_counters_stay_in_bounds(populated_registry: DeviceRegistry) -> None:
    sample = populated_registry.all()[0]
    for _ in range(50):
        step(sample, now_s=1700000000.0)
    for spec in UNIVERSAL_COUNTERS:
        v = sample.counters[spec.name]
        assert spec.min_val <= v <= spec.max_val


@pytest.mark.fast
def test_step_all_runs_without_error(populated_registry: DeviceRegistry) -> None:
    step_all(populated_registry.all(), now_s=1700000000.0)


@pytest.mark.fast
def test_role_specific_counters_present(populated_registry: DeviceRegistry) -> None:
    """P routers should carry BGP/ISIS counter."""
    p_devices = populated_registry.by_role("P")
    if not p_devices:
        pytest.skip("no P routers in topology")
    d = p_devices[0]
    counters = initial_counters_for(d)
    assert "bgp_peer_count" in counters
    assert "isis_adj_count" in counters


@pytest.mark.fast
def test_seasonal_is_finite() -> None:
    # Sanity that the math doesn't blow up at extreme times.
    val = math.sin(2 * math.pi * 1700000000.0 / 86400.0)
    assert -1.0 <= val <= 1.0
