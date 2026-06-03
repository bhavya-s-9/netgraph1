"""Shared NetworkX graph loader for Iter 10 algorithms.

Single source of truth for "the topology graph as the path-engine sees
it" — same edge attributes the what-if engine uses (latency_ms,
bandwidth_gbps, isis_metric, sr_policy_id, flex_algo_id,
reliability_3m_pct). Cached briefly so a chain of algorithm calls in
the same agent run doesn't re-pull the whole fleet from Neo4j.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

import networkx as nx

from src.common.logging import logger
from src.twin.algorithms.types import Segment
from src.twin.store import get_store


@dataclass(slots=True)
class _CacheEntry:
    graph: nx.Graph
    expires_at: float
    tenant_id: str


# Per-process, short-lived (60s) cache. Agent runs typically issue 3-5
# algorithm calls in tight sequence; 60s avoids a per-call full pull
# without keeping the graph stale across long-lived sessions.
_CACHE_TTL_SEC: float = 60.0
_CACHE: dict[str, _CacheEntry] = {}


async def load_graph(
    *,
    tenant_id: str | None = None,
    use_cache: bool = True,
) -> nx.Graph:
    """Load the full tenant-scoped topology as an undirected NetworkX graph.

    Node attrs: hostname, role, site, region, oper_status.
    Edge attrs: link_type, bandwidth_gbps, isis_metric, latency_ms,
                oper_status, utilization_pct, reliability_3m_pct,
                sr_policy_id, flex_algo_id.
    """
    from src.common.config import settings
    tid = tenant_id or settings.default_tenant_id

    now = time.time()
    if use_cache:
        cached = _CACHE.get(tid)
        if cached is not None and cached.expires_at > now:
            return cached.graph

    store = get_store()
    graph: nx.Graph = nx.Graph()

    devices = await store.list_devices(tenant_id=tid, limit=10_000)
    for d in devices:
        host = str(d.get("hostname"))
        graph.add_node(
            host,
            hostname=host,
            role=str(d.get("role") or ""),
            site=str(d.get("site") or ""),
            region=str(d.get("region") or ""),
            oper_status=str(d.get("oper_status") or "UP"),
        )

    # Aggregate links — replaces the per-device fan-out of the what-if
    # engine. Iter 10 backlog landed this endpoint earlier today.
    edges = await store.list_all_links(limit=20_000, tenant_id=tid)
    for link in edges:
        a = str(link.get("device_a") or link.get("a") or "")
        b = str(link.get("device_b") or link.get("b") or "")
        if not a or not b or a == b:
            continue
        if a not in graph.nodes or b not in graph.nodes:
            continue
        lat_raw = link.get("latency_ms")
        rel_raw = link.get("reliability_3m_pct")
        graph.add_edge(
            a, b,
            link_type=str(link.get("link_type") or ""),
            bandwidth_gbps=float(link.get("bandwidth_gbps") or 0.0),
            isis_metric=int(link.get("isis_metric") or 100),
            ospf_cost=int(link.get("ospf_cost") or 100),
            latency_ms=float(lat_raw) if lat_raw is not None else None,
            oper_status=str(link.get("oper_status") or "UP"),
            utilization_pct=float(link.get("utilization_pct") or 0.0),
            reliability_3m_pct=float(rel_raw) if rel_raw is not None else None,
            sr_policy_id=(
                str(link["sr_policy_id"]) if link.get("sr_policy_id") else None
            ),
            flex_algo_id=int(link.get("flex_algo_id") or 128),
        )

    logger.bind(process="twin").debug(
        "algorithm graph loaded",
        devices=len(graph.nodes), links=len(graph.edges),
    )
    _CACHE[tid] = _CacheEntry(
        graph=graph, expires_at=now + _CACHE_TTL_SEC, tenant_id=tid,
    )
    return graph


def reset_cache() -> None:
    """Drop the cache — call from /admin/reset paths + tests."""
    _CACHE.clear()


def edge_to_segment(graph: nx.Graph, a: str, b: str) -> Segment:
    """Build a Segment dataclass from a graph edge."""
    edge = graph.edges[a, b]
    return Segment(
        a=a, b=b,
        link_type=str(edge.get("link_type") or ""),
        bandwidth_gbps=float(edge.get("bandwidth_gbps") or 0.0),
        isis_metric=int(edge.get("isis_metric") or 100),
        latency_ms=edge.get("latency_ms"),
        oper_status=str(edge.get("oper_status") or "UP"),
        utilization_pct=float(edge.get("utilization_pct") or 0.0),
        reliability_3m_pct=edge.get("reliability_3m_pct"),
        sr_policy_id=edge.get("sr_policy_id"),
        flex_algo_id=int(edge.get("flex_algo_id") or 128),
    )


def filter_graph_for_routing_mode(
    graph: nx.Graph,
    routing_mode: str,
    flex_algo_id: int = 128,
) -> nx.Graph:
    """Return a subgraph view restricted to edges matching the routing mode.

    - `isis` → all edges (no filter)
    - `sr_policy` → only edges with `sr_policy_id` set
    - `flex_algo` → only edges on the requested plane
    """
    if routing_mode == "isis":
        return graph
    if routing_mode == "sr_policy":
        def _ok(u: str, v: str) -> bool:
            return graph.edges[u, v].get("sr_policy_id") is not None
        return nx.subgraph_view(graph, filter_edge=_ok)
    if routing_mode == "flex_algo":
        def _ok_fa(u: str, v: str) -> bool:
            return int(graph.edges[u, v].get("flex_algo_id") or 128) == flex_algo_id
        return nx.subgraph_view(graph, filter_edge=_ok_fa)
    raise ValueError(f"unknown routing_mode: {routing_mode!r}")


__all__ = [
    "edge_to_segment",
    "filter_graph_for_routing_mode",
    "load_graph",
    "reset_cache",
]
