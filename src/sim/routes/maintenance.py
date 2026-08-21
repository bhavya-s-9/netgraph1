"""Sim maintenance routes — stub that serves seed YAML windows.

Stands in for ServiceNow Change Module + carrier-email-parsed windows in v2.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from typing import Any

from fastapi import APIRouter

from src.twin.store.maintenance import active_windows, all_windows, upcoming_windows

router = APIRouter(prefix="/sim/maintenance", tags=["sim", "maintenance"])


@router.get("/windows")
def list_windows() -> list[dict[str, Any]]:
    return [asdict(w) for w in all_windows()]


@router.get("/windows/active")
def list_active(now: str | None = None) -> list[dict[str, Any]]:
    moment = datetime.fromisoformat(now) if now else datetime.utcnow()
    return [asdict(w) for w in active_windows(moment)]


@router.get("/windows/upcoming")
def list_upcoming(days_ahead: int = 7) -> list[dict[str, Any]]:
    return [asdict(w) for w in upcoming_windows(datetime.utcnow(), days_ahead=days_ahead)]
