"""Iter 11 C1 — GET /twin/paths.

NetoAI "Top 5 Paths Summary" surface per
`docs_netgraph/Neto Ai_Demo/netoai_analysis.md` § "Top 5 Paths" +
`netoai_parity_gaps.md` row C1.

Thin wrapper over `src.twin.algorithms.yens_k_shortest`. The route adds:
- query-param parsing (`include=metrics,bottlenecks,downtime`)
- `max_latency_ms` constraint plumbing (B5)
- routing_mode pass-through verbatim (ADR-0023 + Decision 2 2026-06-01)
- response shape stable across Iter 10 stub → real swap
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query

from src.twin.algorithms import RoutingMode, yens_k_shortest

router = APIRouter(prefix="/twin", tags=["twin", "iter11"])


IncludeFlag = Literal["metrics", "bottlenecks", "downtime", "segments"]


def _parse_include(raw: str | None) -> set[str]:
    if not raw:
        return {"metrics", "bottlenecks", "segments"}
    return {tok.strip() for tok in raw.split(",") if tok.strip()}


def _path_to_response(path: Any, include: set[str]) -> dict[str, Any]:
    summary = path.to_summary_dict()
    base = {
        "nodes": summary["nodes"],
        "hop_count": summary["hop_count"],
        "routing_mode": summary["routing_mode"],
    }
    if "metrics" in include:
        base["latency_ms_total"] = summary["latency_ms_total"]
        base["isis_metric_sum"] = summary["isis_metric_sum"]
        base["reliability_3m_pct"] = summary["reliability_3m_pct"]
    if "bottlenecks" in include:
        base["bottleneck_bw_gbps"] = summary["bottleneck_bw_gbps"]
    if "segments" in include:
        base["segments"] = summary["segments"]
    if "downtime" in include:
        # 180-day downtime per segment (A2). Rolled up from segment data.
        # The Iter 10 graph_loader doesn't expose per-segment downtime
        # directly; surface a placeholder until that fold-in lands.
        base["total_downtime_min_180d"] = sum(
            int((1.0 - (seg["reliability_3m_pct"] or 100.0) / 100.0) * 180 * 24 * 60)
            for seg in summary["segments"]
            if seg.get("reliability_3m_pct") is not None
        )
    return base


@router.get("/paths")
async def get_paths(
    src: Annotated[str, Query(..., min_length=1)],
    dst: Annotated[str, Query(..., min_length=1)],
    k: Annotated[int, Query(ge=1, le=20)] = 5,
    max_latency_ms: Annotated[float | None, Query(ge=0)] = None,
    routing_mode: Annotated[RoutingMode, Query()] = "isis",
    flex_algo_id: Annotated[int, Query(ge=128, le=255)] = 128,
    include: Annotated[str | None, Query()] = "metrics,bottlenecks,segments",
) -> dict[str, Any]:
    """Top-K paths between two devices.

    `include` is a comma-separated list of `metrics`, `bottlenecks`,
    `downtime`, `segments`. Default = metrics+bottlenecks+segments.
    """
    if src == dst:
        raise HTTPException(400, {"error": "src_equals_dst", "src": src, "dst": dst})

    include_set = _parse_include(include)
    paths = await yens_k_shortest(
        src, dst,
        k=k,
        max_latency_ms=max_latency_ms,
        routing_mode=routing_mode,
        flex_algo_id=flex_algo_id,
    )

    items = [_path_to_response(p, include_set) for p in paths]
    return {
        "src": src,
        "dst": dst,
        "k": k,
        "routing_mode": routing_mode,
        "max_latency_ms": max_latency_ms,
        "count": len(items),
        "paths": items,
    }


__all__ = ["router"]
