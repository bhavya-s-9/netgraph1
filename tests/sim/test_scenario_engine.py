"""Scenario engine + BFD timing tests."""

from __future__ import annotations

import pytest

from src.sim.device_registry import DeviceRegistry, get_registry, reset_registry
from src.sim.scenarios.engine import (
    FaultAlreadyActive,
    ScenarioEngine,
    TargetInterfaceMissing,
    UnknownDevice,
    reset_engine,
)
from src.sim.state import SimState, set_state
from src.sim.topology.builder import generate
from src.sim.topology.ip_plan import build_plan


@pytest.fixture
def populated() -> DeviceRegistry:
    reset_registry()
    reset_engine()
    t = generate(seed=1337)
    plan = build_plan(t.devices, t.links)
    reg = get_registry()
    reg.bootstrap(t.devices, t.links, plan.device_addressing)
    from src.sim.bss.generator import generate_bss

    bss = generate_bss(seed=1337, topology=t, plan=plan)
    set_state(SimState(topology=t, plan=plan, bss=bss, ready=True))
    return reg


@pytest.mark.asyncio
async def test_inject_unknown_device(populated: DeviceRegistry) -> None:
    eng = ScenarioEngine()
    with pytest.raises(UnknownDevice):
        await eng.inject(fault_id="fiber_cut", target_hostname="GHOST-X-99",
                         target_interface="Hu0/0/0/1")


@pytest.mark.asyncio
async def test_inject_missing_interface(populated: DeviceRegistry) -> None:
    eng = ScenarioEngine()
    p = populated.by_role("P")[0]
    with pytest.raises(TargetInterfaceMissing):
        await eng.inject(fault_id="fiber_cut", target_hostname=p.hostname,
                         target_interface="bogus0/0/99")


@pytest.mark.asyncio
async def test_inject_then_clear(populated: DeviceRegistry) -> None:
    eng = ScenarioEngine()
    p = populated.by_role("P")[0]
    iface = next(iter(p.interfaces))
    inj = await eng.inject(fault_id="fiber_cut",
                            target_hostname=p.hostname,
                            target_interface=iface)
    assert inj.fault_id == "fiber_cut"
    assert eng.active_fault_count == 1
    # The active fault should be set on the Device's private slot.
    assert p.is_faulty_internal
    cleared = await eng.clear(target_hostname=p.hostname)
    assert len(cleared) == 1
    assert cleared[0].cleared_by == "operator_clear"
    assert eng.active_fault_count == 0
    assert not p.is_faulty_internal


@pytest.mark.asyncio
async def test_multi_fault_allowed_on_same_device(populated: DeviceRegistry) -> None:
    """Iter 9 multi-fault: distinct fault_ids coexist on one device."""
    eng = ScenarioEngine()
    p = populated.by_role("P")[0]
    iface = next(iter(p.interfaces))
    await eng.inject(fault_id="fiber_cut", target_hostname=p.hostname,
                     target_interface=iface)
    # Second different fault on the same device — must succeed (was 409 pre-Iter-9).
    await eng.inject(fault_id="bgp_session_drop", target_hostname=p.hostname)
    assert eng.active_fault_count == 2
    assert {f.fault_id for f in eng.get_active_faults(p.hostname)} == {
        "fiber_cut", "bgp_session_drop",
    }
    # Clear all on device.
    cleared = await eng.clear(target_hostname=p.hostname)
    assert len(cleared) == 2


@pytest.mark.asyncio
async def test_same_fault_twice_still_rejected(populated: DeviceRegistry) -> None:
    """Iter 9 multi-fault: same (device, fault_id) re-inject still 409."""
    eng = ScenarioEngine()
    p = populated.by_role("P")[0]
    iface = next(iter(p.interfaces))
    await eng.inject(fault_id="fiber_cut", target_hostname=p.hostname,
                     target_interface=iface)
    with pytest.raises(FaultAlreadyActive):
        await eng.inject(fault_id="fiber_cut", target_hostname=p.hostname,
                         target_interface=iface)
    await eng.clear(target_hostname=p.hostname)


@pytest.mark.asyncio
async def test_clear_specific_fault_id(populated: DeviceRegistry) -> None:
    """Clear with fault_id leaves other faults on the device intact."""
    eng = ScenarioEngine()
    p = populated.by_role("P")[0]
    iface = next(iter(p.interfaces))
    await eng.inject(fault_id="fiber_cut", target_hostname=p.hostname,
                     target_interface=iface)
    await eng.inject(fault_id="bgp_session_drop", target_hostname=p.hostname)
    cleared = await eng.clear(target_hostname=p.hostname, fault_id="fiber_cut")
    assert len(cleared) == 1
    assert cleared[0].fault_id == "fiber_cut"
    assert {f.fault_id for f in eng.get_active_faults(p.hostname)} == {
        "bgp_session_drop",
    }
    await eng.clear(target_hostname=p.hostname)  # drain


@pytest.mark.asyncio
async def test_high_cpu_overrides_counter(populated: DeviceRegistry) -> None:
    from src.sim.telemetry.counters import bootstrap_all

    bootstrap_all(populated.all())
    eng = ScenarioEngine()
    p = populated.by_role("P")[0]
    await eng.inject(fault_id="high_cpu", target_hostname=p.hostname)
    assert p.counters["cpu_pct"] == 95.0
    await eng.clear(target_hostname=p.hostname)


@pytest.mark.asyncio
async def test_clear_unknown_returns_empty(populated: DeviceRegistry) -> None:
    """Iter 9 multi-fault: clear() returns the list of injections cleared;
    unknown device → empty list (was `None` pre-Iter-9)."""
    eng = ScenarioEngine()
    result = await eng.clear(target_hostname="GHOST-X-99")
    assert result == []


@pytest.mark.asyncio
async def test_emission_callback_invoked(populated: DeviceRegistry) -> None:
    eng = ScenarioEngine()
    captured: list[dict[str, object]] = []

    async def cb(**kwargs: object) -> None:
        captured.append(kwargs)

    eng.set_emission_callback(cb)
    p = populated.by_role("P")[0]
    iface = next(iter(p.interfaces))
    await eng.inject(fault_id="fiber_cut", target_hostname=p.hostname,
                     target_interface=iface)
    # Primary alarm fires immediately; cascade is asyncio.call_later (delays
    # don't pump in test runtime). Just check the primary fired.
    assert captured
    assert captured[0]["alarm_type"] == "interface_down"
    await eng.clear(target_hostname=p.hostname)


@pytest.mark.fast
def test_bfd_enabled_role_match() -> None:
    """P/RR/UPF default-on per `02-cascade_resolution.md`."""
    from src.sim.scenarios.engine import BFD_ENABLED_ROLES

    assert "P" in BFD_ENABLED_ROLES
    assert "RR" in BFD_ENABLED_ROLES
    assert "UPF" in BFD_ENABLED_ROLES
    assert "CE" not in BFD_ENABLED_ROLES
