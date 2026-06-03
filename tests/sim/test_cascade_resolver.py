"""Cascade resolver tests."""

from __future__ import annotations

import pytest

from src.sim.device_registry import DeviceRegistry, get_registry, reset_registry
from src.sim.scenarios.cascade_resolver import (
    MAX_TARGETS_PER_STEP,
    TargetEndpoint,
    resolve,
)
from src.sim.state import SimState, set_state
from src.sim.topology.builder import generate
from src.sim.topology.ip_plan import build_plan


@pytest.fixture
def populated() -> DeviceRegistry:
    reset_registry()
    t = generate(seed=1337)
    plan = build_plan(t.devices, t.links)
    reg = get_registry()
    reg.bootstrap(t.devices, t.links, plan.device_addressing)
    # Populate sim state so resolvers needing topology graph can find it.
    from src.sim.bss.generator import generate_bss

    bss = generate_bss(seed=1337, topology=t, plan=plan)
    set_state(SimState(topology=t, plan=plan, bss=bss, ready=True))
    return reg


@pytest.mark.fast
def test_primary_selector(populated: DeviceRegistry) -> None:
    sample = populated.by_role("P")[0]
    result = resolve("primary", primary_device=sample.hostname,
                     primary_interface="Hu0/0/0/1", registry=populated)
    assert result == [TargetEndpoint(sample.hostname, "Hu0/0/0/1")]


@pytest.mark.fast
def test_same_site_excludes_primary(populated: DeviceRegistry) -> None:
    sample = populated.by_role("P")[0]
    result = resolve("same_site", primary_device=sample.hostname,
                     primary_interface=None, registry=populated)
    assert all(t.device != sample.hostname for t in result)
    # Same site means same PAR/LON/etc.; should include neighbour P routers.
    assert result


@pytest.mark.fast
def test_all_interfaces(populated: DeviceRegistry) -> None:
    sample = populated.by_role("P")[0]
    result = resolve("all_interfaces", primary_device=sample.hostname,
                     primary_interface=None, registry=populated)
    assert all(t.device == sample.hostname for t in result)
    assert all(t.interface is not None for t in result)


@pytest.mark.fast
def test_triggered_interface(populated: DeviceRegistry) -> None:
    result = resolve("triggered_interface", primary_device="PAR-P-01",
                     primary_interface="Hu0/0/0/1", registry=populated)
    assert result == [TargetEndpoint("PAR-P-01", "Hu0/0/0/1")]


@pytest.mark.fast
def test_connected_depth(populated: DeviceRegistry) -> None:
    sample = populated.by_role("P")[0]
    near = resolve("connected[1]", primary_device=sample.hostname,
                   primary_interface=None, registry=populated)
    if not near:
        pytest.skip("P router has no graph neighbours in this seed")
    assert all(t.device != sample.hostname for t in near)


@pytest.mark.fast
def test_deferred_selectors_return_empty(populated: DeviceRegistry) -> None:
    """Selectors needing MPLS/LSP/service tables return [] until Iter 3."""
    for sel in ("lsp_head_ends", "services_traversing", "slice_members",
                "chassis_linecards"):
        result = resolve(sel, primary_device="PAR-P-01",
                         primary_interface=None, registry=populated)
        assert result == []


@pytest.mark.fast
def test_unknown_selector_raises(populated: DeviceRegistry) -> None:
    from src.common.errors import UnknownSelectorError

    with pytest.raises(UnknownSelectorError):
        resolve("not_a_real_selector", primary_device="PAR-P-01",
                primary_interface=None, registry=populated)


@pytest.mark.fast
def test_cap_kicks_in_on_large_result(populated: DeviceRegistry) -> None:
    """connected[3] across a 2000-device fleet hits the cap."""
    sample = populated.by_role("P")[0]
    deep = resolve("connected[3]", primary_device=sample.hostname,
                   primary_interface=None, registry=populated)
    assert len(deep) <= MAX_TARGETS_PER_STEP
