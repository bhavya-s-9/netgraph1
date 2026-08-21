"""Twin FastAPI service — port 8003.

Read-only API surface that Agents + UI consume.
Phase 1 swap: the in-memory PG/Neo4j clients become real DB drivers.
"""

from __future__ import annotations

import contextlib
import sys
from collections.abc import AsyncIterator

from fastapi import FastAPI

from src.audit.routes import router as audit_router
from src.solver.capacity_book import book as capacity_book
from src.twin.routes.catalog import router as catalog_router
from src.twin.routes.customers import router as customers_router
from src.twin.routes.dashboard import router as dashboard_router
from src.twin.routes.historian import router as historian_router
from src.twin.routes.maintenance import router as maintenance_router
from src.twin.routes.pop_graph import router as pop_graph_router
from src.twin.routes.quote_preview import router as quote_preview_router
from src.twin.routes.services_health import router as services_health_router
from src.twin.routes.topology import router as topology_router
from src.twin.store.neo4j_client import client as neo4j_client
from src.twin.store.postgres_client import client as pg_client


def _seed_capacity_book() -> tuple[int, int]:
    """Backfill the in-memory capacity book from already-active services.

    Bootstrap writes service definitions to disk but the capacity book is
    runtime-only -- nothing replays the active commitments on startup. The
    dashboard's bottlenecks tile, the solver's feasibility checks, and the
    sellable-headroom calculation all read from this book; an empty book
    makes every link look 100% free and the bottlenecks tile silently empty.

    Strategy: for each service, walk its resolved service_path (device-hop
    pairs), find the link_id between consecutive devices in the topology,
    and commit_unsafe the service's bandwidth on that link for its class.
    """
    book = capacity_book()
    neo = neo4j_client()
    if neo.topology is None:
        return 0, 0

    # (a, b) -> link_id index, both directions, AND declare capacities.
    link_by_pair: dict[tuple[str, str], str] = {}
    for link in neo.topology.links:
        link_by_pair[(link.a, link.b)] = link.link_id
        link_by_pair[(link.b, link.a)] = link.link_id
        if link.link_id:
            book.declare_link(link.link_id, link.capacity_gbps)

    services_seeded = 0
    commits = 0
    for s in pg_client()._services.values():  # noqa: SLF001
        if not s.service_path or len(s.service_path) < 2:
            continue
        for i in range(len(s.service_path) - 1):
            device_a = s.service_path[i][0]
            device_b = s.service_path[i + 1][0]
            link_id = link_by_pair.get((device_a, device_b))
            if not link_id:
                continue
            book.commit_unsafe(
                link_id, s.service_class, s.bandwidth_gbps,
                tenant_id=s.customer_id,
            )
            commits += 1
        services_seeded += 1
    return services_seeded, commits


@contextlib.asynccontextmanager
async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
    # In-memory stores start empty after every process restart. The
    # bootstrap CLI writes JSON to disk; we re-hydrate here so the topology
    # canvas, dashboard tiles, and agent tool-handlers all see real data
    # without a manual `python -m src.sim.bootstrap` invocation before
    # every demo. Silent-on-missing so tests that monkey-patch the
    # singletons aren't surprised.
    topo_loaded = neo4j_client().load_from_manifest()
    cust_count, svc_count = pg_client().load_from_manifest()
    seeded_services, commit_count = _seed_capacity_book()
    print(
        f"[twin] startup hydration -- topology:{'OK' if topo_loaded else 'SKIP'} "
        f"customers:{cust_count} services:{svc_count} "
        f"capacity-seeded:{seeded_services} commits:{commit_count}",
        file=sys.stderr,
    )
    yield


app = FastAPI(title="Netgraph Twin", version="0.2.0", lifespan=_lifespan)
app.include_router(topology_router)
app.include_router(catalog_router)
app.include_router(customers_router)
app.include_router(maintenance_router)
app.include_router(historian_router)
app.include_router(services_health_router)
app.include_router(pop_graph_router)
app.include_router(quote_preview_router)
app.include_router(dashboard_router)
app.include_router(audit_router)


@app.get("/health")
@app.get("/twin/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "twin"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("src.twin.main:app", host="127.0.0.1", port=8003, reload=False)
