"""Device registry tests."""

from __future__ import annotations

import pytest

from src.sim.device_registry import DeviceRegistry, get_registry, reset_registry
from src.sim.topology.builder import generate
from src.sim.topology.ip_plan import build_plan


@pytest.fixture
def populated_registry() -> DeviceRegistry:
    reset_registry()
    t = generate(seed=1337)
    plan = build_plan(t.devices, t.links)
    reg = get_registry()
    reg.bootstrap(t.devices, t.links, plan.device_addressing)
    return reg


@pytest.mark.fast
def test_registry_populates_every_device(populated_registry: DeviceRegistry) -> None:
    assert populated_registry.bootstrapped
    assert len(populated_registry) > 2000


@pytest.mark.fast
def test_registry_lookup(populated_registry: DeviceRegistry) -> None:
    sample = populated_registry.all()[0]
    fetched = populated_registry.require(sample.hostname)
    assert fetched is sample


@pytest.mark.fast
def test_registry_unknown_raises(populated_registry: DeviceRegistry) -> None:
    with pytest.raises(KeyError):
        populated_registry.require("NOPE-X-99")


@pytest.mark.fast
def test_interfaces_wired_for_link(populated_registry: DeviceRegistry) -> None:
    """Every device on a link gets both endpoints as interfaces."""
    t = generate(seed=1337)
    link = t.links[0]
    a = populated_registry.require(link.device_a)
    b = populated_registry.require(link.device_b)
    assert link.local_interface_a in a.interfaces
    assert link.local_interface_b in b.interfaces
    assert a.interfaces[link.local_interface_a].peer_device == b.hostname
    assert b.interfaces[link.local_interface_b].peer_device == a.hostname


@pytest.mark.fast
def test_public_view_omits_fault(populated_registry: DeviceRegistry) -> None:
    """Northbound view must never include fault state. ZERO-CHEAT."""
    sample = populated_registry.all()[0]
    public = sample.public_view()
    blob = repr(public).lower()
    for kw in ("fault_id", "is_faulty", "active_fault", "fault_label"):
        assert kw not in blob, f"public_view leaked {kw!r}"


@pytest.mark.fast
def test_by_role_filter(populated_registry: DeviceRegistry) -> None:
    p_routers = populated_registry.by_role("P")
    assert p_routers
    for d in p_routers:
        assert d.role == "P"


@pytest.mark.fast
def test_by_site_filter(populated_registry: DeviceRegistry) -> None:
    par = populated_registry.by_site("PAR")
    assert par
    for d in par:
        assert d.site_id == "PAR"


@pytest.mark.fast
def test_addressing_loaded(populated_registry: DeviceRegistry) -> None:
    sample = populated_registry.all()[0]
    assert sample.loopback_v4
    assert sample.loopback_v6.startswith("2001:db8:")
    assert sample.mgmt_v4.startswith("172.16.")
    assert sample.bgp_as in range(65000, 65536)
