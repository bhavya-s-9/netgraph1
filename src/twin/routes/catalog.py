"""Twin catalog read routes — products, POPs, carriers, bundles, jurisdictions."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, HTTPException

from src.twin.store.bundles import all_bundles, bundle_by_id
from src.twin.store.catalog import (
    all_carriers,
    all_pop_profiles,
    all_products,
    carrier_by_id,
    pop_profile_by_id,
    product_by_id,
    products_at_pop,
)
from src.twin.store.jurisdictions import all_jurisdictions, jurisdiction_by_id

router = APIRouter(prefix="/twin/catalog", tags=["twin", "catalog"])


@router.get("/products")
def list_products() -> list[dict[str, Any]]:
    return [
        {
            "id": p.id, "kind": p.kind, "family": p.family,
            "pop_eligibility": list(p.pop_eligibility),
            "capacity_grid": [asdict(c) for c in p.capacity_grid],
            **p.extra,
        }
        for p in all_products()
    ]


@router.get("/products/{product_id}")
def get_product(product_id: str) -> dict[str, Any]:
    try:
        p = product_by_id(product_id)
    except KeyError:
        raise HTTPException(status_code=404, detail=product_id) from None
    return {
        "id": p.id, "kind": p.kind, "family": p.family,
        "pop_eligibility": list(p.pop_eligibility),
        "capacity_grid": [asdict(c) for c in p.capacity_grid],
        **p.extra,
    }


@router.get("/pops")
def list_pops() -> list[dict[str, Any]]:
    return [asdict(p) for p in all_pop_profiles()]


@router.get("/pops/{pop_id}")
def get_pop(pop_id: str) -> dict[str, Any]:
    profile = pop_profile_by_id(pop_id)
    if profile is None:
        raise HTTPException(status_code=404, detail=pop_id)
    return {
        **asdict(profile),
        "products_sellable": [p.id for p in products_at_pop(pop_id)],
    }


@router.get("/carriers")
def list_carriers() -> list[dict[str, Any]]:
    return [asdict(c) for c in all_carriers()]


@router.get("/carriers/{carrier_id}")
def get_carrier(carrier_id: str) -> dict[str, Any]:
    try:
        return asdict(carrier_by_id(carrier_id))
    except KeyError:
        raise HTTPException(status_code=404, detail=carrier_id) from None


@router.get("/bundles")
def list_bundles() -> list[dict[str, Any]]:
    return [asdict(b) for b in all_bundles()]


@router.get("/bundles/{bundle_id}")
def get_bundle(bundle_id: str) -> dict[str, Any]:
    try:
        return asdict(bundle_by_id(bundle_id))
    except KeyError:
        raise HTTPException(status_code=404, detail=bundle_id) from None


@router.get("/jurisdictions")
def list_jurisdictions() -> list[dict[str, Any]]:
    return [asdict(j) for j in all_jurisdictions()]


@router.get("/jurisdictions/{jurisdiction_id}")
def get_jurisdiction(jurisdiction_id: str) -> dict[str, Any]:
    try:
        return asdict(jurisdiction_by_id(jurisdiction_id))
    except KeyError:
        raise HTTPException(status_code=404, detail=jurisdiction_id) from None
