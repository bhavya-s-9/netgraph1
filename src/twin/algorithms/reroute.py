"""Reroute feasibility + SLA breach check (Iter 10 B7 + B9).

B7 `reroute_feasibility`: given a set of failed links (or devices) and
a set of services, can each service survive by rerouting? Returns a
structured `RerouteFeasibility` per service so the Customer Ops Agent
can populate the NetoAI "Affected Customers" table without hand-waving.

B9 `sla_breach_check`: given a proposed mutation (latency increase /
reduced capacity / failover), does the service's contracted SLA break?
Reads `services.sla_target_avail` + `sla_target_latency_ms` from
Postgres, projects the post-mutation values, returns a breach report.
"""

from __future__ import annotations

import networkx as nx

from src.common.config import settings
from src.twin.algorithms.graph_loader import load_graph
from src.twin.algorithms.k_shortest import yens_k_shortest
from src.twin.algorithms.service_class_rules import impact_for
from src.twin.algorithms.types import (
    Path as AlgPath,
    RerouteFeasibility,
    SlaBreachReport,
)


def _remove_failed_links(graph: nx.Graph, failed: list[tuple[str, str]]) -> nx.Graph:
    """Return a subgraph view with the failed edges removed."""
    failed_set: set[tuple[str, str]] = set()
    for a, b in failed:
        failed_set.add((a, b))
        failed_set.add((b, a))

    def _edge_ok(u: str, v: str) -> bool:
        return (u, v) not in failed_set

    return nx.subgraph_view(graph, filter_edge=_edge_ok)


async def _service_path_details(
    service_id: str, *, tenant_id: str | None = None,
) -> dict | None:
    """Fetch service row + ingress/egress endpoints."""
    from src.twin.store.postgres_client import get_pg
    pg = get_pg()
    services = await pg.list_services(
        tenant_id=tenant_id, limit=10_000,
    )
    return next((s for s in services if s.get("id") == service_id), None)


async def reroute_feasibility(
    failed_links: list[tuple[str, str]],
    services: list[str],
    *,
    tenant_id: str | None = None,
) -> dict[str, RerouteFeasibility]:
    """For each service, can it reroute around `failed_links`?

    Returns `{service_id: RerouteFeasibility}`. Considers capacity,
    latency, and reliability constraints from the service's
    `service_class` profile (Iter 10 B6).
    """
    tid = tenant_id or settings.default_tenant_id
    graph = await load_graph(tenant_id=tid)

    # Pre-strip failed links from the algorithm view.
    rerouted_graph = _remove_failed_links(graph, failed_links)

    # Patch the graph_loader cache so yens_k_shortest sees the stripped
    # subgraph. We do this by passing the subgraph directly into a
    # one-off path-finder. The simpler path: temporarily swap the cache.
    from src.twin.algorithms import graph_loader
    # Pre-allocate so the type-checker / readers see the var early.
    out: dict[str, RerouteFeasibility] = {}

    original = graph_loader._CACHE.get(tid)
    try:
        # Inject the rerouted graph into the cache so yens_k_shortest
        # uses it. networkx.SubGraph is a view, so the swap is cheap.
        import time
        graph_loader._CACHE[tid] = graph_loader._CacheEntry(
            graph=rerouted_graph, expires_at=time.time() + 60.0,
            tenant_id=tid,
        )
        for service_id in services:
            svc = await _service_path_details(service_id, tenant_id=tid)
            if svc is None:
                out[service_id] = RerouteFeasibility(
                    feasible=False, alt_paths=(),
                    capacity_ok=False, latency_ok=False, reliability_ok=False,
                    reasons=(f"service {service_id} not found",),
                )
                continue

            ingress = str(svc.get("ingress_device") or "")
            egress = str(svc.get("egress_device") or "")
            if not ingress or not egress:
                out[service_id] = RerouteFeasibility(
                    feasible=False, alt_paths=(),
                    capacity_ok=False, latency_ok=False, reliability_ok=False,
                    reasons=("service missing ingress/egress",),
                )
                continue

            required_bw = float(svc.get("bandwidth_gbps") or 0.0)
            svc_class = str(svc.get("service_class") or "")
            target_latency = svc.get("sla_target_latency_ms")
            target_latency_ms = (
                float(target_latency) if target_latency is not None else None
            )

            paths = await yens_k_shortest(
                ingress, egress, k=3,
                max_latency_ms=target_latency_ms,
                tenant_id=tid,
            )

            if not paths:
                out[service_id] = RerouteFeasibility(
                    feasible=False, alt_paths=(),
                    capacity_ok=False, latency_ok=False, reliability_ok=False,
                    reasons=(
                        f"no path between {ingress} and {egress} survives "
                        f"failed links + latency constraints",
                    ),
                )
                continue

            best = paths[0]
            capacity_ok = best.bottleneck_bw_gbps >= required_bw
            latency_ok = (
                target_latency_ms is None
                or (best.latency_ms_total is not None
                    and best.latency_ms_total <= target_latency_ms)
            )
            # Reliability check uses the class-specific failover budget.
            reliability_ok = True
            reasons: list[str] = []
            if svc_class:
                try:
                    rule = impact_for(svc_class)
                    if not rule.tolerates_failover:
                        reasons.append(
                            f"class {svc_class} does not tolerate failover "
                            f"({rule.rationale})"
                        )
                        reliability_ok = False
                except KeyError:
                    pass
            if not capacity_ok:
                reasons.append(
                    f"required {required_bw:g} Gbps > "
                    f"reroute bottleneck {best.bottleneck_bw_gbps:g} Gbps"
                )
            if not latency_ok:
                reasons.append(
                    f"reroute latency {best.latency_ms_total} ms exceeds "
                    f"target {target_latency_ms} ms"
                )

            out[service_id] = RerouteFeasibility(
                feasible=capacity_ok and latency_ok and reliability_ok,
                alt_paths=tuple(paths),
                capacity_ok=capacity_ok,
                latency_ok=latency_ok,
                reliability_ok=reliability_ok,
                reasons=tuple(reasons),
            )
    finally:
        if original is not None:
            graph_loader._CACHE[tid] = original
        else:
            graph_loader._CACHE.pop(tid, None)

    return out


async def sla_breach_check(
    service_id: str,
    after_mutation: dict,
    *,
    tenant_id: str | None = None,
) -> SlaBreachReport:
    """Does the proposed mutation breach `service_id`'s SLA?

    `after_mutation` keys (all optional):
      - `projected_latency_ms`: float
      - `projected_avail_pct`:  float
      - `projected_paths`:      list of paths the service would take
    """
    svc = await _service_path_details(service_id, tenant_id=tenant_id)
    if svc is None:
        return SlaBreachReport(
            service_id=service_id,
            breach=True,
            target_avail_pct=0.0,
            projected_avail_pct=0.0,
            target_latency_ms=None,
            projected_latency_ms=None,
            breached_dimensions=("service_not_found",),
        )

    target_avail = float(svc.get("sla_target_avail") or 99.9)
    target_lat = svc.get("sla_target_latency_ms")
    target_latency_ms = float(target_lat) if target_lat is not None else None

    projected_avail = float(
        after_mutation.get("projected_avail_pct") or target_avail
    )
    projected_lat = after_mutation.get("projected_latency_ms")
    projected_latency_ms = (
        float(projected_lat) if projected_lat is not None else None
    )

    breached: list[str] = []
    if projected_avail < target_avail:
        breached.append("availability")
    if (
        target_latency_ms is not None
        and projected_latency_ms is not None
        and projected_latency_ms > target_latency_ms
    ):
        breached.append("latency")

    return SlaBreachReport(
        service_id=service_id,
        breach=bool(breached),
        target_avail_pct=target_avail,
        projected_avail_pct=projected_avail,
        target_latency_ms=target_latency_ms,
        projected_latency_ms=projected_latency_ms,
        breached_dimensions=tuple(breached),
    )


__all__ = ["reroute_feasibility", "sla_breach_check"]
