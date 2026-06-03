"""Twin HTTP + WS routes."""

from __future__ import annotations

from src.twin.routes.events import router as events_router
from src.twin.routes.forecast import router as forecast_router
from src.twin.routes.historian import router as historian_router
from src.twin.routes.iter11_narrate import router as iter11_narrate_router
from src.twin.routes.iter11_paths import router as iter11_paths_router
from src.twin.routes.iter11_reliability import router as iter11_reliability_router
from src.twin.routes.iter11_roadmap import router as iter11_roadmap_router
from src.twin.routes.iter11_sellable_bw import router as iter11_sellable_bw_router
from src.twin.routes.iter11_services import router as iter11_services_router
from src.twin.routes.iter11_what_if import router as iter11_what_if_router
from src.twin.routes.noc import router as noc_router
from src.twin.routes.sync import router as sync_router
from src.twin.routes.tmf import router as tmf_router
from src.twin.routes.topology import router as topology_router
from src.twin.routes.whatif import router as whatif_router

__all__ = [
    "events_router",
    "forecast_router",
    "historian_router",
    "iter11_narrate_router",
    "iter11_paths_router",
    "iter11_reliability_router",
    "iter11_roadmap_router",
    "iter11_sellable_bw_router",
    "iter11_services_router",
    "iter11_what_if_router",
    "noc_router",
    "sync_router",
    "tmf_router",
    "topology_router",
    "whatif_router",
]
