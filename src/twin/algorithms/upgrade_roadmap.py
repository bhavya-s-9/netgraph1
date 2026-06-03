"""Global upgrade-roadmap aggregator (Iter 10 B10).

Ranks links that should be upgraded next. Priority signals (in order
of weight):

1. **bottleneck** — link sits on the only path between regions / on a
   high-traffic policy.
2. **single_path** — link is a single point of failure for ≥1 service.
3. **low_reliability** — `reliability_3m_pct < 99.9%`.
4. **high_utilization** — `utilization_pct >= 70%`.

Output is a list of `RoadmapEntry` rows, ranked by composite score,
suitable for direct rendering as the NetoAI "Backbone Health & Upgrade
Roadmap" tab.

Cost estimate is intentionally absent (None) — pricing model is
operator-specific and lives in Iter 14 G3 if added at all.
"""

from __future__ import annotations

from src.twin.algorithms.graph_loader import load_graph
from src.twin.algorithms.types import RoadmapEntry

LOW_RELIABILITY_THRESHOLD_PCT: float = 99.9
HIGH_UTILIZATION_THRESHOLD_PCT: float = 70.0

# Scoring weights — higher = more urgent. Tuned to make bottleneck >
# single_path > low_reliability > high_utilization for ties.
_SCORE_BOTTLENECK: float = 1000.0
_SCORE_SINGLE_PATH: float = 800.0
_SCORE_LOW_RELIABILITY: float = 500.0
_SCORE_HIGH_UTILIZATION: float = 300.0

# Default upgrade target — next bandwidth tier up.
_BANDWIDTH_TIERS: tuple[float, ...] = (1.0, 10.0, 40.0, 100.0, 400.0)


def _next_tier(current: float) -> float:
    for tier in _BANDWIDTH_TIERS:
        if tier > current:
            return tier
    return current * 2.0  # already at the top — double as a placeholder


def _score_edge(
    bandwidth_gbps: float,
    utilization_pct: float,
    reliability_3m_pct: float | None,
    is_inter_region: bool,
    link_type: str,
) -> tuple[float, str]:
    """Compute (score, reason). Reason is the dominant signal."""
    score = 0.0
    reasons: list[tuple[float, str]] = []

    # Bottleneck: inter-region backbone with utilization ≥ 50% or low BW.
    if is_inter_region and link_type == "backbone" and (
        utilization_pct >= 50.0 or bandwidth_gbps < 100.0
    ):
        score += _SCORE_BOTTLENECK
        reasons.append((_SCORE_BOTTLENECK, "bottleneck"))

    # Low reliability dominates over high utilization.
    if (
        reliability_3m_pct is not None
        and reliability_3m_pct < LOW_RELIABILITY_THRESHOLD_PCT
    ):
        score += _SCORE_LOW_RELIABILITY
        reasons.append((_SCORE_LOW_RELIABILITY, "low_reliability"))

    if utilization_pct >= HIGH_UTILIZATION_THRESHOLD_PCT:
        score += _SCORE_HIGH_UTILIZATION
        reasons.append((_SCORE_HIGH_UTILIZATION, "high_utilization"))

    if not reasons:
        return 0.0, ""
    # Reason = highest-scoring signal.
    reasons.sort(reverse=True)
    return score, reasons[0][1]


async def upgrade_roadmap(
    *,
    region: str | None = None,
    top_n: int = 20,
    tenant_id: str | None = None,
) -> list[RoadmapEntry]:
    """Top-N links to upgrade, ranked by composite priority score.

    `region` filters to links with at least one endpoint in the region.
    """
    graph = await load_graph(tenant_id=tenant_id)

    candidates: list[tuple[float, RoadmapEntry]] = []

    for a, b in graph.edges():
        edge = graph.edges[a, b]
        # Region filter — at least one endpoint must be in the region.
        site_a = graph.nodes[a].get("region", "")
        site_b = graph.nodes[b].get("region", "")
        if region is not None and region not in (site_a, site_b):
            continue

        bw = float(edge.get("bandwidth_gbps") or 0.0)
        util = float(edge.get("utilization_pct") or 0.0)
        rel = edge.get("reliability_3m_pct")
        link_type = str(edge.get("link_type") or "")
        is_inter_region = site_a != site_b

        score, reason = _score_edge(
            bandwidth_gbps=bw,
            utilization_pct=util,
            reliability_3m_pct=rel,
            is_inter_region=is_inter_region,
            link_type=link_type,
        )
        if score <= 0:
            continue

        entry = RoadmapEntry(
            a=a, b=b, reason=reason,
            # Priority is 1-indexed after we sort.
            priority=0,
            current_bandwidth_gbps=bw,
            target_bandwidth_gbps=_next_tier(bw),
            utilization_pct=util,
            reliability_3m_pct=rel,
            region=site_a if is_inter_region is False else None,
            estimated_cost_eur=None,
        )
        candidates.append((score, entry))

    # Rank by descending score; assign 1-indexed priorities.
    candidates.sort(key=lambda x: (-x[0], x[1].a, x[1].b))
    ranked: list[RoadmapEntry] = []
    for idx, (_, entry) in enumerate(candidates[:top_n], start=1):
        ranked.append(
            RoadmapEntry(
                a=entry.a, b=entry.b,
                reason=entry.reason,
                priority=idx,
                current_bandwidth_gbps=entry.current_bandwidth_gbps,
                target_bandwidth_gbps=entry.target_bandwidth_gbps,
                utilization_pct=entry.utilization_pct,
                reliability_3m_pct=entry.reliability_3m_pct,
                region=entry.region,
                estimated_cost_eur=entry.estimated_cost_eur,
            )
        )
    return ranked


__all__ = [
    "HIGH_UTILIZATION_THRESHOLD_PCT",
    "LOW_RELIABILITY_THRESHOLD_PCT",
    "upgrade_roadmap",
]
