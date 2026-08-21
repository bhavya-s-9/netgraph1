"""Round-2 critique tests — second-tier realism fixes."""

from __future__ import annotations

from src.sim.bss.generator import generate as generate_bss
from src.sim.topology.builder import LINK_ROLE_BY_TYPE, generate
from src.sim.topology.sites import TIER1_SITES


def test_link_role_classification_data_plane() -> None:
    """backbone/metro/aggregation/optical/dcfabric/sdwan_overlay = data_plane."""
    expected = {
        "backbone": "data_plane",
        "metro": "data_plane",
        "aggregation": "data_plane",
        "optical": "data_plane",
        "dcfabric": "data_plane",
        "sdwan_overlay": "data_plane",
        "local_loop": "data_plane",
        "carrier_ethernet": "data_plane",
    }
    for kind, role in expected.items():
        assert LINK_ROLE_BY_TYPE[kind] == role


def test_link_role_classification_control_and_measurement() -> None:
    """iBGP/ASBR/DDoS are control_plane; TWAMP is measurement; FW is service_injection."""
    assert LINK_ROLE_BY_TYPE["ibgp_rr"] == "control_plane"
    assert LINK_ROLE_BY_TYPE["asbr_peering"] == "control_plane"
    assert LINK_ROLE_BY_TYPE["ddos_scrub_attach"] == "control_plane"
    assert LINK_ROLE_BY_TYPE["fw_attach"] == "service_injection"
    assert LINK_ROLE_BY_TYPE["twamp_probe"] == "measurement"


def test_non_data_plane_links_have_zero_isis_metric() -> None:
    """Solver should exclude control_plane/service_injection/measurement from ISIS."""
    topology = generate(seed=42)
    for l in topology.links:
        if l.link_role != "data_plane":
            assert l.isis_metric == 0


def test_leaf_spine_wired() -> None:
    """DC fabric LEAF↔SPINE must exist — was floating before."""
    topology = generate(seed=42)
    devices_by_host = {d.hostname: d for d in topology.devices}
    leaf_spine_pairs = 0
    for l in topology.links:
        if l.link_type != "dcfabric":
            continue
        da, db = devices_by_host[l.a], devices_by_host[l.b]
        roles = {da.role, db.role}
        if roles == {"LEAF", "SPINE"}:
            leaf_spine_pairs += 1
    assert leaf_spine_pairs > 0


def test_leaf_uplink_to_pe_vpn() -> None:
    """LEAFs should have uplinks toward PE_VPN (aggregation)."""
    topology = generate(seed=42)
    devices_by_host = {d.hostname: d for d in topology.devices}
    leaves = {d.hostname for d in topology.devices if d.role == "LEAF"}
    leaf_to_pe = 0
    for l in topology.links:
        if l.link_type != "aggregation":
            continue
        for endpoint in (l.a, l.b):
            other = l.b if endpoint == l.a else l.a
            if endpoint in leaves and devices_by_host[other].role == "PE_VPN":
                leaf_to_pe += 1
    assert leaf_to_pe > 0


def test_metro_links_are_terrestrial_not_subsea() -> None:
    """Critique fix — metro uplinks must NOT carry subsea cable IDs."""
    topology = generate(seed=42)
    metro = [l for l in topology.links if l.link_type == "metro"]
    for l in metro:
        # Either no cable attribution at all, or a terrestrial cable.
        if l.cable_system_id is not None:
            assert "terrestrial" in l.cable_system_id


def test_deterministic_iru_per_cable_link() -> None:
    """Same seed + same cable + same endpoint pair → same carrier each run."""
    a = generate(seed=42)
    b = generate(seed=42)
    a_bb = sorted(
        [(l.a, l.b, l.cable_system_id, l.carrier_id)
         for l in a.links if l.link_type == "backbone"]
    )
    b_bb = sorted(
        [(l.a, l.b, l.cable_system_id, l.carrier_id)
         for l in b.links if l.link_type == "backbone"]
    )
    assert a_bb == b_bb


def test_every_tier1_has_two_backbone_neighbours() -> None:
    """Critique fix — Tier-1 coverage check + fallback edges."""
    topology = generate(seed=42)
    devices_by_host = {d.hostname: d for d in topology.devices}
    tier1_ids = {s.id for s in TIER1_SITES}
    neighbours: dict[str, set[str]] = {sid: set() for sid in tier1_ids}
    for l in topology.links:
        if l.link_type != "backbone":
            continue
        da, db = devices_by_host[l.a], devices_by_host[l.b]
        if da.site_id in tier1_ids and db.site_id in tier1_ids:
            neighbours[da.site_id].add(db.site_id)
            neighbours[db.site_id].add(da.site_id)
    for sid, nbrs in neighbours.items():
        assert len(nbrs) >= 2, f"Tier-1 {sid} has {len(nbrs)} backbone neighbours"


def test_branch_ce_instantiated() -> None:
    """BRANCH_CE devices must actually appear after BSS integration."""
    from src.sim.bss.branch_topology import integrate_branches_into_topology
    from src.sim.bss.generator import generate as generate_bss
    topology = generate(seed=42)
    customers, _ = generate_bss(seed=42)
    tier_lookup = {c.id: c.tier for c in customers}
    topology = integrate_branches_into_topology(topology, tier_lookup, seed=42)
    branches = [d for d in topology.devices if d.role == "BRANCH_CE"]
    # 16 anchors with 250+ branches total per yaml.
    assert len(branches) >= 200


def test_branch_ces_wired_to_pe_vpn() -> None:
    """Every BRANCH_CE has at least one local_loop to PE_VPN."""
    from src.sim.bss.branch_topology import integrate_branches_into_topology
    from src.sim.bss.generator import generate as generate_bss
    topology = generate(seed=42)
    customers, _ = generate_bss(seed=42)
    tier_lookup = {c.id: c.tier for c in customers}
    topology = integrate_branches_into_topology(topology, tier_lookup, seed=42)
    devices_by_host = {d.hostname: d for d in topology.devices}
    branches = {d.hostname for d in topology.devices if d.role == "BRANCH_CE"}
    branches_with_loop: set[str] = set()
    for l in topology.links:
        if l.link_type != "local_loop":
            continue
        for endpoint in (l.a, l.b):
            if endpoint in branches:
                other = l.b if endpoint == l.a else l.a
                if devices_by_host[other].role == "PE_VPN":
                    branches_with_loop.add(endpoint)
    # Most branches should be wired (some pop_devs may lack PE_VPN at start).
    coverage = len(branches_with_loop) / max(1, len(branches))
    assert coverage > 0.8


def test_links_have_stable_id() -> None:
    """Critique fix — link_id must be present for maintenance / audit refs."""
    topology = generate(seed=42)
    for l in topology.links[:50]:
        assert l.link_id != ""
        assert "--" in l.link_id


def test_services_have_dscp_stamped() -> None:
    """Critique fix — services must carry DSCP from their class."""
    _, services = generate_bss(seed=42)
    real_time = [s for s in services if s.service_class == "real_time"]
    best_effort = [s for s in services if s.service_class == "best_effort"]
    if real_time:
        assert real_time[0].dscp_mark == "EF"
        assert real_time[0].dscp_value == 46
    if best_effort:
        assert best_effort[0].dscp_mark == "DF"
        assert best_effort[0].dscp_value == 0


def test_background_customers_get_secondary_pops() -> None:
    """At least some background customers should have secondary_pops set."""
    customers, _ = generate_bss(seed=42)
    bg = [c for c in customers if not c.is_anchor]
    with_secondary = [c for c in bg if c.secondary_pops]
    # ~55% expected per generator.
    assert len(with_secondary) / max(1, len(bg)) > 0.4


def test_schrems_ii_blocks_us_clouds() -> None:
    """Critique fix — Schrems II must block EU customers from US cloud zones."""
    from src.twin.store.jurisdictions import (
        implicit_jurisdictions_for_eu_customer,
        schrems_ii_blocks_destination,
    )
    # German customer auto-inherits GDPR.
    juris = implicit_jurisdictions_for_eu_customer("DE")
    assert len(juris) > 0
    assert any(j.id == "gdpr_eu" for j in juris)
    # US cloud regions blocked.
    assert schrems_ii_blocks_destination("aws_us_east_1")
    assert schrems_ii_blocks_destination("azure_eastus")
    # EU regions not blocked.
    assert not schrems_ii_blocks_destination("aws_eu_west_1")


def test_link_maintenance_query() -> None:
    """Maintenance store should expose link-level queries."""
    from datetime import datetime

    from src.twin.store.maintenance import (
        link_under_maintenance,
        windows_affecting_link,
    )
    # Use a known link id from seed YAML.
    moment = datetime(2026, 6, 15, 4, 0, 0)
    w = link_under_maintenance("PAR-LON-bb-01", moment)
    # Should hit mw-001 active at this time.
    if w is not None:
        assert "PAR-LON" in w.affected_links[0] or w.id == "mw-001"
    # Historical view always returns the windows that mention the link.
    all_windows = windows_affecting_link("PAR-LON-bb-01")
    assert len(all_windows) >= 1
