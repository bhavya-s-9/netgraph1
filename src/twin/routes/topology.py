"""Topology query endpoints.

Maps onto `docs_netgraph/09-api_reference.md` § Twin topology queries.
All reads go through the Neo4j store.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from src.twin.enrichment import coverage_class_for, fetch_weather
from src.twin.store import get_store

router = APIRouter(prefix="/topology", tags=["twin", "topology"])


@router.get("/neighbors/{hostname}")
async def neighbours(
    hostname: str,
    depth: int = Query(default=1, ge=1, le=5),  # noqa: B008
) -> dict[str, Any]:
    store = get_store()
    result = await store.neighbours(hostname, depth=depth)
    return {"hostname": hostname, "depth": depth, "count": len(result), "items": result}


@router.get("/resolve-ip/{ip}")
async def resolve_ip(ip: str) -> dict[str, Any]:
    store = get_store()
    host = await store.resolve_ip(ip)
    if host is None:
        raise HTTPException(404, {"error": "unknown_ip", "ip": ip})
    return {"ip": ip, "hostname": host}


@router.get("/impact/{hostname}")
async def impact(hostname: str) -> dict[str, Any]:
    """Blast radius: services + customers + revenue.

    Iter 4 returns: direct neighbours, services that traverse the device
    (via Postgres `services.primary_path`), and the revenue-at-risk sum.
    """
    from src.twin.store.postgres_client import get_pg

    store = get_store()
    device = await store.get_device(hostname)
    if device is None:
        raise HTTPException(
            404, {"error": "unknown_device", "device": hostname},
        )
    neighbours_list = await store.neighbours(hostname, depth=1)
    pg = get_pg()
    services = await pg.list_services(device=hostname, limit=10_000)
    customer_ids = list({s["customer_id"] for s in services if s.get("customer_id")})
    customers_map = await pg.get_customers_by_ids(customer_ids)
    revenue_at_risk = 0.0
    customer_list: list[dict[str, Any]] = []
    for cust in customers_map.values():
        revenue_at_risk += float(cust.get("contract_monthly_eur") or 0.0)
        customer_list.append({
            "id": cust["id"],
            "name": cust["name"],
            "sla_tier": cust.get("sla_tier"),
            "contract_monthly_eur": float(cust.get("contract_monthly_eur") or 0.0),
        })
    return {
        "device": hostname,
        "oper_status": device.get("oper_status"),
        "role": device.get("role"),
        "site": device.get("site"),
        "neighbour_count": len(neighbours_list),
        "service_count": len(services),
        "customer_count": len(customer_list),
        "revenue_at_risk_monthly_eur": round(revenue_at_risk, 2),
        "customers": customer_list[:50],
    }


@router.get("/site/{site_id}")
async def site_detail(site_id: str) -> dict[str, Any]:
    """Site with weather + coverage enrichment."""
    store = get_store()
    site = await store.get_site(site_id)
    if site is None:
        raise HTTPException(404, {"error": "unknown_site", "site_id": site_id})
    coverage = coverage_class_for(site_id) or site.get("coverage_class")
    weather = await fetch_weather(site_id)
    return {
        **site,
        "coverage_class": coverage,
        "weather": weather.to_dict() if weather else None,
    }


@router.get("/sites")
async def list_sites() -> dict[str, Any]:
    store = get_store()
    sites = await store.list_sites()
    return {"count": len(sites), "items": sites}


@router.get("/paths/{src}/{dst}")
async def paths(src: str, dst: str) -> dict[str, Any]:
    store = get_store()
    path = await store.shortest_path(src, dst)
    if path is None:
        return {"src": src, "dst": dst, "path": None}
    return {"src": src, "dst": dst, "path": path, "hop_count": len(path) - 1}


@router.get("/alternates/{src}/{dst}")
async def alternates(
    src: str,
    dst: str,
    k: int = Query(default=3, ge=1, le=8),  # noqa: B008
) -> dict[str, Any]:
    store = get_store()
    paths_found = await store.alternate_paths(src, dst, k=k)
    return {
        "src": src, "dst": dst, "k": k,
        "count": len(paths_found),
        "items": paths_found,
    }


@router.get("/devices")
async def list_devices(
    role: str | None = None,
    site: str | None = None,
    vendor: str | None = None,
    limit: int = Query(default=100, ge=1, le=10_000),  # noqa: B008
) -> dict[str, Any]:
    store = get_store()
    devs = await store.list_devices(role=role, site=site, vendor=vendor, limit=limit)
    return {"count": len(devs), "items": devs}


@router.get("/device/{hostname}")
async def get_device(hostname: str) -> dict[str, Any]:
    store = get_store()
    device = await store.get_device(hostname)
    if device is None:
        raise HTTPException(404, {"error": "unknown_device", "device": hostname})
    links = await store.links_of(hostname)
    return {**device, "links": links}


@router.get("/links")
async def list_links(
    link_type: str | None = None,
    site: str | None = None,
    region: str | None = None,
    flex_algo_id: int | None = None,
    sr_policy_id: str | None = None,
    oper_status: str | None = None,
    limit: int = Query(default=5000, ge=1, le=20_000),  # noqa: B008
    offset: int = Query(default=0, ge=0),  # noqa: B008
) -> dict[str, Any]:
    """Iter 10 backlog — aggregate :CONNECTED_TO scan.

    The Operator Console Map tab and any cross-cutting view (e.g.
    blast-radius, capacity heatmap) previously walked
    ``/topology/device/{h}`` per device to assemble the link set, costing
    one Neo4j round-trip per node. This endpoint returns the entire edge
    set in a single query, deduplicated (each undirected edge appears
    exactly once with lex-smaller endpoint as ``device_a``).

    Filters: ``link_type``, ``site``, ``region``, ``flex_algo_id``,
    ``sr_policy_id``, ``oper_status``. All optional; combinable.
    """
    store = get_store()
    items = await store.list_all_links(
        link_type=link_type,
        site=site,
        region=region,
        flex_algo_id=flex_algo_id,
        sr_policy_id=sr_policy_id,
        oper_status=oper_status,
        limit=limit,
        offset=offset,
    )
    total = await store.count_all_links(
        link_type=link_type,
        site=site,
        region=region,
        flex_algo_id=flex_algo_id,
        sr_policy_id=sr_policy_id,
        oper_status=oper_status,
    )
    return {"total": total, "count": len(items), "items": items}


__all__ = ["router"]
