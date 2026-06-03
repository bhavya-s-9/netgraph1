"""Historian read endpoints — proxy to Ingest."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from src.twin.historian import fetch_history, fetch_slope

router = APIRouter(prefix="/historian", tags=["twin", "historian"])


@router.get("/{device}/{metric}")
async def history(
    device: str,
    metric: str,
    limit: int = Query(default=1024, ge=1, le=10_000),  # noqa: B008
) -> dict[str, Any]:
    try:
        return await fetch_history(device, metric, limit=limit)
    except Exception as e:
        raise HTTPException(502, {"error": "ingest_unreachable", "detail": str(e)}) from e


@router.get("/{device}/slope/{metric}")
async def slope(
    device: str,
    metric: str,
    window: int = Query(default=3600, ge=60, le=86400),  # noqa: B008
) -> dict[str, Any]:
    try:
        return await fetch_slope(device, metric, window=window)
    except Exception as e:
        raise HTTPException(502, {"error": "ingest_unreachable", "detail": str(e)}) from e


__all__ = ["router"]
