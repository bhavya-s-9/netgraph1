"""Ingest process entry point (port 8002).

Per `docs_netgraph/03-transport_contracts.md` § Sim → Ingest sections.
The app wires the four /ingest endpoints, the situation + alarm read API,
the historian, the WS hub and admin reset. Iter 3 scope.
"""

from __future__ import annotations

from fastapi import APIRouter

from src.common.app_factory import create_app
from src.ingest.routes import (
    admin_router,
    alarms_router,
    historian_router,
    ingest_router,
    situations_router,
)

router = APIRouter(tags=["ingest"])


@router.get("/")
async def root() -> dict[str, str]:
    return {"process": "ingest"}


def _readiness() -> bool:
    """Per `09-operations_runtime.md` ingest ready criteria + Iter 3
    decision #10. WS hub started + normalizers loaded."""
    from src.ingest.normalizers import normalize_syslog_line  # noqa: F401
    from src.ingest.ws_hub import get_hub
    get_hub()  # eager-init hub singleton
    return True


app = create_app(
    process_name="ingest",
    title="NetGraph Ingest",
    description="Telemetry normalize + dedup + correlate (port 8002).",
    readiness=_readiness,
)
app.include_router(router)
app.include_router(ingest_router)
app.include_router(alarms_router)
app.include_router(situations_router)
app.include_router(historian_router)
app.include_router(admin_router)
