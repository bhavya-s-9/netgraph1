"""Sim startup bootstrap: build topology + BSS, persist, populate registry.

Called from the FastAPI lifespan handler in `src/sim/main.py`. Designed to
be safe to re-run (POST /sim/reset wipes + rebuilds).
"""

from __future__ import annotations

import os

from src.common.config import settings
from src.common.logging import logger
from src.sim.bss.generator import generate_bss
from src.sim.device_registry import get_registry, reset_registry
from src.sim.state import SimState, reset_state, set_state
from src.sim.telemetry.alarm_dispatcher import wire_engine
from src.sim.telemetry.counters import bootstrap_all
from src.sim.telemetry.snmp_emitter import reset_snmp_emitter
from src.sim.telemetry.syslog_emitter import reset_syslog_emitter
from src.sim.topology.builder import generate
from src.sim.topology.ip_plan import build_plan
from src.sim.topology.persist import persist


def bootstrap_sim(*, write_to_dbs: bool | None = None) -> SimState:
    """Generate + (optionally) persist + populate registry.

    `write_to_dbs` defaults to True unless `SIM_SKIP_DB_WRITES=1` in env —
    handy for tests and demos that want the in-memory fleet without DB
    side-effects.
    """
    if write_to_dbs is None:
        write_to_dbs = os.environ.get("SIM_SKIP_DB_WRITES", "0") != "1"

    log = logger.bind(process="sim")
    log.info("bootstrap: generating topology", seed=settings.sim_seed,
             profile=settings.sim_profile)
    topology = generate(seed=settings.sim_seed, profile=settings.sim_profile)
    log.info("bootstrap: building plans", devices=topology.device_count,
             links=topology.link_count)
    plan = build_plan(topology.devices, topology.links)
    bss = generate_bss(seed=settings.sim_seed, topology=topology, plan=plan)
    log.info("bootstrap: bss generated", customers=len(bss.customers),
             services=len(bss.services))

    reset_registry()
    reset_syslog_emitter()
    reset_snmp_emitter()
    registry = get_registry()
    registry.bootstrap(topology.devices, topology.links, plan.device_addressing)
    bootstrap_all(registry.all())
    wire_engine()
    log.info("bootstrap: registry populated", devices=len(registry))

    if write_to_dbs:
        log.info("bootstrap: persisting to postgres + neo4j")
        persist(topology, plan, bss)
        log.info("bootstrap: persistence complete")
    else:
        log.info("bootstrap: skipping DB writes (SIM_SKIP_DB_WRITES=1)")

    state = SimState(topology=topology, plan=plan, bss=bss, ready=True)
    set_state(state)
    return state


def teardown_sim() -> None:
    reset_state()
    reset_registry()
    reset_syslog_emitter()
    reset_snmp_emitter()


__all__ = ["bootstrap_sim", "teardown_sim"]
