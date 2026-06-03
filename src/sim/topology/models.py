"""Lightweight topology dataclasses used during generation.

These are pre-state records — IDs, vendor, role, location, link endpoints.
Runtime device state (counters, BGP neighbours, active fault, etc.) lives in
`src/sim/device_registry.py` (Iter 1.7). Two layers because the topology
generator must stay pure / deterministic / fast, while the registry mutates
during simulation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from src.sim.topology.roles import Role, VendorId

LinkType = Literal[
    "backbone",      # P↔P inter-site
    "optical",       # ROADM ring within site
    "metro",         # PE↔P uplink, or CE↔PE customer-facing
    "ibgp_rr",       # RR↔P client uplink
    "aggregation",   # AGG_SW↔PE
    "service",       # CPE↔Service edge
    "5g_n3",         # UPF↔UPF / SMF
    "5g_n4",         # SMF↔UPF (PFCP)
    "5g_n11",        # AMF↔SMF
    "5g_n14",        # AMF↔AMF inter-site handover
    "5g_n22",        # AMF↔NSSF
    "5g_nrf",        # All NFs ↔ NRF
    "dcfabric",      # LEAF↔SPINE
    "sdwan_overlay", # SDWAN_EDGE ↔ SDWAN_HUB
    "fw_attach",     # FW_VNF ↔ PE / AGG_SW (perimeter attach)
]


@dataclass(frozen=True, slots=True)
class TopoDevice:
    """One device record produced by the topology builder."""

    hostname: str
    site_id: str
    region: str
    vendor: VendorId
    role: Role
    os_version: str
    tier: str           # "1", "2", "5g_core", "branch"
    seq_in_site: int    # 01, 02, ... within (site, role)


@dataclass(frozen=True, slots=True)
class TopoLink:
    """One bidirectional connection.

    Canonicalised so `(device_a, device_b)` is sorted lexicographically; this
    gives a stable representation for hashing + dedup + Neo4j writes.

    SR/FlexAlgo + latency fields added 2026-06-01 (Decision 2 retrofit):
    - `latency_ms` — one-way propagation latency (great-circle / 200 km·ms⁻¹).
       Defaults to None for non-geographic link types (intra-site optical,
       5G N-interfaces, dcfabric, etc.) where geographic distance is zero
       or meaningless.
    - `sr_policy_id` — nullable; populated when this edge is selected as a
       segment by an SR_POLICY synthesised during build.
    - `flex_algo_id` — per RFC 9350 §6 user-defined range (128-255). 128=default,
       129=low-latency plane, 130=low-loss plane.
    """

    device_a: str
    device_b: str
    link_type: LinkType
    local_interface_a: str
    local_interface_b: str
    bandwidth_gbps: float
    isis_metric: int
    ospf_cost: int
    latency_ms: float | None = None
    sr_policy_id: str | None = None
    flex_algo_id: int = 128
    metadata: dict[str, object] = field(default_factory=dict)

    @classmethod
    def make(
        cls,
        *,
        a: str,
        b: str,
        link_type: LinkType,
        iface_a: str,
        iface_b: str,
        bandwidth_gbps: float,
        isis_metric: int,
        ospf_cost: int | None = None,
        latency_ms: float | None = None,
        sr_policy_id: str | None = None,
        flex_algo_id: int = 128,
        metadata: dict[str, object] | None = None,
    ) -> TopoLink:
        """Build a TopoLink with canonical endpoint ordering."""
        if a < b:
            return cls(
                device_a=a,
                device_b=b,
                link_type=link_type,
                local_interface_a=iface_a,
                local_interface_b=iface_b,
                bandwidth_gbps=bandwidth_gbps,
                isis_metric=isis_metric,
                ospf_cost=ospf_cost if ospf_cost is not None else isis_metric,
                latency_ms=latency_ms,
                sr_policy_id=sr_policy_id,
                flex_algo_id=flex_algo_id,
                metadata=metadata or {},
            )
        return cls(
            device_a=b,
            device_b=a,
            link_type=link_type,
            local_interface_a=iface_b,
            local_interface_b=iface_a,
            bandwidth_gbps=bandwidth_gbps,
            isis_metric=isis_metric,
            ospf_cost=ospf_cost if ospf_cost is not None else isis_metric,
            latency_ms=latency_ms,
            sr_policy_id=sr_policy_id,
            flex_algo_id=flex_algo_id,
            metadata=metadata or {},
        )

    @property
    def endpoints(self) -> tuple[str, str]:
        return (self.device_a, self.device_b)


__all__ = ["LinkType", "TopoDevice", "TopoLink"]
