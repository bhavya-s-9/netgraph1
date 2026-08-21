"""Sim FastAPI service — port 8001.

Hosts the maintenance, EP catalog, and EP webhook-sink stubs that stand in for
real EP/ServiceNow infrastructure during v2 demos.

Also runs a background tick loop that drips Splunk baseline-drift events into
the in-memory ring buffer (which the Splunk Adapter polls every 30 s). Without
this loop the ring stays empty and `/splunk-sim/recent` always returns [].
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
from collections.abc import AsyncIterator
from pathlib import Path

from fastapi import FastAPI

from src.sim.capacity_seeder import seed_capacity_book_from_services
from src.sim.fault_injector import FaultInjector, store as fault_store
from src.sim.traffic_state import traffic_state
from src.sim.routes.admin import router as admin_router
from src.sim.snow_seeder import seeder as snow_seeder
from src.sim.routes.ep_catalog import router as ep_catalog_router
from src.sim.routes.ep_webhooks import router as ep_webhooks_router
from src.sim.routes.maintenance import router as maintenance_router
from src.sim.routes.splunk_sim import router as splunk_sim_router
from src.sim.splunk_emitter import ring
from src.sim.telemetry.emitter import tick
from src.sim.topology.builder import generate as generate_topology
from src.sim.topology.models import Topology


TICK_INTERVAL_SECONDS = float(os.environ.get("NETGRAPH_SIM_TICK_INTERVAL", "5.0"))
TICK_SEED = int(os.environ.get("NETGRAPH_SIM_SEED", "42"))
FAULT_INJECTOR_ENABLED = (
    os.environ.get("NETGRAPH_FAULT_INJECTOR", "1").strip().lower()
    in ("1", "true", "yes", "on")
)
MANIFEST_PATH = (
    Path(__file__).resolve().parents[2] / "data" / "manifest" / "topology.json"
)


def _load_topology() -> Topology:
    """Rehydrate the topology used at bootstrap.

    We regenerate deterministically from the same seed. That produces the same
    2,355 devices + 3,870 links, and takes only a few seconds — cheaper than
    parsing the 20 MB topology.json back into dataclasses.
    """
    return generate_topology(seed=TICK_SEED)


async def _tick_loop(topology: Topology) -> None:
    """Background task — one telemetry tick every N seconds.

    Each tick has a 2 % chance per device (of a 30-device sample) of emitting
    a baseline-drift Splunk event. Over a minute of ticks that's ~4 events —
    enough drift to look alive without drowning the operator in noise.
    """
    while True:
        try:
            await asyncio.sleep(TICK_INTERVAL_SECONDS)
            # tick() is synchronous + fast (< 50 ms); run in-thread is fine.
            tick(topology, seed=TICK_SEED)
        except asyncio.CancelledError:
            raise
        except Exception:
            # Log-and-continue: one bad tick shouldn't kill the whole loop.
            import traceback
            traceback.print_exc()


@contextlib.asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    print(f"[sim] loading topology (seed={TICK_SEED})...")
    topology = _load_topology()
    print(
        f"[sim] topology loaded: {len(topology.devices)} devices, "
        f"{len(topology.links)} links"
    )
    print(
        f"[sim] starting tick loop (interval={TICK_INTERVAL_SECONDS}s, "
        f"~2 %/device drift emission rate)"
    )
    tick_task = asyncio.create_task(_tick_loop(topology))

    injector: FaultInjector | None = None
    if FAULT_INJECTOR_ENABLED:
        injector = FaultInjector(topology=topology, seed=TICK_SEED)
        await injector.start()
        print(
            "[sim] fault injector ACTIVE — random fiber cuts every "
            f"{injector.min_interval_s / 60:.0f}-{injector.max_interval_s / 60:.0f} "
            f"min, duration {injector.min_duration_s / 60:.0f}-"
            f"{injector.max_duration_s / 60:.0f} min. "
            "Set NETGRAPH_FAULT_INJECTOR=0 to disable."
        )
    else:
        print("[sim] fault injector DISABLED (NETGRAPH_FAULT_INJECTOR=0)")

    # Seed + reconcile simulated ServiceNow data (INCs, change tickets).
    ss = snow_seeder()
    ss.seed_base_state(topology)
    await ss.start()
    print(
        f"[sim] SNOW seeder: {ss.stats.seeded_incs} incidents + "
        f"{ss.stats.seeded_changes} change tickets seeded; reconciling every "
        f"30s against active cuts."
    )

    # Seed the CapacityBook so sellable_bw / upgrade_roadmap_scan see real
    # committed bandwidth from the manifest (~8800 services). Without this,
    # every link reads as 0% utilised and the upgrade-planner returns 0
    # candidates.
    cap_stats = seed_capacity_book_from_services()
    # Save stats on app.state so /sim/health can surface them — makes it
    # obvious at a glance whether the sim was restarted since the seeder
    # was added.
    app.state.capacity_seed_stats = cap_stats
    print(
        f"[sim] Capacity seeded: {cap_stats.services_seeded}/"
        f"{cap_stats.services_scanned} services booked on "
        f"{cap_stats.links_declared} links; "
        f"{cap_stats.total_gbps_committed:,.0f} Gbps total committed."
    )
    if cap_stats.links_overloaded > 0:
        print(
            f"[sim] WARNING: {cap_stats.links_overloaded} link(s) are over "
            f"95 % committed (manifest over-booking). Not clamped — see "
            f"coherence validator and traffic state OVERLOADED status. "
            f"First offenders: {cap_stats.overloaded_link_ids[:5]}"
        )

    # Initialise the deterministic traffic state on top of the seeded book.
    # This is the RUNTIME source of truth for "how loaded is link X right
    # now" — separate from committed-bandwidth (peak reservation).
    from src.solver.capacity_book import book as _cb
    from src.solver.graph import topology as _tp
    from src.twin.store.postgres_client import client as _pg
    _pg_client = _pg()
    if not _pg_client._services:  # noqa: SLF001
        _pg_client.load_from_manifest()
    ts = traffic_state()
    ts_stats = ts.initialize(
        view=_tp(),
        book=_cb(),
        services=_pg_client._services,  # noqa: SLF001
    )
    app.state.traffic_state_stats = ts_stats
    print(
        f"[sim] Traffic state initialised at bucket={ts_stats.at_bucket}: "
        f"{ts_stats.links_with_traffic}/{ts_stats.links_scanned} links with "
        f"traffic ({ts_stats.total_current_gbps:,.0f} Gbps total current); "
        f"{ts_stats.links_no_traffic} idle, "
        f"{ts_stats.links_overloaded} overloaded, "
        f"{ts_stats.links_unknown} unknown."
    )

    try:
        yield
    finally:
        await ss.stop()
        if injector is not None:
            await injector.stop()
        tick_task.cancel()
        try:
            await tick_task
        except asyncio.CancelledError:
            pass
        print(f"[sim] tick loop stopped. Final ring size: {len(ring())} events.")


app = FastAPI(title="Netgraph Sim", version="0.3.0", lifespan=_lifespan)
app.include_router(maintenance_router)
app.include_router(ep_catalog_router)
app.include_router(ep_webhooks_router)
app.include_router(splunk_sim_router)
app.include_router(admin_router)


@app.get("/health")
@app.get("/sim/health")
def health() -> dict[str, object]:
    cap = getattr(app.state, "capacity_seed_stats", None)
    ts_stats = getattr(app.state, "traffic_state_stats", None)
    ts = traffic_state()
    return {
        "status": "ok",
        "service": "sim",
        "splunk_ring_size": len(ring()),
        "tick_interval_seconds": TICK_INTERVAL_SECONDS,
        "fault_injector_enabled": FAULT_INJECTOR_ENABLED,
        "active_cuts": fault_store().stats()["active_cuts"],
        "capacity_seeded": cap is not None,
        "capacity_seed_stats": (
            {
                "services_seeded": cap.services_seeded,
                "links_declared": cap.links_declared,
                "total_gbps_committed": round(cap.total_gbps_committed, 1),
                "links_overloaded": cap.links_overloaded,
            } if cap is not None else None
        ),
        "traffic_state_initialized": ts.is_initialized(),
        "traffic_state_stats": (
            {
                "at_bucket": ts_stats.at_bucket,
                "links_scanned": ts_stats.links_scanned,
                "links_with_traffic": ts_stats.links_with_traffic,
                "links_no_traffic": ts_stats.links_no_traffic,
                "links_overloaded": ts_stats.links_overloaded,
                "links_unknown": ts_stats.links_unknown,
                "total_current_gbps": round(ts_stats.total_current_gbps, 1),
                "total_service_gbps": round(ts_stats.total_service_gbps, 1),
                "total_background_gbps": round(ts_stats.total_background_gbps, 1),
                "snapshot_hash": ts.snapshot_hash(),
            } if ts_stats is not None else None
        ),
    }


@app.get("/sim/faults/active")
def faults_active() -> dict[str, object]:
    """Debug visibility for the operator (agents DO NOT call this — they
    infer cuts from the Splunk alarm cluster like a real engineer would).

    Returns the current set of active fiber cuts + injector stats.
    """
    s = fault_store()
    return {
        "stats": s.stats(),
        "active": [c.to_dict() for c in s.snapshot()],
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("src.sim.main:app", host="127.0.0.1", port=8001, reload=False)
