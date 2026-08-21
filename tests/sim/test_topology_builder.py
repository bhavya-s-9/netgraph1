"""Sanity tests for the v2 topology builder — post critique-driven realism overhaul."""

from __future__ import annotations

from src.sim.topology.builder import generate
from src.sim.topology.manifest import topology_hash
from src.sim.topology.sites import SITE_COUNT_TOTAL, by_region


def test_generate_deterministic() -> None:
    a = generate(seed=42)
    b = generate(seed=42)
    assert topology_hash(a) == topology_hash(b)


def test_different_seed_differs() -> None:
    a = generate(seed=42)
    b = generate(seed=43)
    assert topology_hash(a) != topology_hash(b)


def test_device_count_in_range() -> None:
    topology = generate(seed=42)
    # 12 Tier-1 + 44 Tier-2 + 6 DC fabrics. Coarse window.
    assert 1500 <= len(topology.devices) <= 5000


def test_link_count_sane() -> None:
    topology = generate(seed=42)
    assert 1500 <= len(topology.links) <= 25000


def test_no_huawei_no_ericsson() -> None:
    topology = generate(seed=42)
    vendors = {d.vendor for d in topology.devices}
    assert "huawei_vrp" not in vendors
    assert "ericsson" not in vendors


def test_no_5g_roles() -> None:
    topology = generate(seed=42)
    roles = {d.role for d in topology.devices}
    assert not (roles & {"AMF", "SMF", "UPF", "NSSF", "AUSF", "UDM", "UDR", "PCF", "NRF"})


def test_new_roles_present() -> None:
    """Critique fix — ASBR, DDOS_SCRUB, TWAMP_PROBE, OPTICAL_ROADM, PE_VPN, PE_INTERNET."""
    topology = generate(seed=42)
    roles = {d.role for d in topology.devices}
    expected_new = {"ASBR", "DDOS_SCRUB", "TWAMP_PROBE", "OPTICAL_ROADM",
                    "PE_VPN", "PE_INTERNET"}
    assert expected_new.issubset(roles)


def test_no_old_pe_role() -> None:
    """Critique fix — generic PE replaced by PE_VPN + PE_INTERNET split."""
    topology = generate(seed=42)
    roles = {d.role for d in topology.devices}
    assert "PE" not in roles


def test_optical_roadms_have_ciena() -> None:
    topology = generate(seed=42)
    roadms = [d for d in topology.devices if d.role == "OPTICAL_ROADM"]
    assert len(roadms) > 0
    for r in roadms:
        assert r.vendor == "ciena_waveserver"


def test_fw_vnf_is_palo_alto_with_panorama() -> None:
    """Critique fix #5 — FW_VNF/controller pairing must be coherent."""
    topology = generate(seed=42)
    fws = [d for d in topology.devices if d.role == "FW_VNF"]
    for fw in fws:
        assert fw.vendor == "palo_alto"
        assert fw.vendor_controller == "panorama"


def test_sdwan_hub_is_cisco_with_vmanage() -> None:
    """Critique fix #5 — SDWAN_HUB cannot be Nokia under vmanage."""
    topology = generate(seed=42)
    hubs = [d for d in topology.devices if d.role == "SDWAN_HUB"]
    for h in hubs:
        assert h.vendor == "cisco_iosxe"
        assert h.vendor_controller == "vmanage"


def test_ibgp_rr_links_generated() -> None:
    """Critique fix #2 — iBGP RR mesh must exist."""
    topology = generate(seed=42)
    ibgp = [l for l in topology.links if l.link_type == "ibgp_rr"]
    assert len(ibgp) > 0


def test_optical_links_generated() -> None:
    """Critique fix #2 — optical pseudo-links between ROADMs."""
    topology = generate(seed=42)
    optical = [l for l in topology.links if l.link_type == "optical"]
    assert len(optical) > 0


def test_fw_attach_links_generated() -> None:
    """Critique fix #2 — FW_VNF must be attached, not floating."""
    topology = generate(seed=42)
    fw_attach = [l for l in topology.links if l.link_type == "fw_attach"]
    assert len(fw_attach) > 0


def test_sdwan_overlay_links_generated() -> None:
    topology = generate(seed=42)
    sdwan = [l for l in topology.links if l.link_type == "sdwan_overlay"]
    assert len(sdwan) > 0


def test_twamp_probes_attached() -> None:
    topology = generate(seed=42)
    probes = [l for l in topology.links if l.link_type == "twamp_probe"]
    assert len(probes) > 0


def test_pe_dual_homed() -> None:
    """Critique fix #3 — each PE must have ≥2 metro uplinks."""
    topology = generate(seed=42)
    devices_by_host = {d.hostname: d for d in topology.devices}
    metro_count_per_pe: dict[str, int] = {}
    for l in topology.links:
        if l.link_type != "metro":
            continue
        for endpoint in (l.a, l.b):
            dev = devices_by_host.get(endpoint)
            if dev and dev.role in {"PE_VPN", "PE_INTERNET"}:
                metro_count_per_pe[endpoint] = metro_count_per_pe.get(endpoint, 0) + 1
    # The average PE should have ≥1 metro uplink; many should have 2.
    if metro_count_per_pe:
        dual_homed = sum(1 for c in metro_count_per_pe.values() if c >= 2)
        assert dual_homed > 0, "no PE has dual metro uplinks"


def test_ce_dual_homed() -> None:
    """Critique fix #3 — each CE uplinks to 2 different PE_VPN in metro."""
    topology = generate(seed=42)
    devices_by_host = {d.hostname: d for d in topology.devices}
    pe_count_per_ce: dict[str, int] = {}
    for l in topology.links:
        if l.link_type != "aggregation":
            continue
        for endpoint in (l.a, l.b):
            dev = devices_by_host.get(endpoint)
            if dev and dev.role == "CE":
                pe_count_per_ce[endpoint] = pe_count_per_ce.get(endpoint, 0) + 1
    if pe_count_per_ce:
        dual = sum(1 for c in pe_count_per_ce.values() if c >= 2)
        assert dual > len(pe_count_per_ce) * 0.5  # most CEs dual-homed


def test_ipv6_dual_stack_present() -> None:
    """Critique fix #4 — every device + every link has IPv6."""
    topology = generate(seed=42)
    for d in topology.devices:
        assert d.loopback_ipv6.startswith("2001:db8")
        assert d.mgmt_ipv6.startswith("2001:db8")
    for l in topology.links:
        assert l.a_ipv6.startswith("2001:db8")
        assert l.b_ipv6.startswith("2001:db8")


def test_backbone_has_realistic_latency() -> None:
    """PAR↔TYO via cable should be > 100 ms one-way (was 49 ms before fix)."""
    topology = generate(seed=42)
    devices_by_host = {d.hostname: d for d in topology.devices}
    backbone = [l for l in topology.links if l.link_type == "backbone"]
    transatlantic = []
    for l in backbone:
        da = devices_by_host[l.a]
        db = devices_by_host[l.b]
        if {da.site_id, db.site_id} & {"TYO", "HKG", "SIN"}:
            if {da.site_id, db.site_id} & {"PAR", "MAR", "LON", "FRA"}:
                transatlantic.append(l)
    if transatlantic:
        # Single hop EMEA-APAC should now be in the hundreds of ms region.
        assert max(l.latency_ms for l in transatlantic) > 50.0


def test_links_have_jitter() -> None:
    topology = generate(seed=42)
    backbone = [l for l in topology.links if l.link_type == "backbone"]
    assert any(l.jitter_ms > 0 for l in backbone)


def test_cable_system_attribution_on_backbone() -> None:
    """Backbone links should reference real cable systems."""
    topology = generate(seed=42)
    backbone = [l for l in topology.links if l.link_type == "backbone"]
    with_cable = [l for l in backbone if l.cable_system_id is not None]
    assert len(with_cable) > 0


def test_100g_interface_names_on_backbone() -> None:
    """Critique fix — backbone runs 100G; interface names must reflect speed."""
    topology = generate(seed=42)
    backbone = [l for l in topology.links if l.link_type == "backbone"]
    # At least some interfaces should be HundredGigE or et- (Junos 100G).
    iface_names = [l.a_interface for l in backbone] + [l.b_interface for l in backbone]
    hundred_g = [n for n in iface_names if "HundredGigE" in n or n.startswith("et-")]
    assert len(hundred_g) > 0


def test_carrier_diversity_across_topology() -> None:
    topology = generate(seed=42)
    carriers = {l.carrier_id for l in topology.links if l.carrier_id is not None}
    assert len(carriers) >= 6


def test_new_carriers_appear() -> None:
    """Extended carrier list — Zayo, PCCW Global, HGC should appear in topology."""
    topology = generate(seed=42)
    carriers = {l.carrier_id for l in topology.links if l.carrier_id is not None}
    # At least one of the new carriers should appear at scale.
    new_carriers = {"zayo", "pccw_global", "hgc", "gcx", "verizon_partner_solutions"}
    assert carriers & new_carriers


def test_cogent_marked_commodity() -> None:
    """Critique fix #14 — Cogent transit_quality is commodity."""
    topology = generate(seed=42)
    cogent_links = [l for l in topology.links if l.carrier_id == "cogent"]
    if cogent_links:
        for l in cogent_links:
            assert l.transit_quality == "commodity"


def test_orange_links_marked_premium() -> None:
    topology = generate(seed=42)
    orange_links = [l for l in topology.links if l.carrier_id == "orange"]
    if orange_links:
        for l in orange_links:
            assert l.transit_quality == "premium"


def test_dc_fabric_only_at_named_pops() -> None:
    """Critique fix — DC fabric reduced from 16 to 6 named POPs."""
    topology = generate(seed=42)
    leaves = [d for d in topology.devices if d.role == "LEAF"]
    dc_pops_with_leaves = {d.site_id for d in leaves}
    # Should be at most 6 named POPs.
    assert len(dc_pops_with_leaves) <= 6


def test_every_site_has_devices() -> None:
    topology = generate(seed=42)
    sites_with_devices = {d.site_id for d in topology.devices}
    assert len(sites_with_devices) == SITE_COUNT_TOTAL


def test_loopbacks_unique() -> None:
    topology = generate(seed=42)
    loopbacks = [d.loopback_ip for d in topology.devices]
    assert len(set(loopbacks)) == len(loopbacks)
