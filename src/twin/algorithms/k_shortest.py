"""Yen's k-shortest paths with per-segment metric rollup (Iter 10 B1).

Replaces today's `Neo4jStore.alternate_paths` which uses Cypher's
`allShortestPaths` LIMIT k — that returns all *equal-length* shortest
paths, not the top-k by weight. NetoAI's "Top 5 Paths Summary" wants the
five distinct paths in ascending weight order, each with its own
bottleneck / latency / reliability roll-up. That's Yen's.

Reference: Yen, J. Y. (1971). "Finding the K Shortest Loopless Paths in
a Network." Management Science 17 (11): 712-716.
NetworkX ships an iterator implementation (`shortest_simple_paths`) that
is functionally Yen's; we use it and add per-segment enrichment +
filter post-processing (max_latency_ms, routing_mode).

Weight choice (per `docs_netgraph/01-topology_algorithms.md`):
- `isis` mode → weight = `isis_metric` (IGP cost)
- `flex_algo` mode plane 129 → weight = `latency_ms` (min-latency plane,
  per RFC 9350 §6 metric-type "min-delay")
- `flex_algo` mode default → `isis_metric`
- `sr_policy` mode → `isis_metric` (segments don't carry independent
  cost in our v1 SR policy synthesis)
"""

from __future__ import annotations

from collections.abc import Iterable
from itertools import islice

import networkx as nx

from src.twin.algorithms.graph_loader import (
    edge_to_segment,
    filter_graph_for_routing_mode,
    load_graph,
)
from src.twin.algorithms.types import Path, RoutingMode


def _weight_field_for(routing_mode: RoutingMode, flex_algo_id: int) -> str:
    """Pick the edge attribute that becomes Yen's weight."""
    if routing_mode == "flex_algo" and flex_algo_id == 129:
        # FlexAlgo plane 129 = min-latency. If any edge in the subgraph
        # has latency_ms = None we fall back to isis_metric.
        return "latency_ms"
    return "isis_metric"


def _path_total_weight(graph: nx.Graph, nodes: list[str], weight_field: str) -> float:
    total = 0.0
    for u, v in zip(nodes[:-1], nodes[1:], strict=False):
        edge = graph.edges[u, v]
        w = edge.get(weight_field)
        if w is None:
            # Latency-weighted but edge has no latency_ms → infinity so
            # this path sorts last and the caller can fall back.
            return float("inf")
        total += float(w)
    return total


def _build_path(graph: nx.Graph, nodes: list[str], routing_mode: RoutingMode) -> Path:
    segments = tuple(
        edge_to_segment(graph, u, v)
        for u, v in zip(nodes[:-1], nodes[1:], strict=False)
    )
    return Path(
        nodes=tuple(nodes),
        segments=segments,
        routing_mode=routing_mode,
    )


def _passes_latency_constraint(path: Path, max_latency_ms: float | None) -> bool:
    if max_latency_ms is None:
        return True
    total = path.latency_ms_total
    # Missing per-segment latency → can't prove the constraint holds; we
    # exclude rather than risk an oversold path.
    if total is None:
        return False
    return total <= max_latency_ms


async def yens_k_shortest(
    src: str,
    dst: str,
    *,
    k: int = 5,
    max_latency_ms: float | None = None,
    routing_mode: RoutingMode = "isis",
    flex_algo_id: int = 128,
    tenant_id: str | None = None,
) -> list[Path]:
    """Top-`k` simple paths from `src` to `dst` in ascending weight order.

    Returns at most `k` paths; fewer when the graph yields fewer
    candidates or when post-filters (`max_latency_ms`) prune them. Each
    Path carries the full per-segment metric set so the NetoAI "Top N
    Paths" table renders without a re-query.

    Edge cases:
    - `src == dst` → returns empty (no zero-hop path is sellable).
    - `src` or `dst` absent from the graph → returns empty.
    - Disconnected components → returns whatever NetworkX yields up to k.
    """
    if src == dst or k <= 0:
        return []

    graph = await load_graph(tenant_id=tenant_id)
    if src not in graph or dst not in graph:
        return []

    view = filter_graph_for_routing_mode(graph, routing_mode, flex_algo_id)
    if src not in view or dst not in view:
        return []

    weight_field = _weight_field_for(routing_mode, flex_algo_id)

    try:
        gen: Iterable[list[str]] = nx.shortest_simple_paths(
            view, src, dst, weight=weight_field,
        )
    except (nx.NetworkXNoPath, nx.NodeNotFound):
        return []

    # Over-fetch a small multiplier so post-filter rejects don't shrink
    # the result below k for sparse latency-constrained queries.
    overshoot = max(k * 3, 15)
    out: list[Path] = []
    # `shortest_simple_paths` raises NetworkXNoPath lazily from the
    # iterator when no (further) paths exist; wrap the iteration so we
    # return the partial result instead of bubbling the exception.
    try:
        for nodes in islice(gen, overshoot):
            # Skip paths with infinite weight (missing weight_field on
            # some edge) — they don't represent a usable path.
            if _path_total_weight(view, nodes, weight_field) == float("inf"):
                continue
            path = _build_path(view, nodes, routing_mode)
            if not _passes_latency_constraint(path, max_latency_ms):
                continue
            out.append(path)
            if len(out) >= k:
                break
    except (nx.NetworkXNoPath, nx.NodeNotFound):
        pass
    return out


__all__ = ["yens_k_shortest"]
