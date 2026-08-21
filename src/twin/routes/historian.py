"""Twin historian read routes."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from typing import Any

from fastapi import APIRouter

from src.twin.store.historian import link_avg_utilization, query_link

router = APIRouter(prefix="/twin/historian", tags=["twin", "historian"])


@router.get("/link/{link_id}/samples")
def link_samples(
    link_id: str, counter: str | None = None,
    start: str | None = None, end: str | None = None,
    limit: int = 1000,
) -> list[dict[str, Any]]:
    s_dt = datetime.fromisoformat(start) if start else None
    e_dt = datetime.fromisoformat(end) if end else None
    samples = query_link(link_id, counter=counter, start=s_dt, end=e_dt)
    return [asdict(s) for s in samples[:limit]]


@router.get("/link/{link_id}/avg-utilization")
def link_avg(link_id: str, days: int = 30) -> dict[str, Any]:
    return {
        "link_id": link_id,
        "window_days": days,
        "avg_utilization_pct": link_avg_utilization(link_id, days=days),
    }
