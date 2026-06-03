"""WebSocket `/twin/events` — fan-out for `twin.state_changed`."""

from __future__ import annotations

import json

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from src.common.config import settings
from src.twin.ws_hub import get_hub

router = APIRouter(tags=["twin", "ws"])


@router.websocket("/twin/events")
async def twin_events(ws: WebSocket) -> None:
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
