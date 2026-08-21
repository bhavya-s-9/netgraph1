"""Max-flow + min-cut over `capacity_gbps`.

Networkx provides Ford-Fulkerson; we wrap with a MultiGraph→DiGraph projection
that aggregates parallel edges (sum of capacities) so a 100G + 100G parallel
pair correctly contributes 200G to the flow.
"""

from __future__ import annotations

from dataclasses import dataclass

import networkx as nx


@dataclass(frozen=True, slots=True)
class MinCutEdge:
    u: str
    v: str
    capacity_gbps: float


@dataclass(frozen=True, slots=True)
class MinCutResult:
    cut_value_gbps: float
    edges: tuple[MinCutEdge, ...]
    partition: tuple[tuple[str, ...], tuple[str, ...]]


def _project_capacity(g: nx.MultiGraph) -> nx.DiGraph:
    h: nx.DiGraph = nx.DiGraph()
    h.add_nodes_from(g.nodes(data=True))
    for u, v, attrs in g.edges(data=True):
        cap = float(attrs.get("capacity_gbps", 0.0))
        for src, dst in ((u, v), (v, u)):
            cur = h.get_edge_data(src, dst)
            if cur is None:
                h.add_edge(src, dst, capacity=cap)
            else:
                h[src][dst]["capacity"] += cap
    return h


def max_flow(g: nx.MultiGraph, src: str, dst: str) -> float:
    if src not in g or dst not in g or src == dst:
        return 0.0
    h = _project_capacity(g)
    try:
        value, _ = nx.maximum_flow(h, src, dst, capacity="capacity")
    except (nx.NetworkXError, nx.NetworkXUnfeasible):
        return 0.0
    return float(value)


def min_cut(g: nx.MultiGraph, src: str, dst: str) -> MinCutResult:
    if src not in g or dst not in g or src == dst:
        return MinCutResult(0.0, (), ((), ()))
    h = _project_capacity(g)
    try:
        cut_value, partition = nx.minimum_cut(h, src, dst, capacity="capacity")
    except (nx.NetworkXError, nx.NetworkXUnfeasible):
        return MinCutResult(0.0, (), ((), ()))
    side_a, side_b = partition
    cutset: list[MinCutEdge] = []
    for u in side_a:
        for v in h.successors(u):
            if v in side_b:
                cutset.append(
                    MinCutEdge(
                        u=u,
                        v=v,
                        capacity_gbps=float(h[u][v].get("capacity", 0.0)),
                    )
                )
    cutset.sort(key=lambda e: -e.capacity_gbps)
    return MinCutResult(
        cut_value_gbps=float(cut_value),
        edges=tuple(cutset),
        partition=(tuple(sorted(side_a)), tuple(sorted(side_b))),
    )
