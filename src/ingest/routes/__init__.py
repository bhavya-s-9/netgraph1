"""Ingest HTTP + WS routes."""

from __future__ import annotations

from src.ingest.routes.admin import router as admin_router
from src.ingest.routes.alarms import router as alarms_router
from src.ingest.routes.historian import router as historian_router
from src.ingest.routes.ingest import router as ingest_router
from src.ingest.routes.situations import router as situations_router

__all__ = [
    "admin_router",
    "alarms_router",
    "historian_router",
    "ingest_router",
    "situations_router",
]
