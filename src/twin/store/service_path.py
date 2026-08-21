"""Service path computation — walks topology data_plane edges.

Phase 0 implementation: shortest path by ISIS metric over data_plane links.
Phase 2 solver will swap to k-shortest + constraint-aware selection.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

import networkx as nx

from src.sim.bss.models import Service
from src.sim.topology.models import Topology


@dataclass(frozen=True, slots=True)
class PathHop:
    device: str
    interface: str


def _build_data_plane_graph(topology: Topology) -> nx.Graph:
    g = nx.Graph()
    for d in topology.devices:
        g.add_node(d.hostname, role=d.role, site_id=d.site_id, vendor=d.vendor)
    for l in topology.links:
        if l.link_role != "data_plane":
            continue
        g.add_edge(
            l.a, l.b,
            link_id=l.link_id,
            link_type=l.link_type,
            a_interface=l.a_interface,
            b_interface=l.b_interface,
            isis_metric=l.isis_metric,
        )
    return g


def _pick_endpoint_device(
    topology: Topology, pop_id: str, service_key: str = "",
) -> str | None:
    """Pick a PE_VPN at the POP, hash-distributed by service_key.

    Phase-0 limitation fix: two services from the same customer at the same POP
    used to land on the same PE (alphabetic-first). We hash by service id so
    services spread across the PEs at a POP — modelling per-service dual-homing
    diversity, not just per-device. Same key always returns the same device, so
    path computation stays deterministic across runs.
    """
    candidates = sorted(
        d.hostname for d in topology.devices
        if d.site_id == pop_id and d.role == "PE_VPN"
    )
    if candidates:
        if not service_key:
            return candidates[0]
        h = hashlib.sha256(service_key.encode("utf-8")).digest()
        idx = int.from_bytes(h[:4], "big") % len(candidates)
        return candidates[idx]
    fallback = sorted(d.hostname for d in topology.devices if d.site_id == pop_id)
    if not fallback:
        return None
    if not service_key:
        return fallback[0]
    h = hashlib.sha256(service_key.encode("utf-8")).digest()
    idx = int.from_bytes(h[:4], "big") % len(fallback)
    return fallback[idx]


def compute_path(topology: Topology, service: Service) -> tuple[tuple[str, str], ...]:
    """Walk shortest-path between service endpoints; return ordered (device, interface) hops."""
    g = _build_data_plane_graph(topology)
    src = _pick_endpoint_device(topology, service.endpoint_a_pop, service.id + "::a")
    dst = _pick_endpoint_device(topology, service.endpoint_b_pop, service.id + "::b")
    if src is None or dst is None or src == dst:
        return ()
    if src not in g or dst not in g:
        return ()
    try:
        node_path: list[str] = nx.shortest_path(
            g, source=src, target=dst, weight="isis_metric",
        )
    except nx.NetworkXNoPath:
        return ()
    hops: list[tuple[str, str]] = []
    for i, node in enumerate(node_path):
        if i == 0:
            edge = g.get_edge_data(node, node_path[i + 1])
            iface = edge["a_interface"] if edge.get("a_interface") else ""
        elif i == len(node_path) - 1:
            edge = g.get_edge_data(node_path[i - 1], node)
            iface = edge["b_interface"] if edge.get("b_interface") else ""
        else:
            edge_in = g.get_edge_data(node_path[i - 1], node)
            iface = edge_in["b_interface"] if edge_in.get("b_interface") else ""
        hops.append((node, iface))
    return tuple(hops)


def _branch_local_loop_link_id(
    topology: Topology, customer_id: str, pop_id: str,
) -> str:
    """Find a topology local_loop link for one of this customer's branches at pop_id.

    Bridges path_segments (BSS carrier metadata) with service_path (real topology):
    if customer has BRANCH_CEs homing to pop_id, returns the link_id of one of
    their local_loop links. Empty string if no branch found.
    """
    branch_prefix = f"BRANCH-{customer_id}-"
    branch_hosts: set[str] = {
        d.hostname for d in topology.devices
        if d.role == "BRANCH_CE"
        and d.homes_to_pop == pop_id
        and d.site_id.startswith(branch_prefix)
    }
    if not branch_hosts:
        return ""
    candidates: list[str] = []
    for l in topology.links:
        if l.link_type != "local_loop":
            continue
        if l.a in branch_hosts or l.b in branch_hosts:
            candidates.append(l.link_id)
    if not candidates:
        return ""
    return sorted(candidates)[0]


def _cross_link_path_segments(service: Service, topology: Topology) -> Service:
    """Stamp topology_link_id onto local_loop_a/b path_segments when matchable.

    Closes the parallel-representation gap noted in critique: the BSS
    `path_segments` and the topology `local_loop` links lived as two separate
    views. Now they're joined by link_id where a branch CE exists for the
    customer at the endpoint POP.
    """
    if not service.path_segments:
        return service
    from dataclasses import replace
    updated: list = []
    changed = False
    for seg in service.path_segments:
        if seg.kind == "local_loop_a":
            link_id = _branch_local_loop_link_id(topology, service.customer_id, service.endpoint_a_pop)
            if link_id and not seg.topology_link_id:
                updated.append(replace(seg, topology_link_id=link_id))
                changed = True
                continue
        elif seg.kind == "local_loop_b":
            link_id = _branch_local_loop_link_id(topology, service.customer_id, service.endpoint_b_pop)
            if link_id and not seg.topology_link_id:
                updated.append(replace(seg, topology_link_id=link_id))
                changed = True
                continue
        updated.append(seg)
    if not changed:
        return service
    return replace(service, path_segments=tuple(updated))


def resolve_all_service_paths(
    topology: Topology, services: list[Service],
) -> list[Service]:
    """Return services with `service_path` populated. Pure function — returns new list.

    Also cross-links `path_segments[*].topology_link_id` to the matching
    branch local-loop link in topology where applicable.
    """
    cached_graph = _build_data_plane_graph(topology)
    out: list[Service] = []
    for s in services:
        # Cross-reference BSS path segments to topology branch local-loop links.
        s = _cross_link_path_segments(s, topology)
        src = _pick_endpoint_device(topology, s.endpoint_a_pop, s.id + "::a")
        dst = _pick_endpoint_device(topology, s.endpoint_b_pop, s.id + "::b")
        if src is None or dst is None or src == dst or src not in cached_graph or dst not in cached_graph:
            out.append(s)
            continue
        try:
            node_path = nx.shortest_path(cached_graph, source=src, target=dst, weight="isis_metric")
        except nx.NetworkXNoPath:
            out.append(s)
            continue
        hops: list[tuple[str, str]] = []
        for i, node in enumerate(node_path):
            if i < len(node_path) - 1:
                edge = cached_graph.get_edge_data(node, node_path[i + 1])
                iface = edge.get("a_interface", "")
            else:
                edge = cached_graph.get_edge_data(node_path[i - 1], node)
                iface = edge.get("b_interface", "")
            hops.append((node, iface))
        # Re-create the service with path populated.
        from dataclasses import replace
        out.append(replace(s, service_path=tuple(hops)))
    return out


__all__ = ["PathHop", "compute_path", "resolve_all_service_paths"]
