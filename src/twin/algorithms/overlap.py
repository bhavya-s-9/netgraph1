"""Edge-overlap detection across a path set (Iter 10 B3).

Tracks which edges are shared by 2+ paths. Drives the sellable-bandwidth
correctness check: when paths share an edge, their bandwidth budgets
collapse onto that one edge's capacity. The famous NetoAI demo verdict
"10 Gbps because the legs share a bottleneck" is `overlap.max_overlap=2
AND shared_edge.bandwidth_gbps == 10` → sellable_gbps = 10, not 20.
"""

from __future__ import annotations

from collections import defaultdict

from src.twin.algorithms.types import OverlapReport, Path


def _canonical_edge(a: str, b: str) -> tuple[str, str]:
    """Sort endpoints so `(a, b)` and `(b, a)` collide in the index."""
    return (a, b) if a <= b else (b, a)


def overlap_graph(paths: list[Path] | tuple[Path, ...]) -> OverlapReport:
    """Compute the edge-sharing report across a list of paths.

    Edge identity is canonical (lex-smaller endpoint first) so the same
    undirected edge traversed in different directions by different paths
    collides as expected.

    `bottleneck_overlapping` is True when the path-set's bottleneck edge
    (lowest bandwidth across all segments) is shared by 2+ paths — the
    case where naive sum-of-bottlenecks overcounts.
    """
    paths_tuple = tuple(paths)
    edge_to_path_indices: dict[tuple[str, str], list[int]] = defaultdict(list)

    for idx, path in enumerate(paths_tuple):
        # Use canonical edges and dedupe within a single path so a path
        # that revisits a node (loop) doesn't pad its own overlap count.
        local: set[tuple[str, str]] = set()
        for seg in path.segments:
            local.add(_canonical_edge(seg.a, seg.b))
        for edge in local:
            edge_to_path_indices[edge].append(idx)

    # Only edges with >= 2 paths are "shared".
    shared = {
        edge: tuple(indices)
        for edge, indices in edge_to_path_indices.items()
        if len(indices) >= 2
    }
    max_overlap = max((len(v) for v in shared.values()), default=1)

    # Is the path-set's bottleneck edge overlapping?
    bottleneck_overlapping = False
    if paths_tuple and shared:
        min_bw_overall = min(
            (seg.bandwidth_gbps for p in paths_tuple for seg in p.segments),
            default=0.0,
        )
        if min_bw_overall > 0:
            # Find canonical edges whose bandwidth == min_bw_overall.
            bottleneck_edges: set[tuple[str, str]] = set()
            for p in paths_tuple:
                for seg in p.segments:
                    if seg.bandwidth_gbps == min_bw_overall:
                        bottleneck_edges.add(_canonical_edge(seg.a, seg.b))
            bottleneck_overlapping = bool(bottleneck_edges & shared.keys())

    return OverlapReport(
        paths=paths_tuple,
        shared_edges=shared,
        max_overlap=max_overlap,
        bottleneck_overlapping=bottleneck_overlapping,
    )


__all__ = ["overlap_graph"]
