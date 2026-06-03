"""NAPI process entry point (port 8004)."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI

from src.common.app_factory import create_app
from src.common.logging import logger
from src.napi.plans.store import PlanStore
from src.napi.routes import (
    intents_router,
    plans_router,
    snapshots_router,
    tmf640_router,
)
from src.twin.store.postgres_client import get_pg, reset_pg

router = APIRouter(tags=["napi"])


@router.get("/")
async def root() -> dict[str, str]:
    return {"process": "napi", "iteration": "5"}


_READY: bool = False
_READY_LOCK: asyncio.Lock | None = None


def _ready_lock() -> asyncio.Lock:
    global _READY_LOCK
    if _READY_LOCK is None:
        _READY_LOCK = asyncio.Lock()
    return _READY_LOCK


async def _readiness() -> bool:
    """Per `09-operations_runtime.md` napi ready: catalogue + templates
    loaded + Postgres up."""
    global _READY
    if _READY:
        return True
    async with _ready_lock():
        if _READY:
            return True
        from src.napi.catalogue import load_catalogue
        load_catalogue()
        pg_health = await get_pg().health()
        _READY = pg_health.reachable
    return _READY


async def _expire_due_plans_loop() -> None:
    store = PlanStore()
    while True:
        try:
            await asyncio.sleep(60)
            n = await store.expire_due_plans()
            if n:
                logger.bind(process="napi").info("expired stale plans", count=n)
        except asyncio.CancelledError:
            return
        except Exception as e:
            logger.bind(process="napi").warning("expire_due_plans error", error=str(e))


@asynccontextmanager
async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
    log = logger.bind(process="napi")
    log.info("napi starting")
    try:
        await get_pg().connect()
        log.info("napi: postgres connected")
    except Exception as e:
        log.exception("napi startup failed", error=str(e))
    expire_task = asyncio.create_task(_expire_due_plans_loop())
    yield
    expire_task.cancel()
    log.info("napi shutting down")
    await reset_pg()


app = create_app(
    process_name="napi",
    title="NetGraph NAPI",
    description=(
        "Intent rendering, safety gate, plan lifecycle, snapshot/restore, "
        "TMF-640 service activation (port 8004)."
    ),
    readiness=_readiness,
    lifespan=_lifespan,
)
app.include_router(router)
app.include_router(intents_router)
app.include_router(plans_router)
app.include_router(snapshots_router)
app.include_router(tmf640_router)
