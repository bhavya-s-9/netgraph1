"""Situation read endpoints + `/situations/stream` WebSocket."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, HTTPException, Query, WebSocket, WebSocketDisconnect  # noqa: B008

from src.common.config import settings
from src.ingest.store import get_store
from src.ingest.types import SituationStatus
from src.ingest.ws_hub import get_hub

router = APIRouter(tags=["ingest", "situations"])

_ALL_STATUSES: tuple[SituationStatus, ...] = (
    "NEW", "ENRICHING", "PROMOTED",
    "AWAITING_APPROVAL", "APPROVED", "EXECUTING",
    "CLOSED", "ESCALATED",
)


def _serialize(situation: Any) -> dict[str, Any]:
    return {
        "id": situation.situation_id,
        "status": situation.status,
        "severity": situation.severity,
        "headline_alarm": situation.headline_alarm,
        "primary_device": situation.primary_device,
        "primary_interface": situation.primary_interface,
        "alarm_count": situation.alarm_count,
        "affected_layer": situation.affected_layer,
        "detected_at": situation.detected_at.isoformat(),
        "promoted_at": (
            situation.promoted_at.isoformat() if situation.promoted_at else None
        ),
        "closed_at": (
            situation.closed_at.isoformat() if situation.closed_at else None
        ),
        "confidence": situation.confidence,
        "verdict": situation.verdict,
        "metadata": situation.metadata,
    }


@router.get("/situations")
async def list_situations(
    status_: list[SituationStatus] | None = Query(  # noqa: B008
        default=None, alias="status",
    ),
    limit: int = Query(default=100, ge=1, le=1000),  # noqa: B008
) -> dict[str, Any]:
    sits = get_store().list_situations(statuses=status_, limit=limit)
    return {"count": len(sits), "items": [_serialize(s) for s in sits]}


@router.get("/situations/active")
async def active_situations() -> dict[str, Any]:
    sits = get_store().active_situations()
    return {"count": len(sits), "items": [_serialize(s) for s in sits]}


@router.get("/situations/{situation_id}")
async def get_situation(situation_id: str) -> dict[str, Any]:
    situation = get_store().get_situation(situation_id)
    if situation is None:
        raise HTTPException(
            404, {"error": "unknown_situation", "situation_id": situation_id}
        )
    out = _serialize(situation)
    out["evidence"] = situation.evidence
    out["member_alarm_ids"] = situation.member_alarm_ids
    out["promotion_history"] = situation.promotion_history
    return out


@router.websocket("/situations/stream")
async def situations_stream(ws: WebSocket) -> None:
    """Live situation event stream.

    Per `03-transport_contracts.md` Authentication: WebSocket auth via
    query parameter `?key=<INTER_SERVICE_KEY>` validated before upgrade.
    """
    key = ws.query_params.get("key")
    if key != settings.inter_service_key:
        await ws.close(code=4401)
        return
    await ws.accept()
    hub = get_hub()
    try:
        async for event in hub.subscribe():
            await ws.send_text(json.dumps(event, default=str))
    except WebSocketDisconnect:
        return


__all__ = ["router"]
