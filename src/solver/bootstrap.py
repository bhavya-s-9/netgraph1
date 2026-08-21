"""Idempotent seeding of CapacityBook + TrafficState for standalone solver use.

The sim FastAPI service seeds both at lifespan-start (see
`src/sim/main.py::_lifespan`). But the solver is ALSO invoked directly by:

  * unit tests
  * one-off CLIs
  * the twin's read-side APIs when the sim service isn't running
  * the agents talking to the solver in-process

Without a seed, `CapacityBook` is empty → every link reads as 100 % free →
`solve_sellable_bw` returns the full class budget on every path. Same
misleading-zero shape the audit flagged, just inverted.

`ensure_bootstrapped()` is idempotent: on first call it loads the manifest
services, declares link capacities, books each service's committed
bandwidth, and initialises the traffic state. Subsequent calls are no-ops.

Callers (feasibility, sellable_bw, etc.) invoke it at the top of their
public entry points — a few microseconds when warm.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass


_LOCK = threading.Lock()
_BOOTSTRAPPED = False


@dataclass(frozen=True, slots=True)
class BootstrapStats:
    already_bootstrapped: bool
    services_seeded: int
    links_declared: int
    total_gbps_committed: float
    traffic_links_scanned: int
    traffic_links_with_traffic: int
    traffic_links_overloaded: int


def ensure_bootstrapped() -> BootstrapStats:
    """Run capacity seeder + traffic init if not already done. Idempotent.

    Returns fresh stats when it did the work, or a `already_bootstrapped=True`
    marker when a warm cache short-circuits.
    """
    global _BOOTSTRAPPED
    if _BOOTSTRAPPED:
        return BootstrapStats(
            already_bootstrapped=True,
            services_seeded=0, links_declared=0, total_gbps_committed=0.0,
            traffic_links_scanned=0, traffic_links_with_traffic=0,
            traffic_links_overloaded=0,
        )
    with _LOCK:
        if _BOOTSTRAPPED:
            return BootstrapStats(
                already_bootstrapped=True,
                services_seeded=0, links_declared=0, total_gbps_committed=0.0,
                traffic_links_scanned=0, traffic_links_with_traffic=0,
                traffic_links_overloaded=0,
            )
        # Local imports keep this module import-cheap and avoid cycles.
        from src.sim.capacity_seeder import seed_capacity_book_from_services
        from src.sim.traffic_state import traffic_state
        from src.solver.capacity_book import book as capacity_book
        from src.solver.graph import topology
        from src.twin.store.postgres_client import client as pg_client

        pg = pg_client()
        if not pg._services:  # noqa: SLF001
            pg.load_from_manifest()

        cap_stats = seed_capacity_book_from_services()

        view = topology()
        book = capacity_book()

        # Declare EVERY topology link in the book (idempotent — no-op if
        # already declared). Without this, the ~3,190 links that no
        # service touches stay undeclared → traffic_state marks them
        # UNKNOWN → they render as "no data" in the UI even though we
        # know their physical capacity from the manifest. Declaring them
        # with committed=0 makes them show background traffic correctly.
        for _, _, _, attrs in view.graph.edges(keys=True, data=True):
            lid = attrs.get("link_id")
            cap = attrs.get("capacity_gbps")
            if lid and cap is not None and not book.is_declared(lid):
                book.declare_link(lid, float(cap))

        ts = traffic_state()
        ts_stats = ts.initialize(
            view=view,
            book=book,
            services=pg._services,   # noqa: SLF001
        )

        _BOOTSTRAPPED = True
        return BootstrapStats(
            already_bootstrapped=False,
            services_seeded=cap_stats.services_seeded,
            links_declared=cap_stats.links_declared,
            total_gbps_committed=cap_stats.total_gbps_committed,
            traffic_links_scanned=ts_stats.links_scanned,
            traffic_links_with_traffic=ts_stats.links_with_traffic,
            traffic_links_overloaded=ts_stats.links_overloaded,
        )


def reset_for_tests() -> None:
    """Test-only: force the next `ensure_bootstrapped()` to redo the work."""
    global _BOOTSTRAPPED
    with _LOCK:
        _BOOTSTRAPPED = False


__all__ = ["BootstrapStats", "ensure_bootstrapped", "reset_for_tests"]
