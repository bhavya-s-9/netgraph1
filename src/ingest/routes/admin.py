"""Admin endpoints — POST /ingest/reset (dev only)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, status

from src.ingest.correlator import reset_correlator
from src.ingest.dedup import reset_dedup
from src.ingest.flap import reset_flap_detector
from src.ingest.state_machine import reset_state_machine
from src.ingest.store import reset_store
from src.ingest.twin_sync import reset_twin_sync
from src.ingest.ws_hub import reset_hub

router = APIRouter(prefix="/ingest", tags=["ingest", "admin"])


@router.post("/reset", status_code=status.HTTP_200_OK)
async def reset_ingest() -> dict[str, Any]:
    """Clear in-memory alarms, situations, dedup state, correlator clusters,
    flap tracks, telemetry. WS subscribers reset too."""
    reset_store()
    reset_dedup()
    reset_correlator()
    reset_state_machine()
    reset_flap_detector()
    await reset_twin_sync()
    reset_hub()
    return {"status": "reset", "process": "ingest"}


__all__ = ["router"]
