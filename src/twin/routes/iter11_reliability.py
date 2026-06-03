"""Iter 11 C7 — GET /twin/reliability/{link}.

Per-link reliability dashboard data. Link id syntax: `device_a~device_b`
(order-independent — the route normalises lex-smaller as a). The route
reads the live edge attributes from the algorithm graph_loader cache so
the value is consistent with what the path / sellable-bw engines see.

A4 lands `reliability_3m_pct` per link; this route surfaces it + the
uptime history (last 180d) via the historian when available.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from src.twin.algorithms import load_graph

router = APIRouter(prefix="/twin", tags=["twin", "iter11"])


def _parse_link_id(link_id: str) -> tuple[str, str]:
    if "~" in link_id:
        a, b = link_id.split("~", 1)
    elif "|" in link_id:
        a, b = link_id.split("|", 1)
    elif "::" in link_id:
        a, b = link_id.split("::", 1)
    else:
        raise HTTPException(
            400,
            {"error": "bad_link_id", "hint": "use device_a~device_b syntax"},
        )
    if not a or not b:
        raise HTTPException(400, {"error": "bad_link_id"})
    return (a, b) if a <= b else (b, a)


@router.get("/reliability/{link_id}")
async def get_reliability(link_id: str) -> dict[str, Any]:
    a, b = _parse_link_id(link_id)
    graph = await load_graph()
    if not graph.has_edge(a, b):
        raise HTTPException(404, {"error": "unknown_link", "a": a, "b": b})
    edge = graph.edges[a, b]
    rel = edge.get("reliability_3m_pct")
    util = float(edge.get("utilization_pct") or 0.0)
    bw = float(edge.get("bandwidth_gbps") or 0.0)
    # 180-day downtime estimate from 3-month reliability when available.
    downtime_min_180d: int | None = None
    if rel is not None:
        downtime_min_180d = int((1.0 - rel / 100.0) * 180 * 24 * 60)
    return {
        "link": {"a": a, "b": b},
        "bandwidth_gbps": bw,
        "utilization_pct": util,
        "reliability_3m_pct": rel,
        "downtime_min_180d_est": downtime_min_180d,
        "oper_status": edge.get("oper_status"),
        "link_type": edge.get("link_type"),
        "flex_algo_id": edge.get("flex_algo_id"),
        "sr_policy_id": edge.get("sr_policy_id"),
    }


__all__ = ["router"]
