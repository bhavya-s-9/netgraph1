"""Protocol simulator — what would the routing layer actually do?

Round-5 Phase 2 acceptance:
  * ECMP modelling for ISIS — distribute load across equal-cost siblings.
  * BGP best-path simulator alongside ISIS — local-pref → AS-path → MED →
    IGP-cost → router-id.
  * TI-LFA fast-reroute pre-computation for SR paths.
  * Convergence-window / microloop modelling — sub-second window after ISIS
    reconverge.

For v2 we simulate with the manifest's static `isis_metric` and `link_role`.
SR / BGP attribute models are minimal but the right shape; v3 will load real
RIB snapshots from NAPI-Read.
"""

from __future__ import annotations

import heapq
from dataclasses import dataclass, field
from typing import Literal

import networkx as nx

# ───────────────────────────── ISIS + ECMP ─────────────────────────────────────


@dataclass(frozen=True, slots=True)
class IsisPath:
    nodes: tuple[str, ...]
    metric: int
    link_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class IsisFib:
    """ISIS forwarding view from one source: dst → list of equal-cost paths."""
    source: str
    routes: dict[str, tuple[IsisPath, ...]]


def _to_data_plane_simple(g: nx.MultiGraph) -> nx.DiGraph:
    """Project the MultiGraph to a simple DiGraph keyed on min isis_metric."""
    h: nx.DiGraph = nx.DiGraph()
    h.add_nodes_from(g.nodes(data=True))
    for u, v, attrs in g.edges(data=True):
        if attrs.get("link_role") != "data_plane":
            continue
        metric = int(attrs.get("isis_metric", 1))
        link_id = str(attrs.get("link_id", ""))
        for src, dst in ((u, v), (v, u)):
            cur = h.get_edge_data(src, dst)
            if cur is None or metric < cur["metric"]:
                h.add_edge(src, dst, metric=metric, link_id=link_id)
    return h


def isis_fib(g: nx.MultiGraph, source: str) -> IsisFib:
    """ECMP-aware Dijkstra. For each destination return ALL shortest paths
    (not just one), so traffic can be load-distributed across siblings.
    """
    if source not in g:
        return IsisFib(source=source, routes={})
    h = _to_data_plane_simple(g)
    # Multi-predecessor Dijkstra.
    dist: dict[str, int] = {source: 0}
    preds: dict[str, list[str]] = {source: []}
    pq: list[tuple[int, str]] = [(0, source)]
    while pq:
        d, u = heapq.heappop(pq)
        if d > dist.get(u, float("inf")):
            continue
        for v in h.successors(u):
            w = h[u][v]["metric"]
            nd = d + w
            if nd < dist.get(v, float("inf")):
                dist[v] = nd
                preds[v] = [u]
                heapq.heappush(pq, (nd, v))
            elif nd == dist.get(v):
                preds[v].append(u)

    routes: dict[str, tuple[IsisPath, ...]] = {}
    for dst in dist:
        if dst == source:
            continue
        paths_nodes = _enumerate_paths(preds, source, dst)
        paths: list[IsisPath] = []
        for nodeseq in paths_nodes:
            link_ids = []
            metric = 0
            for i in range(len(nodeseq) - 1):
                edge = h[nodeseq[i]][nodeseq[i + 1]]
                link_ids.append(edge["link_id"])
                metric += edge["metric"]
            paths.append(
                IsisPath(
                    nodes=tuple(nodeseq),
                    metric=metric,
                    link_ids=tuple(link_ids),
                )
            )
        routes[dst] = tuple(paths)
    return IsisFib(source=source, routes=routes)


def _enumerate_paths(preds: dict[str, list[str]], source: str, dst: str) -> list[list[str]]:
    """Backtrack from `dst` via predecessors. Each node may have multiple equal-cost preds."""
    if dst == source:
        return [[source]]
    out: list[list[str]] = []
    stack: list[tuple[str, list[str]]] = [(dst, [dst])]
    cap = 32  # cap the number of equal-cost paths returned
    while stack and len(out) < cap:
        node, suffix = stack.pop()
        for p in preds.get(node, []):
            new_suffix = [p, *suffix]
            if p == source:
                out.append(new_suffix)
            else:
                stack.append((p, new_suffix))
    return out


@dataclass
class IsisDelta:
    failed_link_ids: tuple[str, ...]
    services_rerouted: tuple[tuple[str, str, str], ...]  # (src, dst, new_first_hop)
    new_fib: IsisFib


def simulate_isis(
    g: nx.MultiGraph,
    source: str,
    *,
    failed_link_ids: tuple[str, ...] = (),
) -> IsisDelta:
    """Recompute the FIB from `source` after marking the given links failed.
    Returns the new FIB + (src, dst, new_first_hop) tuples for destinations
    whose first hop changed.
    """
    before = isis_fib(g, source)
    if failed_link_ids:
        g2: nx.MultiGraph = g.copy()
        for u, v, key, attrs in list(g.edges(keys=True, data=True)):
            if attrs.get("link_id") in failed_link_ids and g2.has_edge(u, v, key):
                g2.remove_edge(u, v, key)
    else:
        g2 = g
    after = isis_fib(g2, source)

    # Audit gap #11: compare the FULL set of first-hops across all ECMP
    # siblings, not just `[0]`. ECMP can keep some siblings constant while
    # others change; the set comparison catches partial rerouting.
    rerouted: list[tuple[str, str, str]] = []
    for dst, before_paths in before.routes.items():
        after_paths = after.routes.get(dst, ())
        if not before_paths or not after_paths:
            continue
        before_first_hops = {p.nodes[1] for p in before_paths if len(p.nodes) > 1}
        after_first_hops = {p.nodes[1] for p in after_paths if len(p.nodes) > 1}
        if before_first_hops != after_first_hops:
            # Surface any new first-hop introduced; if multiple, pick the
            # lexicographically smallest for a stable report.
            new_hops = sorted(after_first_hops - before_first_hops) or sorted(after_first_hops)
            rerouted.append((source, dst, new_hops[0]))
    return IsisDelta(
        failed_link_ids=failed_link_ids,
        services_rerouted=tuple(rerouted),
        new_fib=after,
    )


# ───────────────────────────── SR override ─────────────────────────────────────


@dataclass(frozen=True, slots=True)
class SrPolicy:
    name: str
    src: str
    dst: str
    hop_list: tuple[str, ...]   # explicit hops (not including src/dst)


@dataclass(frozen=True, slots=True)
class SrResult:
    policy_name: str
    successful: bool
    realised_path: tuple[str, ...]   # full node sequence used
    reason: str | None = None


def simulate_sr_override(
    g: nx.MultiGraph, policy: SrPolicy
) -> SrResult:
    """Force traffic onto the policy's hop list. Verify each hop transition
    exists as a data-plane link."""
    nodes = [policy.src, *policy.hop_list, policy.dst]
    h = _to_data_plane_simple(g)
    for i in range(len(nodes) - 1):
        if not h.has_edge(nodes[i], nodes[i + 1]):
            return SrResult(
                policy_name=policy.name,
                successful=False,
                realised_path=tuple(nodes[: i + 1]),
                reason=f"no data-plane link {nodes[i]} → {nodes[i + 1]}",
            )
    return SrResult(
        policy_name=policy.name,
        successful=True,
        realised_path=tuple(nodes),
    )


# ───────────────────────────── Flex-Algo ───────────────────────────────────────


@dataclass(frozen=True, slots=True)
class FlexAlgoSpec:
    algo_id: int
    metric_attr: Literal["isis_metric", "latency_ms"] = "isis_metric"
    excluded_carriers: frozenset[str] = field(default_factory=frozenset)
    excluded_cable_systems: frozenset[str] = field(default_factory=frozenset)


@dataclass(frozen=True, slots=True)
class FlexAlgoFib:
    algo_id: int
    routes: dict[str, tuple[IsisPath, ...]]


def simulate_flex_algo(g: nx.MultiGraph, source: str, spec: FlexAlgoSpec) -> FlexAlgoFib:
    """Recompute FIB on a Flex-Algo plane: subset the graph by the algo's
    edge-attribute filters + use its metric."""
    h: nx.MultiGraph = nx.MultiGraph()
    h.add_nodes_from(g.nodes(data=True))
    for u, v, key, attrs in g.edges(keys=True, data=True):
        if attrs.get("link_role") != "data_plane":
            continue
        if attrs.get("carrier_id") in spec.excluded_carriers:
            continue
        if attrs.get("cable_system_id") in spec.excluded_cable_systems:
            continue
        # Use the spec's metric attr (kept as `isis_metric` for downstream code).
        new_attrs = dict(attrs)
        if spec.metric_attr != "isis_metric":
            new_attrs["isis_metric"] = int(attrs.get(spec.metric_attr, 1))
        h.add_edge(u, v, key=key, **new_attrs)
    fib = isis_fib(h, source)
    return FlexAlgoFib(algo_id=spec.algo_id, routes=fib.routes)


# ───────────────────────────── BGP best-path ──────────────────────────────────


@dataclass(frozen=True, slots=True)
class BgpRoute:
    prefix: str
    next_hop: str
    local_pref: int
    as_path_length: int
    med: int
    igp_cost: int
    router_id: str   # for tie-break


def bgp_best_path(routes: list[BgpRoute]) -> BgpRoute | None:
    """Implement the standard tie-break ladder. Returns the winning route."""
    if not routes:
        return None
    candidates = list(routes)
    # 1. Highest local_pref.
    best_lp = max(r.local_pref for r in candidates)
    candidates = [r for r in candidates if r.local_pref == best_lp]
    if len(candidates) == 1:
        return candidates[0]
    # 2. Shortest AS-path.
    best_aspath = min(r.as_path_length for r in candidates)
    candidates = [r for r in candidates if r.as_path_length == best_aspath]
    if len(candidates) == 1:
        return candidates[0]
    # 3. Lowest MED (per origin AS — simplified: global).
    best_med = min(r.med for r in candidates)
    candidates = [r for r in candidates if r.med == best_med]
    if len(candidates) == 1:
        return candidates[0]
    # 4. Lowest IGP cost.
    best_igp = min(r.igp_cost for r in candidates)
    candidates = [r for r in candidates if r.igp_cost == best_igp]
    if len(candidates) == 1:
        return candidates[0]
    # 5. Tie-break: lowest router-id.
    return min(candidates, key=lambda r: r.router_id)


# ───────────────────────────── TI-LFA + microloop ─────────────────────────────


@dataclass(frozen=True, slots=True)
class TiLfaBackup:
    primary_first_hop: str
    backup_node_seq: tuple[str, ...]
    repair_label_stack: tuple[str, ...]
    disjoint_from_primary: bool   # audit gap #12: did we find a truly disjoint backup?


def precompute_tilfa(g: nx.MultiGraph, source: str, dst: str) -> TiLfaBackup | None:
    """Round-5: TI-LFA precomputed backup.

    Audit gap #12: after failing the primary's first link, the recomputed
    shortest may STILL share the rest of the primary's path (different first
    hop, same onward links). That backup can loop on a second failure. We
    now enumerate ECMP siblings of the recomputed FIB and prefer one that
    is link-disjoint from the primary's onward path; if none exists, we
    return what we have but flag `disjoint_from_primary=False` so the agent
    can warn the operator.
    """
    fib_before = isis_fib(g, source)
    routes_before = fib_before.routes.get(dst)
    if not routes_before:
        return None
    primary = routes_before[0]
    if len(primary.nodes) < 2:
        return None
    primary_first_hop = primary.nodes[1]
    failed_link_id = primary.link_ids[0]
    primary_link_set = set(primary.link_ids)

    delta = simulate_isis(g, source, failed_link_ids=(failed_link_id,))
    new_routes = delta.new_fib.routes.get(dst)
    if not new_routes:
        return None

    # Prefer a backup whose link set is disjoint from primary's.
    disjoint: tuple[str, ...] | None = None
    fallback = new_routes[0]
    for candidate in new_routes:
        cand_links = set(candidate.link_ids)
        if cand_links.isdisjoint(primary_link_set):
            disjoint = candidate.nodes
            backup_links = candidate.link_ids
            break
    else:
        backup_links = fallback.link_ids

    backup_nodes = disjoint or fallback.nodes
    return TiLfaBackup(
        primary_first_hop=primary_first_hop,
        backup_node_seq=backup_nodes,
        repair_label_stack=(
            backup_nodes[1] if len(backup_nodes) > 1 else dst, dst
        ),
        disjoint_from_primary=disjoint is not None
        and set(backup_links).isdisjoint(primary_link_set),
    )


@dataclass(frozen=True, slots=True)
class MicroloopWindow:
    src: str
    dst: str
    loop_window_ms: int
    affected_link_ids: tuple[str, ...]


def estimate_microloop(
    g: nx.MultiGraph,
    src: str,
    dst: str,
    *,
    failed_link_ids: tuple[str, ...],
    convergence_ms: int = 500,
) -> MicroloopWindow:
    """A microloop forms in the sub-second window after a link drops while
    different nodes hold inconsistent FIB views. The window length is
    bounded by ISIS PRC + LSDB flood + SPF; treat as a constant for v2.
    Affected links are the ones on the post-convergence path that the
    pre-convergence path didn't use (i.e. new traffic + old traffic
    overlap on these for the microloop window).
    """
    fib_before = isis_fib(g, src)
    before_routes = fib_before.routes.get(dst, ())
    before_links = {lid for p in before_routes for lid in p.link_ids}
    delta = simulate_isis(g, src, failed_link_ids=failed_link_ids)
    after_routes = delta.new_fib.routes.get(dst, ())
    after_links = {lid for p in after_routes for lid in p.link_ids}
    new_links = tuple(sorted(after_links - before_links))
    return MicroloopWindow(
        src=src,
        dst=dst,
        loop_window_ms=convergence_ms,
        affected_link_ids=new_links,
    )
