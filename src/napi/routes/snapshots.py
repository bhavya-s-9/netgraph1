"""Snapshot endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, status

from src.napi.snapshots import (
    SnapshotNotFound,
    capture,
    get_snapshot,
    list_snapshots,
    restore,
)

router = APIRouter(prefix="/napi", tags=["napi", "snapshots"])


@router.post("/snapshot/{device}", status_code=status.HTTP_201_CREATED)
async def capture_snapshot(device: str) -> dict[str, Any]:
    snap = await capture(device)
    return snap.to_dict()


@router.get("/snapshots/{device}")
async def list_for_device(
    device: str,
    limit: int = Query(default=50, ge=1, le=500),  # noqa: B008
) -> dict[str, Any]:
    snaps = await list_snapshots(device, limit=limit)
    return {"count": len(snaps), "items": [s.to_dict() for s in snaps]}


@router.get("/snapshot/{snapshot_id}")
async def get_one(snapshot_id: str) -> dict[str, Any]:
    try:
        snap = await get_snapshot(snapshot_id)
    except SnapshotNotFound as e:
        raise HTTPException(404, {"error": "not_found", "id": snapshot_id}) from e
    return snap.to_dict()


@router.post("/restore/{snapshot_id}")
async def restore_one(snapshot_id: str) -> dict[str, Any]:
    try:
        return await restore(snapshot_id)
    except SnapshotNotFound as e:
        raise HTTPException(404, {"error": "not_found", "id": snapshot_id}) from e


__all__ = ["router"]
