"""Twin maintenance read routes."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from typing import Any

from fastapi import APIRouter

from src.twin.store.maintenance import (
    active_windows,
    all_windows,
    upcoming_windows,
)

router = APIRouter(prefix="/twin/maintenance", tags=["twin", "maintenance"])


@router.get("/all")
def list_all() -> list[dict[str, Any]]:
    return [asdict(w) for w in all_windows()]


@router.get("/active")
def list_active(now: str | None = None) -> list[dict[str, Any]]:
    moment = datetime.fromisoformat(now) if now else datetime.utcnow()
    return [asdict(w) for w in active_windows(moment)]


@router.get("/upcoming")
def list_upcoming(days_ahead: int = 7, now: str | None = None) -> list[dict[str, Any]]:
    moment = datetime.fromisoformat(now) if now else datetime.utcnow()
    return [asdict(w) for w in upcoming_windows(moment, days_ahead=days_ahead)]
