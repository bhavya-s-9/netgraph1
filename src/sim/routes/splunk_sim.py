"""Sim-side HTTP shim that exposes the in-process splunk ring as a
saved-search-results endpoint. The Splunk Adapter poller hits this URL in v2
instead of importing the ring directly (audit gap #10)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from src.sim.splunk_emitter import ring

router = APIRouter(tags=["splunk-sim"])


@router.get("/splunk-sim/recent")
def recent(limit: int = 100) -> list[dict[str, Any]]:
    return [ev.to_hec() for ev in ring().peek(limit)]


@router.get("/splunk-sim/stats")
def stats() -> dict[str, Any]:
    return {"ring_size": len(ring())}
