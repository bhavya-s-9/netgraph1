"""Seed the global CapacityBook from every service in the manifest.

Without this, `solver.sellable_bw`, `solver.feasibility`, and the
`twin.upgrade_roadmap_scan` tool all see 0% utilization on every link —
because the CapacityBook is empty at process start. The manifest has
8800+ services with real paths + bandwidths; we just need to REGISTER
each one's committed bandwidth on each link along its path.

Runs once at sim startup. Idempotent — if the book is already populated
(non-zero for any link), the seeder skips.

Data flow:
    service.service_path (list of (device, iface) hops)
        → for each adjacent pair of devices, look up the graph edge → link_id
        → CapacityBook.declare_link(link_id, physical_capacity_gbps)
        → CapacityBook.commit_unsafe(link_id, service.service_class, service.bandwidth_gbps)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class CapacitySeederStats:
    services_scanned: int = 0
    services_seeded: int = 0
    services_skipped_no_path: int = 0
    links_declared: int = 0
    total_gbps_committed: float = 0.0
    # Overload diagnostics: manifest currently over-books some access
    # links (~150× on local_loop/branch — see audit). We COUNT the
    # overloads and record the top offenders so the operator can see
    # them; we do NOT clamp or discard customer traffic silently.
    links_overloaded: int = 0
    overloaded_link_ids: list[str] = field(default_factory=list)


def _resolve_link_id_for_pair(g: Any, a: str, b: str) -> tuple[str, float] | None:
    """Find the graph edge between two hostnames and return (link_id, capacity_gbps).

    Loader validation now guarantees capacity_gbps is present on every
    link, so this function returns None only when the (a, b) pair has no
    edge (a service_path references a device pair the topology doesn't
    connect — a manifest bug).
    """
    if not g.has_edge(a, b):
        return None
    for k in g[a][b]:
        data = g.edges[a, b, k]
        lid = data.get("link_id")
        cap_raw = data.get("capacity_gbps")
        if lid is None or cap_raw is None:
            continue
        cap = float(cap_raw)
        # Physical cap = 0 is a legitimate (if pathological) edge; we
        # still accept the (link_id, 0.0) so the caller sees the link
        # exists and can then decide what to do with it.
        return (str(lid), cap)
    return None


def seed_capacity_book_from_services() -> CapacitySeederStats:
    """One-shot: walk every service, book its bandwidth on every link
    on its service_path. Returns stats for the sim's startup log."""
    from src.solver.capacity_book import book as capacity_book
    from src.solver.graph import topology
    from src.twin.store.postgres_client import client as pg_client

    stats = CapacitySeederStats()
    view = topology()
    g = view.graph
    pg = pg_client()
    if not pg._services:  # noqa: SLF001
        pg.load_from_manifest()

    book = capacity_book()

    # Idempotence check: if the book has any bookings already, skip.
    # Cheap probe — check a handful of known edges.
    sample_bookings = 0
    for _, _, _, data in list(g.edges(keys=True, data=True))[:20]:
        lid = data.get("link_id")
        if lid and book.committed_total_all_tenants(lid) > 0:
            sample_bookings += 1
    if sample_bookings > 2:
        # Already seeded — noop.
        return stats

    declared_links: set[str] = set()
    link_caps: dict[str, float] = {}
    for svc in pg._services.values():  # noqa: SLF001
        stats.services_scanned += 1
        path = getattr(svc, "service_path", None) or ()
        if len(path) < 2:
            stats.services_skipped_no_path += 1
            continue
        hosts = [
            hop[0] if isinstance(hop, (list, tuple)) else hop
            for hop in path
        ]
        cls = str(getattr(svc, "service_class", "standard"))
        bw = float(getattr(svc, "bandwidth_gbps", 0.0))
        if bw <= 0:
            continue
        booked_any = False
        for i in range(len(hosts) - 1):
            a, b = hosts[i], hosts[i + 1]
            resolved = _resolve_link_id_for_pair(g, a, b)
            if resolved is None:
                continue
            lid, cap_gbps = resolved
            if lid not in declared_links:
                book.declare_link(lid, cap_gbps)
                declared_links.add(lid)
                link_caps[lid] = cap_gbps
                stats.links_declared += 1
            # commit_unsafe: intentionally NOT checking the 95 % ceiling —
            # the manifest currently over-books some access links (~150×)
            # and clamping would silently drop customer traffic. We book
            # honestly and surface the overload via `links_overloaded`
            # below so the operator sees it.
            book.commit_unsafe(lid, cls, bw)
            stats.total_gbps_committed += bw
            booked_any = True
        if booked_any:
            stats.services_seeded += 1

    # Post-pass: audit which links ended up overloaded (committed > 95 %).
    for lid, cap in link_caps.items():
        if cap <= 0:
            continue
        committed = book.committed_total_all_tenants(lid)
        if committed > 0.95 * cap:
            stats.links_overloaded += 1
            if len(stats.overloaded_link_ids) < 20:
                stats.overloaded_link_ids.append(lid)

    return stats


__all__ = ["CapacitySeederStats", "seed_capacity_book_from_services"]
