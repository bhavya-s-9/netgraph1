"""Iter 11 C6 — GET /twin/upgrade-roadmap.

Thin wrapper over `src.twin.algorithms.upgrade_roadmap` (B10). Returns a
priority-ranked list of links to upgrade. The Backbone Health tab
(Iter 13 E10) renders this list.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Query

from src.twin.algorithms import upgrade_roadmap

router = APIRouter(prefix="/twin", tags=["twin", "iter11"])


@router.get("/upgrade-roadmap")
async def get_upgrade_roadmap(
    region: Annotated[str | None, Query()] = None,
    top_n: Annotated[int, Query(ge=1, le=100)] = 20,
) -> dict[str, Any]:
    entries = await upgrade_roadmap(region=region, top_n=top_n)
    return {
        "region": region,
        "top_n": top_n,
        "count": len(entries),
        "items": [e.to_dict() for e in entries],
    }


__all__ = ["router"]
