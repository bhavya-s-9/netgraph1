"""Sim EP catalog stub — what the real EP catalog API would return in v3."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, HTTPException

from src.twin.store.catalog import (
    all_carriers,
    all_pop_profiles,
    all_products,
    pop_profile_by_id,
    product_by_id,
)

router = APIRouter(prefix="/sim/ep/catalog", tags=["sim", "ep_catalog"])


@router.get("/products")
def list_products() -> list[dict[str, Any]]:
    return [
        {
            "id": p.id, "kind": p.kind, "family": p.family,
            "pop_eligibility": list(p.pop_eligibility),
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
    return asdict(profile)


@router.get("/carriers")
def list_carriers() -> list[dict[str, Any]]:
    return [asdict(c) for c in all_carriers()]
