"""Round-4 critique fixes — verify layering, port allocation, BRANCH_CE
distinct site, carrier diversity in fallback, terrestrial cable split,
overlay DSCP, Schrems II, VRF/RD, cross-site TWAMP."""

from __future__ import annotations

from src.sim.bss.branch_topology import integrate_branches_into_topology
from src.sim.bss.generator import generate as generate_bss
from src.sim.topology.builder import generate as generate_topology, reset_port_allocator
from src.sim.topology.sites import TIER1_SITES


def _world(seed: int = 42):
    reset_port_allocator()
    topology = generate_topology(seed=seed)
    customers, services = generate_bss(seed=seed)
    tier_lookup = {c.id: c.tier for c in customers}
    topology = integrate_branches_into_topology(topology, tier_lookup, seed=seed)
    return topology, customers, services


# ── #1 layering — topology builder no longer imports from BSS or twin.store ──

def test_topology_builder_no_upward_imports() -> None:
    src = open("src/sim/topology/builder.py", encoding="utf-8").read()
    assert "from src.sim.bss" not in src
    assert "from src.twin.store.local_incumbents" not in src


# ── #2 BRANCH_CE has synthetic site_id, not POP ──

def test_branch_ce_has_synthetic_site_id() -> None:
    topology, *_ = _world()
    branches = [d for d in topology.devices if d.role == "BRANCH_CE"]
    assert len(branches) > 0
    for b in branches[:5]:
        assert b.site_id.startswith("BRANCH-")
        assert b.branch_location_country is not None
        assert b.homes_to_pop is not None


def test_par_query_does_not_return_branch_ces() -> None:
    topology, *_ = _world()
    par_devs = [d for d in topology.devices if d.site_id == "PAR"]
    for d in par_devs:
        assert d.role != "BRANCH_CE", "PAR query leaked a BRANCH_CE"


# ── #3 per-device port allocator: no duplicate interface names per device ──

def test_no_duplicate_interface_names_per_device() -> None:
    topology, *_ = _world()
    # For each device, collect all interface names it exposes.
    iface_per_device: dict[str, list[str]] = {}
    for l in topology.links:
        iface_per_device.setdefault(l.a, []).append(l.a_interface)
        iface_per_device.setdefault(l.b, []).append(l.b_interface)
    # No device should have duplicate interface strings.
    for host, ifaces in iface_per_device.items():
        assert len(ifaces) == len(set(ifaces)), (
            f"duplicate interface on {host}: {[i for i in ifaces if ifaces.count(i) > 1][:3]}"
        )


# ── #4 maintenance YAML references real device IDs ──

def test_maintenance_devices_exist_in_topology() -> None:
    from src.twin.store.maintenance import all_windows
    topology, *_ = _world()
    hosts = {d.hostname for d in topology.devices}
    miss = []
    for w in all_windows():
        for dev in w.affected_devices:
            if dev not in hosts:
                miss.append((w.id, dev))
    # All maintenance device refs should resolve.
    assert miss == [], f"unresolved maintenance device refs: {miss[:5]}"


# ── #5 Schrems II actually invoked ──

def test_schrems_ii_affects_eu_customers() -> None:
    _, customers, services = _world()
    # Auralis Bank — French — should not land services in US POPs.
    auralis_services = [s for s in services if s.customer_id == "cust-001"]
    if auralis_services:
        for s in auralis_services:
            assert s.endpoint_b_pop not in {"NYC", "SFO", "LAX", "CHI", "MIA", "ATL"}, (
                f"Auralis service {s.id} landed in US POP {s.endpoint_b_pop} despite Schrems II"
            )


# ── #6 terrestrial_eu_core split + sensible adjacency ──

def test_terrestrial_eu_core_split_into_north_south() -> None:
    from src.twin.store.cable_systems import all_cables
    ids = {c.id for c in all_cables()}
    assert "terrestrial_eu_core_north" in ids
    assert "terrestrial_eu_core_south" in ids
    assert "terrestrial_eu_core" not in ids


# ── #7 overlay DSCP stamped ──

def test_overlay_dscp_stamped_on_business_talk() -> None:
    _, _, services = _world()
    bt = [s for s in services if s.overlay_class == "business_talk_voice"]
    if bt:
        assert bt[0].overlay_dscp_mark == "EF"
        assert bt[0].overlay_dscp_value == 46


# ── #8 carrier diversity in fallback edges ──

def test_tier1_has_carrier_diversity_when_possible() -> None:
    topology, *_ = _world()
    devices_by_host = {d.hostname: d for d in topology.devices}
    tier1_ids = {s.id for s in TIER1_SITES}
    carriers_per_site: dict[str, set[str]] = {sid: set() for sid in tier1_ids}
    for l in topology.links:
        if l.link_type != "backbone" or l.carrier_id is None:
            continue
        da = devices_by_host.get(l.a)
        db = devices_by_host.get(l.b)
        if da and da.site_id in tier1_ids:
            carriers_per_site[da.site_id].add(l.carrier_id)
        if db and db.site_id in tier1_ids:
            carriers_per_site[db.site_id].add(l.carrier_id)
    # Most Tier-1 sites should have multi-carrier backbone presence.
    multi_carrier_count = sum(1 for s in carriers_per_site.values() if len(s) >= 2)
    assert multi_carrier_count >= len(tier1_ids) * 0.6, (
        f"only {multi_carrier_count}/{len(tier1_ids)} Tier-1 sites have ≥2 carriers"
    )


# ── #9 VRF/RD synthesised on L3VPN services ──

def test_vrf_rd_set_on_l3vpn_services() -> None:
    _, _, services = _world()
    vpn_services = [s for s in services if s.product_id == "business_vpn"]
    if vpn_services:
        s = vpn_services[0]
        assert s.vrf_id != ""
        assert s.route_distinguisher.startswith("5511:")


# ── #10 TWAMP probes do cross-site measurement ──

def test_twamp_probes_have_cross_site_targets() -> None:
    topology, *_ = _world()
    devices_by_host = {d.hostname: d for d in topology.devices}
    probes = {d.hostname for d in topology.devices if d.role == "TWAMP_PROBE"}
    cross_site_probe_edges = 0
    for l in topology.links:
        if l.link_type != "twamp_probe":
            continue
        if l.a in probes:
            other_dev = devices_by_host.get(l.b)
            probe_dev = devices_by_host.get(l.a)
            if other_dev and probe_dev and other_dev.site_id != probe_dev.site_id:
                cross_site_probe_edges += 1
        elif l.b in probes:
            other_dev = devices_by_host.get(l.a)
            probe_dev = devices_by_host.get(l.b)
            if other_dev and probe_dev and other_dev.site_id != probe_dev.site_id:
                cross_site_probe_edges += 1
    assert cross_site_probe_edges > 0


# ── minor: BRANCH_CE vendor mix expanded ──

def test_branch_ce_vendor_mix_includes_meraki_and_cedge() -> None:
    topology, *_ = _world()
    branches = [d for d in topology.devices if d.role == "BRANCH_CE"]
    vendors = {b.vendor for b in branches}
    assert "cisco_meraki" in vendors
    assert "cisco_cedge" in vendors


# ── minor: BRANCH_CE mgmt_ip distinct from loopback_ip ──

def test_branch_ce_mgmt_ip_distinct_from_loopback() -> None:
    topology, *_ = _world()
    branches = [d for d in topology.devices if d.role == "BRANCH_CE"]
    if branches:
        for b in branches[:10]:
            assert b.mgmt_ip != b.loopback_ip
