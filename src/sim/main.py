"""Sim process entry point (port 8001).

Iteration 1: wires topology generation, BSS, registry, telemetry drift loop,
and the topology + BSS HTTP endpoints. Per `docs_netgraph/09-api_reference.md`.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from src.common.app_factory import create_app
from src.common.logging import logger
from src.sim.bootstrap import bootstrap_sim, teardown_sim
from src.sim.internal_truth import router as internal_truth_router
from src.sim.routes.bss import router as bss_router
from src.sim.routes.scenario_runs import router as scenario_runs_router
from src.sim.routes.scenarios import router as scenarios_router
from src.sim.routes.topology import router as sim_router
from src.sim.state import get_state
from src.sim.telemetry.emitter import TelemetryEmitter


def _readiness() -> bool:
    # When autostart is off (tests, smoke checks), treat the process as ready
    # the moment the HTTP listener is up; sim payload endpoints will 503.
    if os.environ.get("SIM_AUTOSTART", "1") != "1":
        return True
    state = get_state()
    return state is not None and state.ready


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    log = logger.bind(process="sim")
    if os.environ.get("SIM_AUTOSTART", "1") == "1":
        bootstrap_sim()
    log.info("sim ready", devices_in_registry=_registry_size())
    emitter = TelemetryEmitter(
        interval_sec=float(os.environ.get("SIM_TICK_SEC", "10")),
        sink=None,  # Iter 3 wires HTTP POST to Ingest
    )
    if os.environ.get("SIM_EMITTER_ENABLED", "1") == "1":
        await emitter.start()
        log.info("telemetry emitter started")
    try:
        yield
    finally:
        await emitter.stop()
        teardown_sim()
        log.info("sim shutdown complete")


def _registry_size() -> int:
    from src.sim.device_registry import get_registry

    return len(get_registry())


app = create_app(
    process_name="sim",
    title="NetGraph Simulator",
    description="Topology + telemetry + fault injection (port 8001).",
    readiness=_readiness,
)
app.router.lifespan_context = lifespan
app.include_router(sim_router)
app.include_router(bss_router)
app.include_router(scenarios_router)
app.include_router(scenario_runs_router)
app.include_router(internal_truth_router)
