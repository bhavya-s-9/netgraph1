"""Edge-disjoint and SRLG-disjoint path pairs.

`edge_disjoint_pairs` — classic Suurballe-flavoured: find shortest P1, remove
its edges, find shortest P2 in the residual. Returns the pair if both exist.
This is the "two paths share leg X" detection Vincent's demo relied on.

`srlg_disjoint_pairs` — Round-5 critical: not just no-shared-edges, also no
shared SRLGs (cable system, carrier). After finding P1, mask every edge that
shares any SRLG with any edge of P1 before searching for P2. If no P2 exists
under that mask, fall back to edge-disjoint with a `shared_srlgs` field in
the proof so the agent can call it out.
"""

from __future__ import annotations

from dataclasses import dataclass

import networkx as nx

from src.solver.kshortest import (
    DEFAULT_LINK_ROLES,
    DEFAULT_WEIGHT,
    EdgeWeight,
    Path,
    _materialise_path,
    _to_simple_for_yen,
)


@dataclass(frozen=True, slots=True)
class DisjointPair:
    primary: Path | None
    backup: Path | None
    edge_disjoint: bool
    srlg_disjoint: bool
    shared_edges: tuple[str, ...]    # link_ids shared (empty if edge-disjoint)
    shared_srlgs: tuple[str, ...]    # srlgs shared (empty if SRLG-disjoint)


def _shortest_path(h: nx.DiGraph, src: str, dst: str) -> list[str] | None:
    try:
        return nx.shortest_path(h, src, dst, weight="w")  # type: ignore[no-any-return]
    except (nx.NetworkXNoPath, nx.NodeNotFound):
        return None


def _drop_path_edges_from_simple(h: nx.DiGraph, nodes: list[str]) -> nx.DiGraph:
    """Drop the edges used by `nodes` (both directions) from `h`."""
    h2 = h.copy()
    for i in range(len(nodes) - 1):
        u, v = nodes[i], nodes[i + 1]
        if h2.has_edge(u, v):
            h2.remove_edge(u, v)
        if h2.has_edge(v, u):
            h2.remove_edge(v, u)
    return h2


def edge_disjoint_pairs(
    g: nx.MultiGraph,
    src: str,
    dst: str,
    *,
    weight: EdgeWeight = DEFAULT_WEIGHT,
    link_roles: frozenset[str] = DEFAULT_LINK_ROLES,
) -> DisjointPair:
    if src not in g or dst not in g:
        return DisjointPair(None, None, False, False, (), ())
    h = _to_simple_for_yen(g, weight, link_roles)
    primary_nodes = _shortest_path(h, src, dst)
    if primary_nodes is None:
        return DisjointPair(None, None, False, False, (), ())
    primary = _materialise_path(g, primary_nodes, weight, link_roles)
    h2 = _drop_path_edges_from_simple(h, primary_nodes)
    backup_nodes = _shortest_path(h2, src, dst)
    if backup_nodes is None:
        return DisjointPair(
            primary=primary, backup=None,
            edge_disjoint=False, srlg_disjoint=False,
            shared_edges=(), shared_srlgs=(),
        )
    backup = _materialise_path(g, backup_nodes, weight, link_roles)
    return DisjointPair(
        primary=primary, backup=backup,
        edge_disjoint=True,
        srlg_disjoint=primary.srlg_union.isdisjoint(backup.srlg_union),
        shared_edges=(),
        shared_srlgs=tuple(sorted(primary.srlg_union & backup.srlg_union)),
    )


def _drop_srlg_edges_from_simple(
    g: nx.MultiGraph, h: nx.DiGraph, srlgs_to_avoid: frozenset[str]
) -> nx.DiGraph:
    """Drop edges from `h` whose any underlying MultiGraph edge carries one of
    the forbidden SRLGs. Conservative: if ANY parallel edge between (u, v)
    is clean, we keep the (u, v) edge in `h` because the materialiser will
    pick the cheapest, which may still be SRLG-clean."""
    h2 = h.copy()
    for u, v in list(h2.edges()):
        if not g.has_edge(u, v):
            continue
        any_clean = False
        for _key, attrs in g[u][v].items():
            edge_srlgs = attrs.get("srlgs", frozenset())
            if edge_srlgs.isdisjoint(srlgs_to_avoid):
                any_clean = True
                break
        if not any_clean:
            h2.remove_edge(u, v)
    return h2


def srlg_disjoint_pairs(
    g: nx.MultiGraph,
    src: str,
    dst: str,
    *,
    weight: EdgeWeight = DEFAULT_WEIGHT,
    link_roles: frozenset[str] = DEFAULT_LINK_ROLES,
) -> DisjointPair:
    """Find a path pair that doesn't share any SRLG."""
    if src not in g or dst not in g:
        return DisjointPair(None, None, False, False, (), ())
    h = _to_simple_for_yen(g, weight, link_roles)
    primary_nodes = _shortest_path(h, src, dst)
    if primary_nodes is None:
        return DisjointPair(None, None, False, False, (), ())
    primary = _materialise_path(g, primary_nodes, weight, link_roles)
    masked = _drop_srlg_edges_from_simple(g, h, primary.srlg_union)
    backup_nodes = _shortest_path(masked, src, dst)
    if backup_nodes is not None:
        backup = _materialise_path(g, backup_nodes, weight, link_roles)
        shared = primary.srlg_union & backup.srlg_union
        if not shared:
            return DisjointPair(
                primary=primary, backup=backup,
                edge_disjoint=True, srlg_disjoint=True,
                shared_edges=(), shared_srlgs=(),
            )
    return edge_disjoint_pairs(g, src, dst, weight=weight, link_roles=link_roles)
