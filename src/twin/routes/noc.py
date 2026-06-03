"""NOC-engineer query endpoints.

Per Iter 4 decision #9 — covers everything a NOC engineer would ask
in a typical shift. Each endpoint composes the existing topology +
historian + service queries into a single answer.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from src.twin.forecast import forecast_real, serialize
from src.twin.historian import fetch_history
from src.twin.store import get_store
from src.twin.store.postgres_client import get_pg

router = APIRouter(prefix="/noc", tags=["twin", "noc"])


@router.get("/health-summary")
async def health_summary() -> dict[str, Any]:
    """Overall fleet roll-up — counts of devices, by oper_status, by role."""
    store = get_store()
    devices = await store.list_devices(limit=10_000)
    by_status: dict[str, int] = {}
    by_role: dict[str, int] = {}
    by_vendor: dict[str, int] = {}
    for d in devices:
        by_status[str(d.get("oper_status", "UNKNOWN"))] = (
            by_status.get(str(d.get("oper_status", "UNKNOWN")), 0) + 1
        )
        by_role[str(d.get("role", "UNKNOWN"))] = (
            by_role.get(str(d.get("role", "UNKNOWN")), 0) + 1
        )
        by_vendor[str(d.get("vendor", "UNKNOWN"))] = (
            by_vendor.get(str(d.get("vendor", "UNKNOWN")), 0) + 1
        )
    return {
        "total_devices": len(devices),
        "by_oper_status": by_status,
        "by_role": by_role,
        "by_vendor": by_vendor,
    }


@router.get("/down")
async def devices_down() -> dict[str, Any]:
    """All devices currently DOWN or DEGRADED."""
    store = get_store()
    devices = await store.list_devices(limit=10_000)
    down = [
        d for d in devices
        if d.get("oper_status") not in (None, "UP")
    ]
    return {"count": len(down), "items": down}


@router.get("/top-cpu")
async def top_cpu(
    n: int = Query(default=10, ge=1, le=100),  # noqa: B008
) -> dict[str, Any]:
    """Top N devices by current CPU% (via historian latest sample)."""
    store = get_store()
    devices = await store.list_devices(limit=200)
    results: list[dict[str, Any]] = []
    for d in devices:
        host = d.get("hostname")
        if not host:
            continue
        try:
            hist = await fetch_history(str(host), "cpu_pct", limit=1)
            items = hist.get("items") or []
            if items:
                results.append({
                    "device": host,
                    "role": d.get("role"),
                    "cpu_pct": items[0]["value"],
                })
        except Exception:    # noqa: BLE001 — best-effort across many devices
            continue
    results.sort(key=lambda r: float(r["cpu_pct"]), reverse=True)
    return {"count": len(results[:n]), "items": results[:n]}


@router.get("/customers-on-device/{hostname}")
async def customers_on_device(hostname: str) -> dict[str, Any]:
    """Customers whose service primary_path includes `hostname`."""
    store = get_store()
    device = await store.get_device(hostname)
    if device is None:
        raise HTTPException(404, {"error": "unknown_device", "device": hostname})
    pg = get_pg()
    services = await pg.list_services(device=hostname, limit=10_000)
    customer_ids = {s["customer_id"] for s in services if s.get("customer_id")}
    customers: list[dict[str, Any]] = []
    revenue = 0.0
    for cid in customer_ids:
        cust = await pg.get_customer(cid)
        if cust is None:
            continue
        revenue += float(cust.get("contract_monthly_eur") or 0.0)
        customers.append({
            "id": cust["id"],
            "name": cust["name"],
            "sla_tier": cust.get("sla_tier"),
        })
    return {
        "device": hostname,
        "customer_count": len(customers),
        "service_count": len(services),
        "monthly_revenue_at_risk_eur": round(revenue, 2),
        "customers": customers,
    }


@router.get("/services-traversing/{hostname}")
async def services_traversing(hostname: str) -> dict[str, Any]:
    pg = get_pg()
    services = await pg.list_services(device=hostname, limit=10_000)
    return {"device": hostname, "count": len(services), "items": services}


@router.get("/predict/{hostname}")
async def predict_breach(
    hostname: str,
    metric: str = Query(default="cpu_pct"),  # noqa: B008
) -> dict[str, Any]:
    """Will this device breach? When?"""
    forecast = await forecast_real(hostname, metric)
    return serialize(forecast)


@router.get("/site-rollup/{site_id}")
async def site_rollup(site_id: str) -> dict[str, Any]:
    """One-shot site dashboard: devices, status counts, customer impact."""
    store = get_store()
    site = await store.get_site(site_id)
    if site is None:
        raise HTTPException(404, {"error": "unknown_site", "site_id": site_id})
    devices = await store.list_devices(site=site_id, limit=10_000)
    down = [d for d in devices if d.get("oper_status") not in (None, "UP")]
    return {
        "site": site,
        "device_count": len(devices),
        "devices_down": len(down),
        "devices": devices,
    }


__all__ = ["router"]
