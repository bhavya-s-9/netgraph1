"""Topology builder — sites + role policy → 3000-device fleet + ~5100 links.

Per `docs_netgraph/01-topology_algorithms.md` + `01-network_plan.md` +
`01-topology_types.md`. The orchestrator `generate(seed, profile)` returns a
frozen `Topology` snapshot; downstream code (Postgres mirror, Neo4j loader,
device registry) consumes that snapshot rather than re-deriving anything.

Determinism rules:
- Site list is frozen — see `cities.py`.
- Every random pick goes through `PRNG(seed).stream(label)` so the same seed
  produces byte-identical Topology, verifiable via `topology_hash()`.
- Iteration over dicts/sets is sorted by stable keys before any choice that
  affects output ordering.
"""

from __future__ import annotations

import hashlib
import json
import random
from collections.abc import Iterable
from dataclasses import dataclass

from src.sim.topology.cities import (
    FIVEG_CORE_SITES,
    TIER1_SITES,
    TIER2_SITES,
    Site,
    by_id,
    sites_hash,
)
from src.sim.topology.geo import nearest_k
from src.sim.topology.interfaces import InterfaceAllocator
from src.sim.topology.models import LinkType, TopoDevice, TopoLink
from src.sim.topology.prng import PRNG
from src.sim.topology.roles import (
    DCFABRIC_POLICY,
    DCFABRIC_TIER2_SLICE,
    FIVEG_POLICY,
    TIER1_POLICY,
    TIER2_POLICY,
    VENDOR_PRNG_LABEL,
    Role,
    RoleSpec,
    VendorId,
)
from src.sim.topology.sr_overlay import SrPolicy, synthesise as synthesise_sr_overlay

# Default ISIS metrics by link type, from docs_netgraph/01-topology_algorithms.md.
DEFAULT_ISIS_METRIC: dict[LinkType, int] = {
    "backbone": 100,
    "metro": 50,
    "ibgp_rr": 50,
    "aggregation": 20,
    "service": 20,
    "optical": 200,
    "5g_n3": 10,
    "5g_n4": 10,
    "5g_n11": 10,
    "5g_n14": 10,
    "5g_n22": 10,
    "5g_nrf": 5,
    "dcfabric": 10,
    "sdwan_overlay": 100,
    "fw_attach": 20,
}

# Default per-link bandwidth (Gbps) by link type.
DEFAULT_BANDWIDTH_GBPS: dict[LinkType, float] = {
    "backbone": 100.0,
    "metro": 100.0,        # PE↔P
    "ibgp_rr": 100.0,
    "aggregation": 40.0,
    "service": 10.0,
    "optical": 100.0,
    "5g_n3": 100.0,
    "5g_n4": 100.0,
    "5g_n11": 40.0,
    "5g_n14": 40.0,
    "5g_n22": 10.0,
    "5g_nrf": 10.0,
    "dcfabric": 40.0,
    "sdwan_overlay": 1.0,
    "fw_attach": 10.0,
}

# Vendor OS versions weighted toward recency (per 01-vendor_specs.md).
VENDOR_OS_VERSIONS: dict[VendorId, tuple[tuple[str, int], ...]] = {
    "cisco_iosxe": (
        ("17.12.03", 40), ("17.09.05", 30), ("17.15.01", 20), ("17.06.04", 10),
    ),
    "cisco_iosxr": (
        ("7.10.2", 40), ("7.8.2", 30), ("7.11.2", 20), ("7.5.4", 10),
    ),
    "nokia_sros": (
        ("23.10.R1", 40), ("23.7.R2", 30), ("23.3.R3", 20), ("22.10.R4", 10),
    ),
    "juniper_junos": (
        ("23.2R1", 40), ("22.4R2", 30), ("22.2R3", 20), ("21.4R3", 10),
    ),
    "huawei_vrp": (
        ("V800R023C10", 40), ("V800R023C00", 30), ("V800R022C10", 20),
        ("V800R022C00", 10),
    ),
    "ericsson": (
        ("CNIS-24.3.0", 40), ("CNIS-24.1.0", 35), ("CNIS-23.4.0", 25),
    ),
}


@dataclass(frozen=True, slots=True)
class Topology:
    """Immutable snapshot returned by `generate()`.

    `sr_policies` added 2026-06-01 (Decision 2 — SR + FlexAlgo IN scope).
    Empty tuple for topologies built before the SR overlay step.
    """

    seed: int
    profile: str
    sites_hash: str
    devices: tuple[TopoDevice, ...]
    links: tuple[TopoLink, ...]
    sr_policies: tuple[SrPolicy, ...] = ()

    @property
    def device_count(self) -> int:
        return len(self.devices)

    @property
    def link_count(self) -> int:
        return len(self.links)

    @property
    def sr_policy_count(self) -> int:
        return len(self.sr_policies)

    def topology_hash(self) -> str:
        payload = {
            "sites_hash": self.sites_hash,
            "devices": [
                {
                    "hostname": d.hostname,
                    "site": d.site_id,
                    "vendor": d.vendor,
                    "role": d.role,
                    "os_version": d.os_version,
                    "tier": d.tier,
                }
                for d in self.devices
            ],
            "links": [
                {
                    "a": l.device_a,
                    "b": l.device_b,
                    "type": l.link_type,
                    "bw": l.bandwidth_gbps,
                    "isis": l.isis_metric,
                    # SR/FlexAlgo + latency fields included in the hash so
                    # the SR overlay step contributes to topology identity.
                    "lat": l.latency_ms,
                    "sr": l.sr_policy_id,
                    "fa": l.flex_algo_id,
                }
                for l in self.links
            ],
            "sr_policies": [
                {
                    "id": p.id,
                    "headend": p.headend,
                    "endpoint": p.endpoint,
                    "color": p.color,
                    "binding_sid": p.binding_sid,
                    "segments": list(p.segments),
                }
                for p in self.sr_policies
            ],
        }
        blob = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()


# ============================================================================
# Step 1 — devices per site
# ============================================================================


def _pick_vendor(spec: RoleSpec, rng: random.Random) -> VendorId:
    if spec.vendor_weights is None:
        return rng.choice(list(spec.vendors))
    return rng.choices(list(spec.vendors), weights=list(spec.vendor_weights), k=1)[0]


def _pick_os_version(vendor: VendorId, rng: random.Random) -> str:
    pairs = VENDOR_OS_VERSIONS[vendor]
    versions = [v for v, _ in pairs]
    weights = [w for _, w in pairs]
    return rng.choices(versions, weights=weights, k=1)[0]


def _stable_local_rng(seed: int, site_id: str, role: str) -> random.Random:
    """blake2b-derived per-(site, role) RNG.

    Avoids Python's built-in `hash()` because PYTHONHASHSEED randomises it
    across processes, breaking cross-process determinism (caught during
    ADR-0017 fleet rebalance).
    """
    material = f"{seed}|{site_id}|{role}".encode()
    digest = hashlib.blake2b(material, digest_size=8).digest()
    return random.Random(int.from_bytes(digest, "big", signed=False))


def _build_devices_for_site(
    seed: int,
    site: Site,
    policy: tuple[RoleSpec, ...],
    prng: PRNG,
) -> list[TopoDevice]:
    """Apply role policy for one site → list of TopoDevice. Stable per seed."""
    devices: list[TopoDevice] = []
    for spec in policy:
        local_rng = _stable_local_rng(seed, site.id, spec.role)
        count = local_rng.randint(spec.count_min, spec.count_max)
        for i in range(1, count + 1):
            vendor_rng = prng.stream(
                VENDOR_PRNG_LABEL.get(spec.vendors[0], "devices.cisco_iosxe")
            )
            vendor = _pick_vendor(spec, vendor_rng)
            os_version = _pick_os_version(vendor, vendor_rng)
            hostname = f"{site.id}-{spec.role}-{i:02d}"
            devices.append(
                TopoDevice(
                    hostname=hostname,
                    site_id=site.id,
                    region=site.region,
                    vendor=vendor,
                    role=spec.role,
                    os_version=os_version,
                    tier=str(site.tier),
                    seq_in_site=i,
                )
            )
    return devices


def _dcfabric_sites() -> tuple[Site, ...]:
    """Sites that host DC fabric: all 8 5G core + first N Tier-2 by city order.

    Per ADR-0017 + `docs_netgraph/01-topology_types.md` "Leaf-Spine — Used
    inside 5G core sites and metro POPs hosting VNFs".
    """
    return tuple(FIVEG_CORE_SITES) + tuple(TIER2_SITES[:DCFABRIC_TIER2_SLICE])


def build_all_devices(seed: int, prng: PRNG) -> list[TopoDevice]:
    """Build every device across all sites following role policy + ADR-0017."""
    out: list[TopoDevice] = []
    for site in TIER1_SITES:
        out.extend(_build_devices_for_site(seed, site, TIER1_POLICY, prng))
    for site in TIER2_SITES:
        out.extend(_build_devices_for_site(seed, site, TIER2_POLICY, prng))
    for site in FIVEG_CORE_SITES:
        out.extend(_build_devices_for_site(seed, site, FIVEG_POLICY, prng))
    # DC fabric overlay — LEAF + SPINE only at sites that host VNFs.
    for site in _dcfabric_sites():
        out.extend(_build_devices_for_site(seed, site, DCFABRIC_POLICY, prng))
    return out


# ============================================================================
# Step 2 — link helpers
# ============================================================================


def _devices_by_site_role(
    devices: Iterable[TopoDevice],
) -> dict[tuple[str, Role], list[TopoDevice]]:
    out: dict[tuple[str, Role], list[TopoDevice]] = {}
    for d in devices:
        out.setdefault((d.site_id, d.role), []).append(d)
    for k in out:
        out[k].sort(key=lambda d: d.hostname)
    return out


def _make_link(
    a: TopoDevice,
    b: TopoDevice,
    link_type: LinkType,
    ifaces: dict[VendorId, InterfaceAllocator],
    *,
    rng_jitter: random.Random | None = None,
    bandwidth_override: float | None = None,
) -> TopoLink:
    bw = bandwidth_override if bandwidth_override is not None else DEFAULT_BANDWIDTH_GBPS[link_type]
    base_metric = DEFAULT_ISIS_METRIC[link_type]
    if rng_jitter is not None:
        # ±10% jitter, rounded to int.
        jitter = rng_jitter.uniform(-0.10, 0.10)
        metric = max(1, int(round(base_metric * (1 + jitter))))
    else:
        metric = base_metric
    iface_a = ifaces[a.vendor].allocate(a.hostname, bw)
    iface_b = ifaces[b.vendor].allocate(b.hostname, bw)
    return TopoLink.make(
        a=a.hostname,
        b=b.hostname,
        link_type=link_type,
        iface_a=iface_a,
        iface_b=iface_b,
        bandwidth_gbps=bw,
        isis_metric=metric,
    )


# ============================================================================
# Step 3 — backbone partial mesh (Tier 1 P↔P)
# ============================================================================


def _build_backbone_links(
    devices: list[TopoDevice],
    prng: PRNG,
    ifaces: dict[VendorId, InterfaceAllocator],
) -> list[TopoLink]:
    """Tier-1 backbone mesh: K=3 nearest siblings + cross-region + random fill."""
    by_sr = _devices_by_site_role(devices)
    tier1_sites = list(TIER1_SITES)
    rng = prng.stream("links.backbone")
    metric_rng = prng.stream("igp.isis_metric")
    links: list[TopoLink] = []
    site_pairs: set[frozenset[str]] = set()

    # 1. Each Tier-1 site connects to its K=3 nearest siblings.
    for site in tier1_sites:
        neighbours = nearest_k(site.lat, site.lon, tier1_sites, k=3, exclude=site)
        for nb in neighbours:
            site_pairs.add(frozenset({site.id, nb.id}))

    # 2. Cross-region guarantee: each Tier-1 must link to at least one site in
    #    every other region (geographic diversity).
    by_region: dict[str, list[Site]] = {}
    for s in tier1_sites:
        by_region.setdefault(s.region, []).append(s)
    for site in tier1_sites:
        for other_region, members in sorted(by_region.items()):
            if other_region == site.region:
                continue
            already = any(frozenset({site.id, m.id}) in site_pairs for m in members)
            if already:
                continue
            pick = nearest_k(site.lat, site.lon, members, k=1)[0]
            site_pairs.add(frozenset({site.id, pick.id}))

    # 3. Random fill until total ≈ 1.5× site count.
    target = int(1.5 * len(tier1_sites))
    candidates: list[frozenset[str]] = []
    for i, a in enumerate(tier1_sites):
        for b in tier1_sites[i + 1 :]:
            pair = frozenset({a.id, b.id})
            if pair not in site_pairs:
                candidates.append(pair)
    rng.shuffle(candidates)
    while len(site_pairs) < target and candidates:
        site_pairs.add(candidates.pop())

    # 4. Each site-pair = 2-3 parallel physical links (ECMP).
    for pair in sorted(site_pairs, key=lambda p: tuple(sorted(p))):
        a_id, b_id = sorted(pair)
        a_router = _pick_router(by_sr.get((a_id, "P"), []), rng)
        b_router = _pick_router(by_sr.get((b_id, "P"), []), rng)
        if a_router is None or b_router is None:
            continue
        # Inter-region pairs get higher metric.
        inter_region = by_id(a_id).region != by_id(b_id).region
        parallel = rng.randint(2, 3)
        for _ in range(parallel):
            link = _make_link(
                a_router, b_router, "backbone", ifaces, rng_jitter=metric_rng
            )
            if inter_region:
                # Override metric to "inter-region" baseline 500 with jitter.
                jitter = metric_rng.uniform(-0.10, 0.10)
                new_metric = max(1, int(round(500 * (1 + jitter))))
                link = TopoLink(
                    device_a=link.device_a,
                    device_b=link.device_b,
                    link_type=link.link_type,
                    local_interface_a=link.local_interface_a,
                    local_interface_b=link.local_interface_b,
                    bandwidth_gbps=link.bandwidth_gbps,
                    isis_metric=new_metric,
                    ospf_cost=new_metric,
                    metadata=link.metadata,
                )
            links.append(link)
    return links


def _pick_router(pool: list[TopoDevice], rng: random.Random) -> TopoDevice | None:
    if not pool:
        return None
    return rng.choice(pool)


# ============================================================================
# Step 4 — RR uplinks within Tier-1 sites
# ============================================================================


def _build_rr_uplinks(
    devices: list[TopoDevice],
    ifaces: dict[VendorId, InterfaceAllocator],
) -> list[TopoLink]:
    """Every RR connects to every P at the same site (full-mesh ibgp_rr)."""
    by_sr = _devices_by_site_role(devices)
    links: list[TopoLink] = []
    for site in TIER1_SITES:
        rrs = by_sr.get((site.id, "RR"), [])
        ps = by_sr.get((site.id, "P"), [])
        for rr in rrs:
            for p in ps:
                links.append(_make_link(rr, p, "ibgp_rr", ifaces))
    return links


# ============================================================================
# Step 5 — metro links (Tier-2)
# ============================================================================


def _build_metro_links(
    devices: list[TopoDevice],
    prng: PRNG,
    ifaces: dict[VendorId, InterfaceAllocator],
) -> list[TopoLink]:
    """Tier-2 → nearest Tier-1 dual-home, intra-site PE↔PE full mesh,
    CE → 2 PEs, AGG_SW → 2 PEs."""
    by_sr = _devices_by_site_role(devices)
    rng = prng.stream("links.metro")
    metric_rng = prng.stream("igp.isis_metric")
    tier1_sites = list(TIER1_SITES)
    links: list[TopoLink] = []

    for metro in TIER2_SITES:
        # 1. Dual-home: pick 2 nearest Tier-1 backbones.
        backbones = nearest_k(metro.lat, metro.lon, tier1_sites, k=2)
        metro_pes = by_sr.get((metro.id, "PE"), [])
        for backbone_site in backbones:
            backbone_ps = by_sr.get((backbone_site.id, "P"), [])
            for pe in metro_pes:
                # Each PE dual-homes to 2 P routers at this backbone.
                if not backbone_ps:
                    continue
                picks = rng.sample(backbone_ps, k=min(2, len(backbone_ps)))
                for p in picks:
                    links.append(
                        _make_link(pe, p, "metro", ifaces, rng_jitter=metric_rng)
                    )

        # 2. Intra-site PE↔PE full mesh.
        for i, pe_a in enumerate(metro_pes):
            for pe_b in metro_pes[i + 1 :]:
                links.append(
                    _make_link(pe_a, pe_b, "metro", ifaces, rng_jitter=metric_rng)
                )

        # 3. Every CE attaches to 2 of the PEs.
        ces = by_sr.get((metro.id, "CE"), [])
        for ce in ces:
            if not metro_pes:
                continue
            picks = rng.sample(metro_pes, k=min(2, len(metro_pes)))
            for pe in picks:
                links.append(_make_link(ce, pe, "metro", ifaces))

        # 4. AGG_SW attaches to 2 PEs.
        aggs = by_sr.get((metro.id, "AGG_SW"), [])
        for agg in aggs:
            if not metro_pes:
                continue
            picks = rng.sample(metro_pes, k=min(2, len(metro_pes)))
            for pe in picks:
                links.append(_make_link(agg, pe, "aggregation", ifaces))

        # 5. FW_VNF attaches to one PE (perimeter).
        fws = by_sr.get((metro.id, "FW_VNF"), [])
        for fw in fws:
            if not metro_pes:
                continue
            pe = rng.choice(metro_pes)
            links.append(_make_link(fw, pe, "fw_attach", ifaces))

    return links


# ============================================================================
# Step 6 — 5G service mesh
# ============================================================================


def _build_5g_mesh(
    devices: list[TopoDevice],
    ifaces: dict[VendorId, InterfaceAllocator],
) -> list[TopoLink]:
    """5G core SBA links (N3/N4/N11/Nnrf) + inter-site N14 for handover."""
    by_sr = _devices_by_site_role(devices)
    links: list[TopoLink] = []

    for site in FIVEG_CORE_SITES:
        amfs = by_sr.get((site.id, "AMF"), [])
        smfs = by_sr.get((site.id, "SMF"), [])
        upfs = by_sr.get((site.id, "UPF"), [])
        nrfs = by_sr.get((site.id, "NRF"), [])
        nssfs = by_sr.get((site.id, "NSSF"), [])
        pcfs = by_sr.get((site.id, "PCF"), [])
        ausfs = by_sr.get((site.id, "AUSF"), [])
        udms = by_sr.get((site.id, "UDM"), [])
        udrs = by_sr.get((site.id, "UDR"), [])

        # All NFs register with every NRF (service discovery).
        all_nfs = amfs + smfs + upfs + nssfs + pcfs + ausfs + udms + udrs
        for nf in all_nfs:
            for nrf in nrfs:
                links.append(_make_link(nf, nrf, "5g_nrf", ifaces))

        # AMF ↔ SMF (N11).
        for amf in amfs:
            for smf in smfs:
                links.append(_make_link(amf, smf, "5g_n11", ifaces))

        # SMF ↔ UPF (N4).
        for smf in smfs:
            for upf in upfs:
                links.append(_make_link(smf, upf, "5g_n4", ifaces))

        # UPF ↔ UPF same site (N3 internal).
        for i, u1 in enumerate(upfs):
            for u2 in upfs[i + 1 :]:
                links.append(_make_link(u1, u2, "5g_n3", ifaces))

        # AMF ↔ NSSF (N22).
        for amf in amfs:
            for nssf in nssfs:
                links.append(_make_link(amf, nssf, "5g_n22", ifaces))

    # Inter-site AMF ↔ AMF handover (N14) — connect each 5G site's AMFs to one
    # AMF at every other 5G site, picking the lex-first AMF for determinism.
    sites_amf: dict[str, list[TopoDevice]] = {}
    for s in FIVEG_CORE_SITES:
        sites_amf[s.id] = sorted(by_sr.get((s.id, "AMF"), []), key=lambda d: d.hostname)
    site_ids = sorted(sites_amf)
    for i, sa in enumerate(site_ids):
        for sb in site_ids[i + 1 :]:
            if not sites_amf[sa] or not sites_amf[sb]:
                continue
            links.append(_make_link(sites_amf[sa][0], sites_amf[sb][0], "5g_n14", ifaces))
    return links


# ============================================================================
# Step 7 — Optical rings (within Tier-1 sites)
# ============================================================================


def _build_optical_rings(
    devices: list[TopoDevice],
    ifaces: dict[VendorId, InterfaceAllocator],
) -> list[TopoLink]:
    """Bidirectional ROADM ring per Tier-1 site."""
    by_sr = _devices_by_site_role(devices)
    links: list[TopoLink] = []
    for site in TIER1_SITES:
        ring = sorted(by_sr.get((site.id, "ROADM"), []), key=lambda d: d.hostname)
        if len(ring) < 2:
            continue
        for i in range(len(ring)):
            a = ring[i]
            b = ring[(i + 1) % len(ring)]  # close the ring
            links.append(_make_link(a, b, "optical", ifaces))
    return links


# ============================================================================
# Orchestrator
# ============================================================================


def generate(seed: int, profile: str = "standard") -> Topology:
    """Build the full 3000-device topology from a seed."""
    if profile not in ("lite", "standard", "full"):
        raise ValueError(f"unknown profile: {profile}")
    prng = PRNG(seed)
    devices = build_all_devices(seed, prng)
    devices.sort(key=lambda d: d.hostname)  # canonicalise for repeat-builds

    # One InterfaceAllocator per vendor — shared across link-builder steps so
    # interface numbers don't restart per builder.
    vendors: tuple[VendorId, ...] = (
        "cisco_iosxe", "cisco_iosxr", "nokia_sros",
        "juniper_junos", "huawei_vrp", "ericsson",
    )
    ifaces: dict[VendorId, InterfaceAllocator] = {
        v: InterfaceAllocator(v) for v in vendors
    }

    links: list[TopoLink] = []
    links += _build_backbone_links(devices, prng, ifaces)
    links += _build_rr_uplinks(devices, ifaces)
    links += _build_metro_links(devices, prng, ifaces)
    links += _build_5g_mesh(devices, ifaces)
    links += _build_optical_rings(devices, ifaces)

    # Canonical link ordering for stable topology hash.
    links.sort(
        key=lambda l: (
            l.device_a,
            l.device_b,
            l.link_type,
            l.local_interface_a,
            l.local_interface_b,
        )
    )

    # SR/FlexAlgo + per-link latency overlay (Decision 2, 2026-06-01).
    # Post-processes the link list to populate latency_ms + flex_algo_id +
    # sr_policy_id on a deterministic subset of inter-region backbone links.
    links, sr_policies = synthesise_sr_overlay(devices, links, prng)

    return Topology(
        seed=seed,
        profile=profile,
        sites_hash=sites_hash(),
        devices=tuple(devices),
        links=tuple(links),
        sr_policies=tuple(sr_policies),
    )


__all__ = ["DEFAULT_BANDWIDTH_GBPS", "DEFAULT_ISIS_METRIC", "Topology", "generate"]
