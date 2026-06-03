"""Iter 1 SR/FlexAlgo + per-link latency overlay tests.

Verifies the post-build enrichment step in `src/sim/topology/sr_overlay.py`:

1. Every link has `latency_ms` populated; intra-site links use the floor,
   inter-site links scale with great-circle distance.
2. Inter-region backbone links land on FlexAlgo plane 129; everything else
   stays on plane 128.
3. ~20% of inter-region backbone links carry `sr_policy_id`; the referenced
   policies exist in `Topology.sr_policies`.
4. Each `SrPolicy` has well-formed segments + binding_sid.
5. Determinism: same seed → identical SR policies, identical latency_ms,
   identical sr_policy_id assignments.

Per docs_netgraph/00-iteration_status.md "Cross-iter — SR/FlexAlgo retrofit"
+ Decision 2 (2026-06-01).
"""

from __future__ import annotations

import pytest

from src.sim.topology.builder import generate
from src.sim.topology.cities import by_id
from src.sim.topology.geo import great_circle_km
from src.sim.topology.sr_overlay import (
    FIBRE_KM_PER_MS,
    FLEX_ALGO_DEFAULT,
    FLEX_ALGO_LOW_LATENCY,
    INTRA_SITE_LATENCY_MS,
    PER_LINK_OVERHEAD_MS,
    SR_POLICY_OVERLAY_FRACTION,
)


@pytest.mark.fast
def test_every_link_has_latency_ms() -> None:
    """Every link must carry a latency_ms value — no None entries."""
    topo = generate(seed=1337)
    missing = [
        (l.device_a, l.device_b, l.link_type)
        for l in topo.links
        if l.latency_ms is None
    ]
    assert missing == [], f"links without latency_ms: {missing[:5]}"


@pytest.mark.fast
def test_intra_site_links_use_floor() -> None:
    """Optical rings + 5G SBA mesh + dcfabric are intra-site → floor latency."""
    topo = generate(seed=1337)
    devices_by_hostname = {d.hostname: d for d in topo.devices}
    intra_count = 0
    for link in topo.links:
        dev_a = devices_by_hostname[link.device_a]
        dev_b = devices_by_hostname[link.device_b]
        if dev_a.site_id != dev_b.site_id:
            continue
        intra_count += 1
        assert link.latency_ms == INTRA_SITE_LATENCY_MS, (
            f"intra-site link {link.device_a}↔{link.device_b} ({link.link_type}) "
            f"got latency {link.latency_ms}, expected {INTRA_SITE_LATENCY_MS}"
        )
    assert intra_count > 0, "expected at least some intra-site links"


@pytest.mark.fast
def test_inter_site_latency_scales_with_distance() -> None:
    """Inter-site backbone links: latency_ms ≈ great_circle_km / 200 + overhead."""
    topo = generate(seed=1337)
    devices_by_hostname = {d.hostname: d for d in topo.devices}
    checked = 0
    for link in topo.links:
        if link.link_type != "backbone":
            continue
        dev_a = devices_by_hostname[link.device_a]
        dev_b = devices_by_hostname[link.device_b]
        if dev_a.site_id == dev_b.site_id:
            continue
        site_a = by_id(dev_a.site_id)
        site_b = by_id(dev_b.site_id)
        expected_km = great_circle_km(site_a.lat, site_a.lon, site_b.lat, site_b.lon)
        expected_ms = round(expected_km / FIBRE_KM_PER_MS + PER_LINK_OVERHEAD_MS, 3)
        assert link.latency_ms == expected_ms, (
            f"backbone {link.device_a}↔{link.device_b}: "
            f"got {link.latency_ms} ms, expected {expected_ms} ms"
        )
        checked += 1
    assert checked > 50, f"expected many inter-site backbone links, got {checked}"


@pytest.mark.fast
def test_inter_region_backbone_on_low_latency_plane() -> None:
    """Inter-region backbone → flex_algo 129; everything else → 128."""
    topo = generate(seed=1337)
    devices_by_hostname = {d.hostname: d for d in topo.devices}
    low_latency_count = 0
    for link in topo.links:
        dev_a = devices_by_hostname[link.device_a]
        dev_b = devices_by_hostname[link.device_b]
        is_inter_region_backbone = (
            link.link_type == "backbone" and dev_a.region != dev_b.region
        )
        if is_inter_region_backbone:
            assert link.flex_algo_id == FLEX_ALGO_LOW_LATENCY, (
                f"inter-region backbone {link.device_a}↔{link.device_b} "
                f"should be on plane {FLEX_ALGO_LOW_LATENCY}, got {link.flex_algo_id}"
            )
            low_latency_count += 1
        else:
            assert link.flex_algo_id == FLEX_ALGO_DEFAULT, (
                f"link {link.device_a}↔{link.device_b} ({link.link_type}) "
                f"should stay on plane {FLEX_ALGO_DEFAULT}, got {link.flex_algo_id}"
            )
    assert low_latency_count > 0, "expected at least some inter-region backbone links"


@pytest.mark.fast
def test_sr_policies_cover_subset_of_inter_region_backbone() -> None:
    """~20% of inter-region backbone links carry sr_policy_id; the referenced
    policy id exists in topo.sr_policies."""
    topo = generate(seed=1337)
    devices_by_hostname = {d.hostname: d for d in topo.devices}

    inter_region_backbone = [
        l for l in topo.links
        if l.link_type == "backbone"
        and devices_by_hostname[l.device_a].region
        != devices_by_hostname[l.device_b].region
    ]
    marked = [l for l in inter_region_backbone if l.sr_policy_id is not None]

    expected = max(1, int(len(inter_region_backbone) * SR_POLICY_OVERLAY_FRACTION))
    assert len(marked) == expected, (
        f"expected {expected} marked links "
        f"({SR_POLICY_OVERLAY_FRACTION:.0%} of {len(inter_region_backbone)}), "
        f"got {len(marked)}"
    )

    policy_ids = {p.id for p in topo.sr_policies}
    for link in marked:
        assert link.sr_policy_id in policy_ids, (
            f"link references unknown policy {link.sr_policy_id}"
        )
    assert len(policy_ids) == len(marked), (
        "each marked link should map to a distinct policy (v1 model)"
    )


@pytest.mark.fast
def test_sr_policy_well_formed() -> None:
    """Every SrPolicy has a valid segment stack, headend/endpoint match
    segments, and binding_sids are unique."""
    topo = generate(seed=1337)
    assert topo.sr_policies, "expected at least one SR policy"
    binding_sids: set[int] = set()
    for policy in topo.sr_policies:
        assert policy.type == "sr-mpls"
        assert policy.color >= 100
        assert policy.binding_sid >= 9000
        assert policy.binding_sid not in binding_sids, "duplicate binding_sid"
        binding_sids.add(policy.binding_sid)
        assert len(policy.segments) == 2, "v1: two-segment policies only"
        seg_hosts = [host for host, _sid in policy.segments]
        assert seg_hosts[0] == policy.headend
        assert seg_hosts[-1] == policy.endpoint
        for host, sid in policy.segments:
            assert 16000 <= sid < 18000, f"bad Node-SID {sid} for {host}"


@pytest.mark.fast
def test_determinism_same_seed_same_overlay() -> None:
    """Same seed → byte-identical SR policies + latency + flex_algo + sr marks."""
    topo_a = generate(seed=1337)
    topo_b = generate(seed=1337)

    assert topo_a.topology_hash() == topo_b.topology_hash()

    assert [p.id for p in topo_a.sr_policies] == [p.id for p in topo_b.sr_policies]
    assert [p.binding_sid for p in topo_a.sr_policies] == [
        p.binding_sid for p in topo_b.sr_policies
    ]

    assert [l.latency_ms for l in topo_a.links] == [
        l.latency_ms for l in topo_b.links
    ]
    assert [l.sr_policy_id for l in topo_a.links] == [
        l.sr_policy_id for l in topo_b.links
    ]
    assert [l.flex_algo_id for l in topo_a.links] == [
        l.flex_algo_id for l in topo_b.links
    ]


@pytest.mark.fast
def test_different_seed_different_sr_assignment() -> None:
    """Different seed → different SR policy ids (negative determinism check)."""
    topo_a = generate(seed=1337)
    topo_b = generate(seed=1338)
    ids_a = {p.id for p in topo_a.sr_policies}
    ids_b = {p.id for p in topo_b.sr_policies}
    # Some overlap is fine (same region pairs can be picked), but the full
    # sets should differ.
    assert ids_a != ids_b, (
        "different seeds should yield different SR-policy selections"
    )
