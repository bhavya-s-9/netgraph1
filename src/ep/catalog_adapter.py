"""EP catalog adapter — `/ep/catalog/*` REST surface.

Round-5 acceptance (5.2): read-only is fine for v2; write-back deferred to v3.

This is a deliberately thin adapter layer that mirrors the same shapes the
Twin catalog already exposes. Why have it at all?

  - It gives agents a stable EP-facing URL that v3 can swap out for an
    actual upstream EP catalog service (Salesforce / Apttus / OBS BSS)
    without touching agent code. Today it reads from the same in-process
    stores; tomorrow it proxies an HTTP call.
  - It enforces the EP-facing CONTRACT, not Netgraph's internal one. If
    Netgraph's catalog grows new internal fields (e.g. test-only debug
    fields), they don't leak into the EP-visible surface.
  - It pins the response shapes so agents can rely on them across the
    v2-to-v3 swap.

Routes:
  GET /ep/catalog/products
  GET /ep/catalog/products/{product_id}
  GET /ep/catalog/pops
  GET /ep/catalog/pops/{pop_id}
  GET /ep/catalog/carriers
  GET /ep/catalog/carriers/{carrier_id}
  GET /ep/catalog/bundles
  GET /ep/catalog/jurisdictions
  GET /ep/health
  GET /health
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, HTTPException

from src.twin.store.bundles import all_bundles
from src.twin.store.catalog import (
    all_carriers,
    all_pop_profiles,
    all_products,
    carrier_by_id,
    pop_profile_by_id,
    product_by_id,
)
from src.twin.store.jurisdictions import all_jurisdictions

router = APIRouter(prefix="/ep/catalog", tags=["ep", "catalog"])


def _serialize_product(p: Any) -> dict[str, Any]:
    """EP-facing product shape. EXCLUDES Netgraph-internal extras (the
    full `extra` blob) so the EP-visible surface stays stable when we
    add internal fields. v3 maps to the upstream catalog's record shape."""
    return {
        "id": p.id,
        "kind": p.kind,
        "family": p.family,
        "pop_eligibility": list(p.pop_eligibility),
        "capacity_grid": [asdict(c) for c in p.capacity_grid],
        "description": p.extra.get("description"),
        "billing_unit": p.extra.get("billing_unit"),
        "minimum_term_months": p.extra.get("minimum_term_months"),
    }


def _serialize_pop(pop: Any) -> dict[str, Any]:
    return {
        "id": pop.id,
        "tier": pop.tier,
        "products_available": list(pop.products_available),
        "cloud_zones_reachable": list(pop.cloud_zones_reachable),
    }


def _serialize_carrier(c: Any) -> dict[str, Any]:
    return {
        "id": c.id,
        "name": c.name,
        "regions": list(c.regions),
        "sla_target_uptime_pct": c.sla_target_uptime_pct,
        "latency_class": c.latency_class,
        "transit_quality": c.transit_quality,
    }


@router.get("/products")
def list_products() -> list[dict[str, Any]]:
    return [_serialize_product(p) for p in all_products()]


@router.get("/products/{product_id}")
def get_product(product_id: str) -> dict[str, Any]:
    try:
        p = product_by_id(product_id)
    except KeyError:
        raise HTTPException(status_code=404, detail=product_id) from None
    return _serialize_product(p)


@router.get("/pops")
def list_pops() -> list[dict[str, Any]]:
    return [_serialize_pop(p) for p in all_pop_profiles()]


@router.get("/pops/{pop_id}")
def get_pop(pop_id: str) -> dict[str, Any]:
    try:
        p = pop_profile_by_id(pop_id)
    except KeyError:
        raise HTTPException(status_code=404, detail=pop_id) from None
    return _serialize_pop(p)


@router.get("/carriers")
def list_carriers() -> list[dict[str, Any]]:
    return [_serialize_carrier(c) for c in all_carriers()]


@router.get("/carriers/{carrier_id}")
def get_carrier(carrier_id: str) -> dict[str, Any]:
    try:
        c = carrier_by_id(carrier_id)
    except KeyError:
        raise HTTPException(status_code=404, detail=carrier_id) from None
    return _serialize_carrier(c)


@router.get("/bundles")
def list_bundles() -> list[dict[str, Any]]:
    return [
        {
            "id": b.id,
            "name": b.name,
            "contents": list(b.contents),
            "discount_pct": b.discount_pct,
            "min_contract_months": b.min_contract_months,
        }
        for b in all_bundles()
    ]


@router.get("/jurisdictions")
def list_jurisdictions() -> list[dict[str, Any]]:
    return [
        {
            "id": j.id,
            "name": j.name,
            "countries": list(j.countries),
            "eligible_carriers": list(j.eligible_carriers),
            "eligible_pops": list(j.eligible_pops),
            "excluded_paths_via": list(j.excluded_paths_via),
            "excluded_cloud_zones": list(j.excluded_cloud_zones),
        }
        for j in all_jurisdictions()
    ]
