"""Agents process entry point (port 8105 per ADR-0016 on Windows hosts;
8005 is the doc-canonical default elsewhere).

Iter 6 (2026-06-01): bootstraps all seven agents on the EventBus + wires
the HITL approval routes."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import APIRouter, FastAPI

from src.agents import bootstrap_agents
from src.agents.approval import router as approval_router
from src.agents.background.dashboard_writer import (
    register_in_bootstrap as _register_dashboard_writer,
)
from src.agents.orchestrator import get_registry
from src.agents.orchestrator.scheduler import get_scheduler
from src.agents.routes.chat import router as chat_router
from src.agents.routes.health_metrics import router as health_metrics_router
from src.agents.runs import router as runs_router
from src.agents.tools import reset_clients
from src.agents.trust.routes import router as trust_router
from src.agents.wiki import router as wiki_router
from src.common.app_factory import create_app
from src.common.logging import logger

router = APIRouter(tags=["agents"])


@router.get("/")
async def root() -> dict[str, str | int]:
    reg = get_registry()
    return {
        "process": "agents",
        "iteration": "6",
        "agent_count": len(reg.names()),
    }


@router.get("/agents/health")
async def agents_health() -> dict[str, object]:
    """Health-strip data for the operator UI: registered agents + queue
    depth per topic."""
    reg = get_registry()
    return {"agents": reg.names()}


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    log = logger.bind(process="agents")
    log.info("agents process starting — bootstrap agents + bus + scheduler")
    # Iter 14 G4 (2026-06-01) — register per-agent SLO histograms onto
    # the agents process's Prometheus registry. Must run BEFORE any
    # agent invocation; the BaseLLMAgent timing wrap looks up these
    # instruments at call time.
    from src.agents.metrics import register as _register_agent_metrics
    _register_agent_metrics(app.state.registry)
    reg = bootstrap_agents()
    await reg.start()
    # D9 — background dashboard writer subscribes to tick.5min before the
    # scheduler starts so the first tick is captured.
    _register_dashboard_writer()
    scheduler = get_scheduler()
    await scheduler.start()
    log.info("agents process ready", agents=reg.names())
    try:
        yield
    finally:
        log.info("agents process shutting down")
        await scheduler.stop()
        await reg.stop()
        await reset_clients()


app = create_app(
    process_name="agents",
    title="NetGraph Agents",
    description="Seven agents + audit + approval (port 8105; ADR-0016).",
    lifespan=_lifespan,
)
app.include_router(router)
app.include_router(approval_router)
app.include_router(wiki_router)
app.include_router(runs_router)
# Iter 12 (NetoAI parity) — natural-language chat surface.
app.include_router(chat_router)
# Iter 14 G3 — six real-network trust signals (Decision 1).
app.include_router(trust_router)
# Iter 14 F5 — agent-metrics tile data (read-side over noc_ops_summary).
app.include_router(health_metrics_router)
