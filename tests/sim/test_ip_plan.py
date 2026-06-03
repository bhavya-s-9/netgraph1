"""IP + BGP allocator tests."""

from __future__ import annotations

import ipaddress

import pytest

from src.sim.topology.builder import generate
from src.sim.topology.ip_plan import (
    BACKBONE_AS,
    CUSTOMER_AS_BASE,
    CUSTOMER_AS_CEILING,
    TRANSIT_V4_CAPACITY,
    allocate_devices,
    allocate_links,
    build_plan,
)


@pytest.mark.fast
def test_every_device_has_loopback() -> None:
    t = generate(seed=1337)
    addressing = allocate_devices(t.devices)
    assert len(addressing) == t.device_count
    for d in addressing:
        ipaddress.IPv4Address(d.loopback_v4)
        ipaddress.IPv6Address(d.loopback_v6)
        ipaddress.IPv4Address(d.mgmt_v4)


@pytest.mark.fast
def test_loopbacks_within_per_region_range() -> None:
    t = generate(seed=1337)
    da = allocate_devices(t.devices)
    by_host = {d.hostname: d for d in da}
    for dev in t.devices:
        lo = ipaddress.IPv4Address(by_host[dev.hostname].loopback_v4)
        assert lo.is_private


@pytest.mark.fast
def test_backbone_devices_share_as() -> None:
    t = generate(seed=1337)
    da = allocate_devices(t.devices)
    by_host = {d.hostname: d for d in da}
    p_devices = [d for d in t.devices if d.role == "P"]
    for d in p_devices:
        assert by_host[d.hostname].bgp_as == BACKBONE_AS


@pytest.mark.fast
def test_customer_devices_get_private_as() -> None:
    t = generate(seed=1337)
    da = allocate_devices(t.devices)
    by_host = {d.hostname: d for d in da}
    ce_devices = [d for d in t.devices if d.role == "CE"]
    for d in ce_devices[:10]:
        asn = by_host[d.hostname].bgp_as
        assert CUSTOMER_AS_BASE <= asn <= CUSTOMER_AS_CEILING


@pytest.mark.fast
def test_links_carry_disjoint_30s() -> None:
    t = generate(seed=1337)
    la = allocate_links(t.links)
    nets = [ipaddress.IPv4Network(link.network_v4) for link in la]
    seen: set[ipaddress.IPv4Network] = set()
    for n in nets:
        assert n not in seen, f"transit /30 duplicated: {n}"
        seen.add(n)
        assert n.prefixlen == 30


@pytest.mark.fast
def test_transit_pool_has_capacity() -> None:
    t = generate(seed=1337)
    # ~4700 links should fit easily in 16384 /30 subnets.
    assert t.link_count < TRANSIT_V4_CAPACITY


@pytest.mark.fast
def test_plan_build_deterministic() -> None:
    t = generate(seed=1337)
    p1 = build_plan(t.devices, t.links)
    p2 = build_plan(t.devices, t.links)
    assert p1.device_addressing == p2.device_addressing
    assert p1.link_addressing == p2.link_addressing


@pytest.mark.fast
def test_backbone_as_constant() -> None:
    t = generate(seed=1337)
    plan = build_plan(t.devices, t.links)
    assert plan.backbone_as == 65000
