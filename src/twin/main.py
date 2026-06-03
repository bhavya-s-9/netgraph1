"""Twin process entry point (port 8003).

Iter 4: real Neo4j-backed Digital Twin. Wires:
- topology + impact + paths queries (Neo4j)
- TMF-639/638/629 read endpoints
- `/twin/sync` real handler (replaces the Iter-3 stub)
- WS `/twin/events` for `twin.state_changed`
- `/twin/what-if` deterministic engine
- `/forecast/*` capacity forecasting
- `/historian/*` proxy to Ingest
- `/noc/*` operator-shift queries
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI

from src.common.app_factory import create_app
from src.common.logging import logger
from src.twin.routes import (
    events_router,
    forecast_router,
    historian_router,
    iter11_narrate_router,
    iter11_paths_router,
    iter11_reliability_router,
    iter11_roadmap_router,
    iter11_sellable_bw_router,
    iter11_services_router,
    iter11_what_if_router,
    noc_router,
    sync_router,
    tmf_router,
    topology_router,
    whatif_router,
)
from src.twin.store import get_store, reset_store
from src.twin.store.postgres_client import get_pg, reset_pg

router = APIRouter(tags=["twin"])


@router.get("/")
async def root() -> dict[str, str]:
    return {"process": "twin"}


_READY = {"value": False}


async def _readiness() -> bool:
    """Per `09-operations_runtime.md` twin ready criteria: Neo4j up + Postgres up."""
    if _READY["value"]:
        return True
    neo = await get_store().health()
    pg = await get_pg().health()
    _READY["value"] = neo.reachable and pg.reachable
    return _READY["value"]


@asynccontextmanager
async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
    log = logger.bind(process="twin")
    log.info("twin starting")
    try:
        await get_store().connect()
        await get_pg().connect()
        log.info("twin: neo4j + postgres connected")
    except Exception as e:
        log.exception("twin startup failed", error=str(e))
    # Iter 10 A2/A3/A4 (2026-06-01) — every 5 min: roll up
    # link_state_events → downtime + utilization → reliability_3m_pct +
    # provisioning_class → Neo4j edges. Cheap (one tenant scan), keeps
    # the upgrade-roadmap + sellable-bw reliability filter live.
    from src.twin.jobs.link_metrics_refresh import (
        start_background_loop, stop_background_loop,
    )
    start_background_loop()
    yield
    log.info("twin shutting down")
    await stop_background_loop()
    await reset_store()
    await reset_pg()


app = create_app(
    process_name="twin",
    title="NetGraph Twin",
    description="Neo4j KG + TMF inventory + what-if + forecasting (port 8003).",
    readiness=_readiness,
)
app.router.lifespan_context = _lifespan
app.include_router(router)
app.include_router(topology_router)
app.include_router(tmf_router)
app.include_router(sync_router)
app.include_router(events_router)
app.include_router(whatif_router)
app.include_router(forecast_router)
app.include_router(historian_router)
app.include_router(noc_router)
# Iter 11 NetoAI parity routes (C1..C10) — thin wrappers over Iter 10 algorithms.
app.include_router(iter11_paths_router)
app.include_router(iter11_sellable_bw_router)
app.include_router(iter11_what_if_router)
app.include_router(iter11_roadmap_router)
app.include_router(iter11_reliability_router)
app.include_router(iter11_services_router)
app.include_router(iter11_narrate_router)
