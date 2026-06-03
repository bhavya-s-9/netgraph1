"""NAPI HTTP routes."""

from __future__ import annotations

from src.napi.routes.intents import router as intents_router
from src.napi.routes.plans import router as plans_router
from src.napi.routes.snapshots import router as snapshots_router
from src.napi.routes.tmf640 import router as tmf640_router

__all__ = [
    "intents_router",
    "plans_router",
    "snapshots_router",
    "tmf640_router",
]
