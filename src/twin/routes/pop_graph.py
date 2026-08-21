"""POP-level topology view for the city-wise canvas in the UI.

Returns one node per site (POP) with the metadata the UI needs to render
a hover-info / blast-radius / drill-down style topology:
  - geo (lat/lon for map-style layout)
  - device + customer + service counts touching this POP
  - max link utilisation
  - blast-radius score (tier x MRC x SLA-tightness, sum over services)
  - aggregated POP-to-POP edges with capacity + max util + carrier mix

Plus a `/{pop_id}/detail` endpoint that drills into the devices, internal
links, customers, and services for a single POP -- powering the side
panel + the in-place drill-down.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, HTTPException

from src.agents.mitigation.blast_radius import (
    AffectedService,
    rank_blast_radius,
)
from src.sim.topology.sites import ALL_SITES
from src.solver.capacity_book import book as capacity_book
from src.twin.store.neo4j_client import client as neo4j_client
from src.twin.store.postgres_client import client as pg_client

router = APIRouter(prefix="/twin/topology", tags=["twin", "topology", "pop-graph"])


def _site_by_pop() -> dict[str, Any]:
    return {s.id: s for s in ALL_SITES}


def _device_pop(hostname: str, fallback_pop: str | None = None) -> str:
    """POP id for a device: BRANCH_CE homes to a POP, others embed it
    in their hostname prefix (e.g. PAR-PE_VPN-01 -> PAR)."""
    if fallback_pop:
        return fallback_pop
    return hostname.split("-", 1)[0]


def _link_util_pct(link_id: str, capacity_gbps: float) -> float:
    if capacity_gbps <= 0:
        return 0.0
    committed = capacity_book().committed_total_all_tenants(link_id)
    return round(min(100.0, 100.0 * committed / capacity_gbps), 1)


@router.get("/pop-graph")
def pop_graph() -> dict[str, Any]:
    topology = neo4j_client().topology
    if topology is None:
        return {"pops": [], "edges": []}

    sites = _site_by_pop()
    devices = topology.devices
    links = topology.links
    services = list(pg_client()._services.values())  # noqa: SLF001
    customers_by_id = {c.id: c for c in pg_client().list_customers(limit=100_000)}

    # Index: pop -> {devices, max_util}
    pop_devices: dict[str, list[str]] = defaultdict(list)
    for d in devices:
        pop = _device_pop(d.hostname, getattr(d, "homes_to_pop", None) or d.site_id)
        pop_devices[pop].append(d.hostname)
    device_to_pop = {h: pop for pop, hs in pop_devices.items() for h in hs}

    # Per-pop service + customer aggregations from service paths.
    pop_services: dict[str, set[str]] = defaultdict(set)
    pop_customers: dict[str, set[str]] = defaultdict(set)
    pop_bandwidth: dict[str, float] = defaultdict(float)
    pop_affected: dict[str, list[AffectedService]] = defaultdict(list)
    for s in services:
        seen_pops: set[str] = set()
        for hop in s.service_path:
            host = hop[0] if isinstance(hop, (list, tuple)) else hop
            pop = device_to_pop.get(host)
            if pop:
                seen_pops.add(pop)
        for pop in seen_pops:
            pop_services[pop].add(s.id)
            pop_customers[pop].add(s.customer_id)
            pop_bandwidth[pop] += s.bandwidth_gbps
            cust = customers_by_id.get(s.customer_id)
            tier = cust.tier if cust else "standard"
            pop_affected[pop].append(
                AffectedService(
                    service_id=s.id,
                    customer_id=s.customer_id,
                    tier=tier,
                    monthly_charge_eur=s.monthly_recurring_charge_eur,
                    sla_availability_target=(
                        s.contracted_sla.availability_pct_monthly or 0.99
                    ),
                    service_class=s.service_class,
                )
            )

    # Per-pop max utilisation and aggregated inter-pop edges.
    pop_max_util: dict[str, float] = defaultdict(float)
    inter_edges: dict[tuple[str, str], dict[str, Any]] = {}
    for l in links:
        pop_a = device_to_pop.get(l.a)
        pop_b = device_to_pop.get(l.b)
        util = _link_util_pct(l.link_id, l.capacity_gbps)
        if pop_a:
            pop_max_util[pop_a] = max(pop_max_util[pop_a], util)
        if pop_b:
            pop_max_util[pop_b] = max(pop_max_util[pop_b], util)
        if not pop_a or not pop_b or pop_a == pop_b:
            continue
        key = tuple(sorted([pop_a, pop_b]))
        agg = inter_edges.setdefault(
            key,
            {
                "a": key[0], "b": key[1],
                "link_count": 0,
                "total_capacity_gbps": 0.0,
                "max_utilisation_pct": 0.0,
                "carriers": set(),
                "link_types": set(),
            },
        )
        agg["link_count"] += 1
        agg["total_capacity_gbps"] += l.capacity_gbps
        agg["max_utilisation_pct"] = max(agg["max_utilisation_pct"], util)
        if l.carrier_id:
            agg["carriers"].add(l.carrier_id)
        if l.link_type:
            agg["link_types"].add(l.link_type)

    nodes: list[dict[str, Any]] = []
    for pop_id, hostnames in pop_devices.items():
        site = sites.get(pop_id)
        blast = rank_blast_radius(pop_affected.get(pop_id, []))
        blast_score = round(sum(b.score for b in blast), 1)
        nodes.append(
            {
                "id": pop_id,
                "city": site.city if site else pop_id,
                "country": site.country if site else None,
                "region": site.region if site else None,
                "lat": site.lat if site else None,
                "lon": site.lon if site else None,
                "tier": site.tier if site else None,
                "device_count": len(hostnames),
                "service_count": len(pop_services.get(pop_id, set())),
                "customer_count": len(pop_customers.get(pop_id, set())),
                "total_bandwidth_gbps": round(pop_bandwidth.get(pop_id, 0.0), 1),
                "max_link_utilisation_pct": round(pop_max_util.get(pop_id, 0.0), 1),
                "blast_radius_score": blast_score,
                "severity": _severity(pop_max_util.get(pop_id, 0.0)),
            }
        )

    edges: list[dict[str, Any]] = []
    for agg in inter_edges.values():
        edges.append({
            "a": agg["a"],
            "b": agg["b"],
            "link_count": agg["link_count"],
            "total_capacity_gbps": round(agg["total_capacity_gbps"], 1),
            "max_utilisation_pct": round(agg["max_utilisation_pct"], 1),
            "carriers": sorted(agg["carriers"]),
            "link_types": sorted(agg["link_types"]),
            "severity": _severity(agg["max_utilisation_pct"]),
        })

    nodes.sort(key=lambda n: (-n["blast_radius_score"], n["id"]))
    return {"pops": nodes, "edges": edges}


@router.get("/pop/{pop_id}/detail")
def pop_detail(pop_id: str) -> dict[str, Any]:
    topology = neo4j_client().topology
    if topology is None:
        raise HTTPException(status_code=404, detail="topology not loaded")
    sites = _site_by_pop()
    if pop_id not in sites:
        raise HTTPException(status_code=404, detail=f"unknown pop {pop_id!r}")
    site = sites[pop_id]

    pop_devices_list = []
    pop_hostnames: set[str] = set()
    for d in topology.devices:
        pop = _device_pop(d.hostname, getattr(d, "homes_to_pop", None) or d.site_id)
        if pop == pop_id:
            pop_hostnames.add(d.hostname)
            pop_devices_list.append({
                "hostname": d.hostname,
                "role": d.role,
                "vendor": d.vendor,
                "site_id": d.site_id,
            })

    internal_links = []
    external_links = []
    for l in topology.links:
        a_in = l.a in pop_hostnames
        b_in = l.b in pop_hostnames
        if not (a_in or b_in):
            continue
        util = _link_util_pct(l.link_id, l.capacity_gbps)
        row = {
            "link_id": l.link_id,
            "a": l.a, "b": l.b,
            "link_type": l.link_type,
            "link_role": l.link_role,
            "capacity_gbps": l.capacity_gbps,
            "utilisation_pct": util,
            "carrier_id": l.carrier_id,
            "severity": _severity(util),
        }
        (internal_links if (a_in and b_in) else external_links).append(row)

    services_here: list[dict[str, Any]] = []
    customers_here: dict[str, dict[str, Any]] = {}
    customers_by_id = {c.id: c for c in pg_client().list_customers(limit=100_000)}
    for s in pg_client()._services.values():  # noqa: SLF001
        touches = any(
            (hop[0] if isinstance(hop, (list, tuple)) else hop) in pop_hostnames
            for hop in s.service_path
        )
        if not touches:
            continue
        cust = customers_by_id.get(s.customer_id)
        services_here.append({
            "id": s.id,
            "customer_id": s.customer_id,
            "customer_name": cust.name if cust else s.customer_id,
            "service_class": s.service_class,
            "bandwidth_gbps": s.bandwidth_gbps,
            "endpoint_a_pop": s.endpoint_a_pop,
            "endpoint_b_pop": s.endpoint_b_pop,
            "monthly_recurring_charge_eur": s.monthly_recurring_charge_eur,
        })
        entry = customers_here.setdefault(s.customer_id, {
            "id": s.customer_id,
            "name": cust.name if cust else s.customer_id,
            "tier": cust.tier if cust else "standard",
            "service_count": 0,
            "total_bandwidth_gbps": 0.0,
            "total_monthly_eur": 0.0,
        })
        entry["service_count"] += 1
        entry["total_bandwidth_gbps"] += s.bandwidth_gbps
        entry["total_monthly_eur"] += s.monthly_recurring_charge_eur

    # Sort: highest-monthly customers first, biggest services first.
    customers_list = sorted(
        customers_here.values(), key=lambda c: -c["total_monthly_eur"],
    )
    services_here.sort(key=lambda s: -s["bandwidth_gbps"])

    return {
        "pop": {
            "id": site.id, "city": site.city, "country": site.country,
            "region": site.region, "lat": site.lat, "lon": site.lon,
            "tier": site.tier, "timezone": site.timezone,
        },
        "device_count": len(pop_devices_list),
        "devices": pop_devices_list,
        "internal_links": internal_links,
        "external_links": external_links,
        "customers": customers_list,
        "services": services_here[:500],  # cap for UI
        "service_count": len(services_here),
    }


def _severity(util_pct: float) -> str:
    if util_pct >= 85:
        return "critical"
    if util_pct >= 65:
        return "warn"
    return "good"
