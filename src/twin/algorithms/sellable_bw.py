"""Sellable-bandwidth solver (Iter 10 B2).

The signature NetoAI demo correctness piece: when an operator asks "can
I sell N Gbps from A to B with redundancy?", the honest answer accounts
for **edge overlap across the redundancy set**. Two paths through the
same bottleneck link do NOT double the capacity — they share it.

Algorithm:
1. Get top-k Yen's paths via B1.
2. Identify the redundancy requirement:
   - `"none"`  → use only the best path; sellable = its bottleneck BW.
   - `"k=N"`   → require N disjoint(-ish) paths; sellable = sum of
                 per-path bottlenecks **minus the overlap penalty**.
3. Run B3 overlap detection.
4. If `bottleneck_overlapping`, cap the sellable BW at the shared
   bottleneck's capacity (the famous "10 Gbps" case).
5. If `min_reliability_pct` is set, drop paths whose
   `reliability_3m_pct` is below the threshold before summing.

Edge cases:
- No path found → sellable = 0.0, explanation says why.
- Single path with `redundancy="k=2"` → sellable = single path BW but
  `overlap_warning` flags the redundancy gap.
- `min_reliability_pct` filters all paths → sellable = 0.0 with a
  reliability explanation.
"""

from __future__ import annotations

from src.twin.algorithms.k_shortest import yens_k_shortest
from src.twin.algorithms.overlap import _canonical_edge, overlap_graph
from src.twin.algorithms.types import OverlapReport, Path, SellableBwVerdict


def _required_path_count(redundancy: str) -> int:
    """Parse a redundancy spec like "none" / "k=2" / "k=3" into N."""
    if redundancy == "none":
        return 1
    if redundancy.startswith("k="):
        try:
            return max(1, int(redundancy.split("=", 1)[1]))
        except ValueError:
            return 1
    return 1


def _filter_by_reliability(
    paths: list[Path], min_reliability_pct: float | None,
) -> list[Path]:
    if min_reliability_pct is None:
        return paths
    kept: list[Path] = []
    for p in paths:
        # Treat None as "unknown reliability" → exclude to be safe (don't
        # oversell on missing data).
        if p.reliability_3m_pct is None:
            continue
        if p.reliability_3m_pct >= min_reliability_pct:
            kept.append(p)
    return kept


def _compute_sellable_gbps(
    paths: list[Path], overlap: OverlapReport,
) -> tuple[float, tuple[str, str] | None, str | None]:
    """Honest sum-with-overlap-cap.

    Returns (sellable_gbps, bottleneck_link, warning).
    """
    if not paths:
        return 0.0, None, None

    # Naive sum-of-bottlenecks across paths (ignoring overlap).
    naive_sum = sum(p.bottleneck_bw_gbps for p in paths)

    # Bottleneck-overlap cap: if a single shared edge is the bottleneck
    # for the set, sellable can't exceed that edge's bandwidth — full
    # stop. This is the NetoAI "10 Gbps" correctness rule.
    min_bw_overall = min(
        (seg.bandwidth_gbps for p in paths for seg in p.segments),
        default=0.0,
    )

    if overlap.bottleneck_overlapping:
        # The bottleneck edge is shared. Sellable collapses to the
        # bottleneck's own capacity.
        bottleneck_edge = next(
            (
                (seg.a, seg.b)
                for p in paths for seg in p.segments
                if seg.bandwidth_gbps == min_bw_overall
            ),
            None,
        )
        warning = (
            f"Paths share bottleneck edge {bottleneck_edge[0]}↔{bottleneck_edge[1]} "
            f"at {min_bw_overall:g} Gbps. Sellable capacity is the edge's, "
            f"not the sum of paths' bottlenecks."
        ) if bottleneck_edge else None
        return min_bw_overall, bottleneck_edge, warning

    # No bottleneck overlap; sellable is the naive sum minus the
    # per-shared-edge cap (if any non-bottleneck edge is shared, its
    # bandwidth caps the contribution of paths sharing it).
    if overlap.shared_edges:
        # For each shared edge, the paths sharing it can collectively
        # use at most the edge's bandwidth. Apply a min-cap over each
        # shared-edge group, then sum the per-path bottlenecks for
        # non-overlapping paths separately.
        capped = 0.0
        accounted_path_ids: set[int] = set()
        for (a, b), path_indices in overlap.shared_edges.items():
            # Find the edge's bandwidth from the first path's segments.
            edge_bw = 0.0
            for p_idx in path_indices:
                for seg in paths[p_idx].segments:
                    if _canonical_edge(seg.a, seg.b) == (a, b):
                        edge_bw = seg.bandwidth_gbps
                        break
                if edge_bw:
                    break
            # Sum of bottlenecks of paths sharing this edge.
            group_sum = sum(
                paths[i].bottleneck_bw_gbps for i in path_indices
            )
            capped += min(edge_bw, group_sum)
            accounted_path_ids.update(path_indices)
        # Add bottlenecks of paths that don't share any edge.
        for i, p in enumerate(paths):
            if i not in accounted_path_ids:
                capped += p.bottleneck_bw_gbps
        warning = (
            f"Paths share {len(overlap.shared_edges)} edge(s) "
            f"(max {overlap.max_overlap} paths per edge); "
            "sellable capped to per-shared-edge bandwidth."
        )
        return capped, None, warning

    # Fully disjoint paths — sum the per-path bottlenecks.
    return naive_sum, None, None


async def sellable_bandwidth(
    src: str,
    dst: str,
    *,
    redundancy: str = "none",
    min_reliability_pct: float | None = None,
    max_latency_ms: float | None = None,
    tenant_id: str | None = None,
) -> SellableBwVerdict:
    """How much bandwidth can be honestly provisioned from src to dst?

    `redundancy`: "none" | "k=2" | "k=3" | "k=N".
    `min_reliability_pct`: drop paths below this 3-month availability
        threshold before summing.
    `max_latency_ms`: pruned at the path query level (B5).
    """
    n = _required_path_count(redundancy)
    paths = await yens_k_shortest(
        src, dst,
        k=max(n, 3),  # over-fetch so reliability filter has room to drop
        max_latency_ms=max_latency_ms,
        tenant_id=tenant_id,
    )

    if not paths:
        return SellableBwVerdict(
            src=src, dst=dst, sellable_gbps=0.0, redundancy=redundancy,
            paths=(), bottleneck_link=None, overlap_warning=None,
            explanation=(
                f"No path between {src} and {dst} satisfies the constraints."
            ),
            min_reliability_pct=min_reliability_pct,
        )

    filtered = _filter_by_reliability(paths, min_reliability_pct)
    if not filtered:
        return SellableBwVerdict(
            src=src, dst=dst, sellable_gbps=0.0, redundancy=redundancy,
            paths=(), bottleneck_link=None, overlap_warning=None,
            explanation=(
                f"No path between {src} and {dst} clears "
                f"min_reliability_pct={min_reliability_pct}. "
                f"Best candidate reliability was "
                f"{max((p.reliability_3m_pct or 0.0) for p in paths):.3f}%."
            ),
            min_reliability_pct=min_reliability_pct,
        )

    # Take the top N (by Yen's weight ordering) for the redundancy set.
    selected = filtered[:n]

    # Single-path branch — redundancy "k=N" with only 1 path available
    # is a degraded case; still sellable but warn.
    if len(selected) < n:
        verdict_path = selected[0]
        warning = (
            f"Requested redundancy {redundancy} requires {n} paths but "
            f"only {len(selected)} path(s) available. Verdict is the "
            f"single best path's bottleneck."
        )
        return SellableBwVerdict(
            src=src, dst=dst,
            sellable_gbps=verdict_path.bottleneck_bw_gbps,
            redundancy=redundancy,
            paths=tuple(selected),
            bottleneck_link=None,
            overlap_warning=warning,
            explanation=warning,
            min_reliability_pct=min_reliability_pct,
        )

    overlap = overlap_graph(selected)
    sellable, bottleneck, warning = _compute_sellable_gbps(selected, overlap)

    if redundancy == "none":
        explanation = (
            f"Single best path; bottleneck = "
            f"{selected[0].bottleneck_bw_gbps:g} Gbps."
        )
    else:
        explanation = (
            f"{len(selected)} path(s) examined; "
            f"sellable {sellable:g} Gbps "
            f"({'bottleneck-shared cap' if bottleneck else 'disjoint sum'})."
        )

    return SellableBwVerdict(
        src=src, dst=dst,
        sellable_gbps=round(sellable, 3),
        redundancy=redundancy,
        paths=tuple(selected),
        bottleneck_link=bottleneck,
        overlap_warning=warning,
        explanation=explanation,
        min_reliability_pct=min_reliability_pct,
    )


__all__ = ["sellable_bandwidth"]
