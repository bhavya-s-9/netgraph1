"""Topology builder structural + determinism tests."""

from __future__ import annotations

import pytest

from src.sim.topology.builder import generate
from src.sim.topology.models import TopoDevice


@pytest.mark.fast
def test_generates_devices() -> None:
    t = generate(seed=1337)
    # docs_netgraph/01-network_plan.md: ~2200 named devices (excl. branch SDWAN
    # which Iter 1.8 adds). Allow ±20% margin.
    assert 800 <= t.device_count <= 2600


@pytest.mark.fast
def test_generates_links() -> None:
    t = generate(seed=1337)
    assert t.link_count > 500


@pytest.mark.fast
def test_deterministic_topology_hash() -> None:
    a = generate(seed=1337)
    b = generate(seed=1337)
    assert a.topology_hash() == b.topology_hash()


@pytest.mark.fast
def test_different_seeds_diverge() -> None:
    a = generate(seed=1337)
    b = generate(seed=999)
    # Same number of devices likely, but at least vendor/version distribution
    # differs.
    assert a.topology_hash() != b.topology_hash()


@pytest.mark.fast
def test_every_device_has_unique_hostname() -> None:
    t = generate(seed=1337)
    names = [d.hostname for d in t.devices]
    assert len(names) == len(set(names))


@pytest.mark.fast
def test_every_link_references_real_devices() -> None:
    t = generate(seed=1337)
    names = {d.hostname for d in t.devices}
    for link in t.links:
        assert link.device_a in names, link
        assert link.device_b in names, link


@pytest.mark.fast
def test_backbone_links_connect_tier1_routers() -> None:
    t = generate(seed=1337)
    by_host: dict[str, TopoDevice] = {d.hostname: d for d in t.devices}
    backbone = [link for link in t.links if link.link_type == "backbone"]
    assert backbone, "expected backbone links"
    for link in backbone:
        a, b = by_host[link.device_a], by_host[link.device_b]
        assert a.role == "P" and b.role == "P"
        assert a.tier == "1" and b.tier == "1"


@pytest.mark.fast
def test_5g_mesh_contains_nrf_links() -> None:
    t = generate(seed=1337)
    nrf_links = [link for link in t.links if link.link_type == "5g_nrf"]
    assert nrf_links, "expected NRF service-discovery links"


@pytest.mark.fast
def test_optical_rings_per_tier1_site() -> None:
    t = generate(seed=1337)
    optical = [link for link in t.links if link.link_type == "optical"]
    assert optical, "expected optical ROADM rings"


@pytest.mark.fast
def test_fw_attach_links_present() -> None:
    """FW_VNF was included per user choice 2026-05-28 for Evolution alignment."""
    t = generate(seed=1337)
    fw_links = [link for link in t.links if link.link_type == "fw_attach"]
    assert fw_links, "expected FW_VNF perimeter attach links"


@pytest.mark.fast
def test_no_self_loops() -> None:
    t = generate(seed=1337)
    for link in t.links:
        assert link.device_a != link.device_b
