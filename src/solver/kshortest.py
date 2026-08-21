"""k-shortest paths — Yen + feasibility + latency-bounded variants.

Round-5 calls out two ways the naive Yen output goes wrong:

1. **k-shortest-feasible**: a 10 Gbps "shortest" path that traverses a 1 Gbps
   leg cannot carry the demand. We filter the graph by minimum capacity per
   demand *before* running Yen.

2. **Latency-bounded k-shortest**: agents asking "give me k cheap paths
   under 40 ms" don't want post-filtering of k=5 cheap ones (likely 0 or 1
   pass); they want Yen to keep producing until k paths under the ceiling
   are found.

Edge metric: by default `isis_metric` (matches the data plane's actual
forwarding cost). Callers can override (e.g., latency-weighted).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import networkx as nx

EdgeWeight = Literal["isis_metric", "latency_ms"]
DEFAULT_WEIGHT: EdgeWeight = "isis_metric"

# Audit gap #1: by default, restrict path search to data_plane edges.
# Control-plane edges (ibgp_rr, twamp_probe, fw_attach, ddos_scrub_attach)
# don't actually carry production traffic. Without this filter Yen happily
# routes through them because the builder marked their isis_metric as 0
# (free), making every "shortest path" a control-plane mirage.
DEFAULT_LINK_ROLES: frozenset[str] = frozenset({"data_plane"})


@dataclass(frozen=True, slots=True)
class PathSegment:
    u: str
    v: str
    link_id: str                       # representative (cheapest) parallel edge's link_id
    capacity_gbps: float                # AGGREGATE across all parallel edges between u and v
    latency_ms: float
    isis_metric: int
    carrier_id: str | None
    cable_system_id: str | None
    srlgs: frozenset[str]               # union of all parallel edges' SRLGs at this hop
    parallel_link_ids: tuple[str, ...] = ()  # all parallel link_ids between u and v


@dataclass(frozen=True, slots=True)
class Path:
    nodes: tuple[str, ...]
    segments: tuple[PathSegment, ...]

    @property
    def total_latency_ms(self) -> float:
        return sum(s.latency_ms for s in self.segments)

    @property
    def total_metric(self) -> int:
        return sum(s.isis_metric for s in self.segments)

    @property
    def bottleneck_gbps(self) -> float:
        """Min over hops of aggregated parallel-edge capacity.

        Audit gap #2: when two 10G fibres run side-by-side between routers,
        the hop carries 20G aggregate. Picking only one parallel edge's
        capacity under-counted sellable bandwidth.

        Audit 2.4: empty `segments` returns +inf, not 0.0. A 0.0 default
        was misread downstream as "no capacity → infeasible", flagging
        real-capacity paths as broken. +inf means "no signal" — feasibility
        callers treat unknown as not-blocking; an empty Path is rejected
        upstream via `is_valid` (audit 2.3).
        """
        return min((s.capacity_gbps for s in self.segments), default=float("inf"))

    @property
    def is_valid(self) -> bool:
        """True iff every hop in `nodes` produced a segment. `_materialise_path`
        skips hops whose edges were all filtered out by `link_roles`; that
        silently shortens the path. Callers MUST gate on `is_valid` before
        trusting bottleneck / latency / total_metric (audit 2.3)."""
        if not self.segments:
            return False
        return len(self.segments) == max(0, len(self.nodes) - 1)

    @property
    def srlg_union(self) -> frozenset[str]:
        out: set[str] = set()
        for s in self.segments:
            out |= s.srlgs
        return frozenset(out)


def _materialise_path(
    g: nx.MultiGraph,
    nodes: list[str],
    weight: str,
    link_roles: frozenset[str] = DEFAULT_LINK_ROLES,
) -> Path:
    """Walk node sequence; aggregate capacity across parallel edges per hop.

    The representative edge (for link_id, latency, metric) is the min-`weight`
    parallel edge in the allowed link_roles; capacity is summed; SRLGs unioned.
    """
    segs: list[PathSegment] = []
    for i in range(len(nodes) - 1):
        u, v = nodes[i], nodes[i + 1]
        parallel = [
            (k, a) for k, a in g[u][v].items()
            if a.get("link_role") in link_roles
        ]
        if not parallel:
            # Audit 2.3: every hop must contribute a segment. A hop with
            # no qualifying edges means the link_roles filter excluded all
            # of them — the path is NOT walkable under this filter. Return
            # an EMPTY-segments Path so `is_valid` is False; callers gate
            # on that before trusting bottleneck / latency / metric.
            return Path(nodes=tuple(nodes), segments=())
        # Representative: min-weight parallel edge.
        rep_key, rep_attrs = min(parallel, key=lambda kv: kv[1].get(weight, 1))
        aggregate_capacity = sum(
            float(attrs.get("capacity_gbps", 0.0)) for _, attrs in parallel
        )
        srlg_union: set[str] = set()
        link_ids: list[str] = []
        for _, attrs in parallel:
            srlg_union |= set(attrs.get("srlgs", frozenset()))
            lid = attrs.get("link_id")
            if lid:
                link_ids.append(str(lid))
        segs.append(
            PathSegment(
                u=u,
                v=v,
                link_id=str(rep_attrs.get("link_id", "")),
                capacity_gbps=aggregate_capacity,
                latency_ms=float(rep_attrs.get("latency_ms", 0.0)),
                isis_metric=int(rep_attrs.get("isis_metric", 1)),
                carrier_id=rep_attrs.get("carrier_id"),
                cable_system_id=rep_attrs.get("cable_system_id"),
                srlgs=frozenset(srlg_union),
                parallel_link_ids=tuple(link_ids),
            )
        )
    return Path(nodes=tuple(nodes), segments=tuple(segs))


def _to_simple_for_yen(
    g: nx.MultiGraph,
    weight: str,
    link_roles: frozenset[str] = DEFAULT_LINK_ROLES,
    *,
    forbidden_carriers: frozenset[str] = frozenset(),
) -> nx.DiGraph:
    """Yen's needs a digraph with one edge per (u, v). Project MultiGraph by
    taking the min-weight parallel edge in each direction restricted to
    `link_roles` and excluding `forbidden_carriers`. The materialised Path
    object resolves which actual edge to use.
    """
    h: nx.DiGraph = nx.DiGraph()
    h.add_nodes_from(g.nodes())
    for u, v, attrs in g.edges(data=True):
        if attrs.get("link_role") not in link_roles:
            continue
        if forbidden_carriers and attrs.get("carrier_id") in forbidden_carriers:
            continue
        # Audit gap #1: edges with isis_metric=0 (control-plane mislabel) should
        # not become preferred. Treat 0 as 1 for path-cost ranking.
        w = attrs.get(weight, 1)
        if isinstance(w, int | float) and w <= 0:
            w = 1
        for src, dst in ((u, v), (v, u)):
            cur = h.get_edge_data(src, dst)
            if cur is None or w < cur["w"]:
                h.add_edge(src, dst, w=w)
    return h


def yen_k_shortest(
    g: nx.MultiGraph,
    src: str,
    dst: str,
    *,
    k: int = 5,
    weight: EdgeWeight = DEFAULT_WEIGHT,
    link_roles: frozenset[str] = DEFAULT_LINK_ROLES,
    forbidden_carriers: frozenset[str] = frozenset(),
) -> list[Path]:
    if src not in g or dst not in g:
        return []
    h = _to_simple_for_yen(
        g, weight, link_roles, forbidden_carriers=forbidden_carriers
    )
    if src not in h or dst not in h:
        return []
    try:
        gen = nx.shortest_simple_paths(h, src, dst, weight="w")
        out: list[Path] = []
        for node_seq in gen:
            p = _materialise_path(g, node_seq, weight, link_roles)
            # Audit 2.3: skip paths whose materialisation dropped a hop.
            if not p.is_valid:
                continue
            out.append(p)
            if len(out) >= k:
                break
        return out
    except (nx.NetworkXNoPath, nx.NodeNotFound):
        return []


def _filter_by_capacity(
    g: nx.MultiGraph,
    demand_gbps: float,
    *,
    link_roles: frozenset[str] = DEFAULT_LINK_ROLES,
) -> nx.MultiGraph:
    """Keep only edges in `link_roles` AND with capacity ≥ demand.

    Note: when parallel edges sum to ≥ demand the hop is feasible even if
    each individual edge is too small. We allow that — the resulting Path's
    `bottleneck_gbps` uses the aggregate per hop (audit #2 fix).
    """
    h: nx.MultiGraph = nx.MultiGraph()
    h.add_nodes_from(g.nodes(data=True))
    # Track aggregate capacity per (u, v) within link_roles.
    aggregate: dict[tuple[str, str], float] = {}
    edges_keep: list[tuple[str, str, int, dict]] = []
    for u, v, key, attrs in g.edges(keys=True, data=True):
        if attrs.get("link_role") not in link_roles:
            continue
        edges_keep.append((u, v, key, attrs))
        a_b = (min(u, v), max(u, v))
        aggregate[a_b] = aggregate.get(a_b, 0.0) + float(attrs.get("capacity_gbps", 0.0))
    for u, v, key, attrs in edges_keep:
        a_b = (min(u, v), max(u, v))
        if aggregate.get(a_b, 0.0) >= demand_gbps:
            h.add_edge(u, v, key=key, **attrs)
    return h


def k_shortest_feasible(
    g: nx.MultiGraph,
    src: str,
    dst: str,
    *,
    k: int = 5,
    demand_gbps: float,
    weight: EdgeWeight = DEFAULT_WEIGHT,
    link_roles: frozenset[str] = DEFAULT_LINK_ROLES,
    forbidden_carriers: frozenset[str] = frozenset(),
) -> list[Path]:
    """Yen's but every hop's aggregated parallel-edge capacity ≥ demand."""
    filtered = _filter_by_capacity(g, demand_gbps, link_roles=link_roles)
    return yen_k_shortest(
        filtered, src, dst, k=k, weight=weight,
        link_roles=link_roles, forbidden_carriers=forbidden_carriers,
    )


def latency_bounded_k_shortest(
    g: nx.MultiGraph,
    src: str,
    dst: str,
    *,
    k: int = 5,
    max_latency_ms: float,
    weight: EdgeWeight = DEFAULT_WEIGHT,
    min_capacity_gbps: float = 0.0,
    link_roles: frozenset[str] = DEFAULT_LINK_ROLES,
    forbidden_carriers: frozenset[str] = frozenset(),
) -> list[Path]:
    """Iterate Yen output until k paths under `max_latency_ms` collected.

    Audit gap #2: `min_capacity_gbps` filters by hop-aggregated capacity
    BEFORE running Yen, so callers can express "k cheap paths under 40 ms
    AND ≥ 10 Gbps." Without this, latency-bounded candidates could include
    legs below the requested capacity and CP-SAT would wrongly call
    feasibility.
    """
    if src not in g or dst not in g:
        return []
    pre_filtered = (
        _filter_by_capacity(g, min_capacity_gbps, link_roles=link_roles)
        if min_capacity_gbps > 0
        else g
    )
    h = _to_simple_for_yen(
        pre_filtered, weight, link_roles, forbidden_carriers=forbidden_carriers
    )
    if src not in h or dst not in h:
        return []
    try:
        gen = nx.shortest_simple_paths(h, src, dst, weight="w")
    except (nx.NetworkXNoPath, nx.NodeNotFound):
        return []
    out: list[Path] = []
    cap = k * 50
    for i, node_seq in enumerate(gen):
        if i >= cap:
            break
        candidate = _materialise_path(pre_filtered, node_seq, weight, link_roles)
        # Audit 2.3: ignore paths with missing hops; their latency budget
        # cannot be evaluated correctly.
        if not candidate.is_valid:
            continue
        if candidate.total_latency_ms <= max_latency_ms:
            out.append(candidate)
            if len(out) >= k:
                break
    return out
