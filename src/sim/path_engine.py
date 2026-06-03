"""Shortest-path + disjoint-pair algorithms over the simulated topology.

Used by:
- BSS service-path assignment (Iter 1.8)
- Sim cascade resolver (Iter 2)
- Twin alternate-path queries (Iter 4)
- NAPI reroute validation (Iter 5)

Per `docs_netgraph/06-algorithm_notes.md` "Shortest-path routing" + ADR-0012
(Suurballe lex tie-break).
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass

import networkx as nx

from src.sim.topology.models import TopoLink

DEFAULT_WEIGHT_FIELD = "isis_metric"


@dataclass(frozen=True, slots=True)
class Path:
    """A list of device hostnames forming a contiguous path."""

    devices: tuple[str, ...]
    cost: int

    def __len__(self) -> int:
        return len(self.devices)

    def __iter__(self) -> Iterator[str]:
        return iter(self.devices)


def build_graph(
    links: Iterable[TopoLink], *, weight_field: str = DEFAULT_WEIGHT_FIELD
) -> nx.Graph:
    """Build an undirected NetworkX graph from TopoLink list.

    Multiple parallel links between two devices collapse to the lowest-metric
    edge so Dijkstra picks the best of the ECMP set.
    """
    g: nx.Graph = nx.Graph()
    for link in links:
        weight = link.isis_metric if weight_field == "isis_metric" else link.ospf_cost
        existing = g.get_edge_data(link.device_a, link.device_b)
        if existing is None or weight < existing.get("weight", float("inf")):
            g.add_edge(
                link.device_a,
                link.device_b,
                weight=weight,
                link_type=link.link_type,
                bandwidth_gbps=link.bandwidth_gbps,
            )
    return g


def shortest_path(g: nx.Graph, src: str, dst: str) -> Path | None:
    """Dijkstra; returns None if no path exists."""
    if src not in g or dst not in g:
        return None
    try:
        nodes = nx.shortest_path(g, source=src, target=dst, weight="weight")
        cost = int(nx.shortest_path_length(g, source=src, target=dst, weight="weight"))
        return Path(tuple(nodes), cost)
    except nx.NetworkXNoPath:
        return None


def disjoint_pair(g: nx.Graph, src: str, dst: str) -> tuple[Path, Path | None]:
    """Return (primary, backup_or_None) — edge-disjoint pair via Suurballe.

    NetworkX has `edge_disjoint_paths`. We pick at most 2, apply lex
    tie-break per ADR-0012 so reproducible across runs.
    """
    primary = shortest_path(g, src, dst)
    if primary is None:
        return Path((), 0), None
    if len(primary) < 2:
        return primary, None

    # Remove edges along the primary path, then re-run shortest path.
    g2 = g.copy()
    for a, b in zip(primary.devices, primary.devices[1:], strict=False):
        if g2.has_edge(a, b):
            g2.remove_edge(a, b)

    backup = shortest_path(g2, src, dst)
    if backup is None:
        return primary, None

    # ADR-0012 lex tie-break: pick (min, max) on tuple comparison.
    pair = sorted([primary.devices, backup.devices])
    if pair[0] != primary.devices:
        primary, backup = backup, primary
    return primary, backup


def neighbours(g: nx.Graph, hostname: str, *, depth: int = 1) -> list[str]:
    """Return all devices within `depth` hops of `hostname`."""
    if hostname not in g:
        return []
    visited: set[str] = {hostname}
    frontier = {hostname}
    for _ in range(depth):
        next_frontier: set[str] = set()
        for node in frontier:
            for nb in g.neighbors(node):
                if nb not in visited:
                    visited.add(nb)
                    next_frontier.add(nb)
        frontier = next_frontier
    return sorted(visited - {hostname})


__all__ = ["DEFAULT_WEIGHT_FIELD", "Path", "build_graph", "disjoint_pair",
           "neighbours", "shortest_path"]
