"""SR Policy + FlexAlgo + per-link latency overlay.

Post-processes the topology builder's link list to add:

1. `latency_ms` — one-way propagation latency per link, derived from the
   great-circle distance between the two device sites at 200 km·ms⁻¹
   (single-mode fibre group velocity ≈ 2/3 c). Intra-site links get a
   small fixed switching latency.

2. `flex_algo_id` — per RFC 9350 §6 (range 128-255 user-defined).
   128 = default (ISIS metric). 129 = low-latency plane (assigned to
   inter-region backbone links). 130 = low-loss plane (reserved for
   future use).

3. `sr_policy_id` — populated on a deterministic subset of inter-region
   backbone links (~20%). Each marked link references an `SrPolicy`
   created here. v1 simplification: SR policy segment list contains
   the two endpoints of the marked link as Node-SIDs. Real-world
   multi-segment policies (transiting intermediate nodes) are deferred.

References:
  - RFC 8402 (Segment Routing architecture)
  - RFC 9256 (Segment Routing Policy architecture)
  - RFC 9350 (IGP Flexible Algorithm)
  - Per docs_netgraph/00-iteration_status.md "Cross-iter — SR/FlexAlgo
    retrofit" (2026-06-01); decision 2 (SR + FlexAlgo IN scope).
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from src.sim.topology.cities import by_id
from src.sim.topology.geo import great_circle_km
from src.sim.topology.models import TopoDevice, TopoLink
from src.sim.topology.prng import PRNG

# Single-mode fibre group velocity ≈ 200 000 km/s = 200 km/ms.
FIBRE_KM_PER_MS: float = 200.0

# Intra-site latency floor (switching + same-rack fibre runs).
INTRA_SITE_LATENCY_MS: float = 0.1

# Fixed overhead per link for serialisation + queuing at the device.
PER_LINK_OVERHEAD_MS: float = 0.05

# FlexAlgo plane IDs per RFC 9350 §6 user-defined range.
FLEX_ALGO_DEFAULT: int = 128       # ISIS metric (Algorithm 0 equivalent)
FLEX_ALGO_LOW_LATENCY: int = 129   # min-latency plane
FLEX_ALGO_LOW_LOSS: int = 130      # min-loss plane (reserved)

# Fraction of inter-region backbone links to mark with an SR policy.
SR_POLICY_OVERLAY_FRACTION: float = 0.20

# Binding-SID range — start at 9000 to avoid collision with synthetic
# Node-SIDs in the 16000-17999 range.
BINDING_SID_BASE: int = 9000

# Node-SID base — every Tier-1 P router gets a Node-SID = 16000 + index.
NODE_SID_BASE: int = 16000


@dataclass(frozen=True, slots=True)
class SrPolicy:
    """One SR policy synthesised onto the topology.

    Fields:
      id          — unique identifier (e.g. "srp-PAR-LON-001")
      name        — operator-visible name
      type        — "sr-mpls" | "srv6"
      color       — RFC 9256 §2.1 color (matches steering BGP color community)
      endpoint    — hostname of the policy endpoint (tailend)
      headend     — hostname of the policy headend
      binding_sid — binding SID for the policy
      segments    — ordered tuple of (hostname, sid) pairs forming the SID stack
      tenant_id   — tenant scope
    """

    id: str
    name: str
    type: str
    color: int
    endpoint: str
    headend: str
    binding_sid: int
    segments: tuple[tuple[str, int], ...]
    tenant_id: str = "default"


def _compute_link_latency_ms(
    link: TopoLink, devices_by_hostname: dict[str, TopoDevice]
) -> float:
    """Great-circle distance between the two device sites / 200 km·ms⁻¹.

    Returns INTRA_SITE_LATENCY_MS for links where both devices share a site
    (intra-site optical / dcfabric / 5G SBA mesh).
    """
    dev_a = devices_by_hostname.get(link.device_a)
    dev_b = devices_by_hostname.get(link.device_b)
    if dev_a is None or dev_b is None:
        return INTRA_SITE_LATENCY_MS
    if dev_a.site_id == dev_b.site_id:
        return INTRA_SITE_LATENCY_MS
    site_a = by_id(dev_a.site_id)
    site_b = by_id(dev_b.site_id)
    km = great_circle_km(site_a.lat, site_a.lon, site_b.lat, site_b.lon)
    return round(km / FIBRE_KM_PER_MS + PER_LINK_OVERHEAD_MS, 3)


def _assign_flex_algo(
    link: TopoLink, devices_by_hostname: dict[str, TopoDevice]
) -> int:
    """Inter-region backbone links go to the low-latency plane (129);
    everything else stays on the default plane (128).

    A real network would put a small fraction on the low-loss plane (130)
    based on path-loss telemetry. Deferred — synthetic loss data not
    populated yet.
    """
    if link.link_type != "backbone":
        return FLEX_ALGO_DEFAULT
    dev_a = devices_by_hostname.get(link.device_a)
    dev_b = devices_by_hostname.get(link.device_b)
    if dev_a is None or dev_b is None:
        return FLEX_ALGO_DEFAULT
    if dev_a.region == dev_b.region:
        return FLEX_ALGO_DEFAULT
    return FLEX_ALGO_LOW_LATENCY


def _node_sid_for(host_index: int) -> int:
    return NODE_SID_BASE + host_index


def synthesise(
    devices: list[TopoDevice],
    links: list[TopoLink],
    prng: PRNG,
) -> tuple[list[TopoLink], list[SrPolicy]]:
    """Enrich links with latency_ms + flex_algo_id; synthesise SR policies
    on ~20% of inter-region backbone links.

    Returns (enriched_links, sr_policies). The enriched_links list is
    parallel to the input — same length, same order — but with the new
    fields populated. SR policies are returned in lex order by id for
    determinism.
    """
    devices_by_hostname = {d.hostname: d for d in devices}

    # Stable Node-SID assignment: sort hostnames, allocate sequentially.
    sorted_hostnames = sorted(d.hostname for d in devices)
    node_sid_by_host: dict[str, int] = {
        host: _node_sid_for(i) for i, host in enumerate(sorted_hostnames)
    }

    rng = prng.stream("sr.overlay")
    sr_policies: list[SrPolicy] = []
    sr_marked_edges: dict[int, str] = {}  # link_index → sr_policy_id

    # 1. Identify inter-region backbone link indices.
    inter_region_indices: list[int] = []
    for idx, link in enumerate(links):
        if link.link_type != "backbone":
            continue
        dev_a = devices_by_hostname.get(link.device_a)
        dev_b = devices_by_hostname.get(link.device_b)
        if dev_a is None or dev_b is None or dev_a.region == dev_b.region:
            continue
        inter_region_indices.append(idx)

    # 2. Pick a deterministic subset to receive SR policies.
    subset_size = max(1, int(len(inter_region_indices) * SR_POLICY_OVERLAY_FRACTION))
    inter_region_indices.sort()  # already sorted, defensive
    rng.shuffle(inter_region_indices)
    selected = sorted(inter_region_indices[:subset_size])

    # 3. Create one SR policy per selected link.
    binding_sid = BINDING_SID_BASE
    for policy_seq, link_idx in enumerate(selected, start=1):
        link = links[link_idx]
        dev_a = devices_by_hostname[link.device_a]
        dev_b = devices_by_hostname[link.device_b]
        # Headend = lex-first by hostname; endpoint = the other.
        headend, endpoint = sorted((dev_a.hostname, dev_b.hostname))
        site_a_id = devices_by_hostname[headend].site_id
        site_b_id = devices_by_hostname[endpoint].site_id
        policy_id = f"srp-{site_a_id}-{site_b_id}-{policy_seq:03d}"
        sr_policies.append(
            SrPolicy(
                id=policy_id,
                name=f"sr-policy-{site_a_id.lower()}-to-{site_b_id.lower()}",
                type="sr-mpls",
                color=100 + (policy_seq % 50),
                endpoint=endpoint,
                headend=headend,
                binding_sid=binding_sid,
                segments=(
                    (headend, node_sid_by_host[headend]),
                    (endpoint, node_sid_by_host[endpoint]),
                ),
            )
        )
        sr_marked_edges[link_idx] = policy_id
        binding_sid += 1

    # 4. Rebuild the links list with enriched fields. TopoLink is frozen so
    # we construct new instances.
    enriched: list[TopoLink] = []
    for idx, link in enumerate(links):
        enriched.append(
            TopoLink(
                device_a=link.device_a,
                device_b=link.device_b,
                link_type=link.link_type,
                local_interface_a=link.local_interface_a,
                local_interface_b=link.local_interface_b,
                bandwidth_gbps=link.bandwidth_gbps,
                isis_metric=link.isis_metric,
                ospf_cost=link.ospf_cost,
                latency_ms=_compute_link_latency_ms(link, devices_by_hostname),
                sr_policy_id=sr_marked_edges.get(idx),
                flex_algo_id=_assign_flex_algo(link, devices_by_hostname),
                metadata=link.metadata,
            )
        )

    sr_policies.sort(key=lambda p: p.id)
    return enriched, sr_policies


__all__ = [
    "BINDING_SID_BASE",
    "FIBRE_KM_PER_MS",
    "FLEX_ALGO_DEFAULT",
    "FLEX_ALGO_LOW_LATENCY",
    "FLEX_ALGO_LOW_LOSS",
    "INTRA_SITE_LATENCY_MS",
    "NODE_SID_BASE",
    "SR_POLICY_OVERLAY_FRACTION",
    "SrPolicy",
    "synthesise",
]
