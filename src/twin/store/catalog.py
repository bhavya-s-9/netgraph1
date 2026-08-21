"""Catalog reader — products + carriers from data/catalog_v2.yaml."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from src.sim.topology.sites import ALL_SITES

_CATALOG_YAML = Path(__file__).resolve().parents[3] / "data" / "catalog_v2.yaml"


@dataclass(frozen=True, slots=True)
class CapacityOption:
    tier: str
    price_eur_month: float
    lead_days: int


@dataclass(frozen=True, slots=True)
class Product:
    id: str
    kind: str
    family: str
    pop_eligibility: tuple[str, ...]
    capacity_grid: tuple[CapacityOption, ...]
    extra: dict[str, Any]


@dataclass(frozen=True, slots=True)
class Carrier:
    id: str
    name: str
    regions: tuple[str, ...]
    sla_target_uptime_pct: float
    latency_class: str
    transit_quality: str = "standard"


@dataclass(frozen=True, slots=True)
class PopProfile:
    id: str
    tier: int
    products_available: tuple[str, ...]
    cloud_zones_reachable: tuple[str, ...]


@lru_cache(maxsize=1)
def _load() -> tuple[tuple[Product, ...], tuple[Carrier, ...], tuple[PopProfile, ...]]:
    raw = yaml.safe_load(_CATALOG_YAML.read_text(encoding="utf-8"))
    all_pop_ids = tuple(s.id for s in ALL_SITES)
    products: list[Product] = []
    for r in raw["products"]:
        pop_elig = r.get("pop_eligibility")
        if pop_elig == "ALL":
            pops = all_pop_ids
        else:
            pops = tuple(pop_elig)
        capacity = tuple(
            CapacityOption(
                tier=str(c["tier"]),
                price_eur_month=float(c["price_eur_month"]),
                lead_days=int(c["lead_days"]),
            )
            for c in r["capacity_grid"]
        )
        extra = {k: v for k, v in r.items()
                 if k not in {"id", "kind", "family", "pop_eligibility", "capacity_grid"}}
        products.append(
            Product(
                id=r["id"],
                kind=r["kind"],
                family=r["family"],
                pop_eligibility=pops,
                capacity_grid=capacity,
                extra=extra,
            )
        )
    carriers = tuple(
        Carrier(
            id=r["id"],
            name=r["name"],
            regions=tuple(r["regions"]),
            sla_target_uptime_pct=float(r["sla_target_uptime_pct"]),
            latency_class=r["latency_class"],
            transit_quality=r.get("transit_quality", "standard"),
        )
        for r in raw["carriers"]
    )
    pop_profiles = tuple(
        PopProfile(
            id=r["id"],
            tier=int(r["tier"]),
            products_available=tuple(r.get("products_available") or ()),
            cloud_zones_reachable=tuple(r.get("cloud_zones_reachable") or ()),
        )
        for r in (raw.get("pops") or [])
    )
    return tuple(products), carriers, pop_profiles


def all_products() -> tuple[Product, ...]:
    return _load()[0]


def all_carriers() -> tuple[Carrier, ...]:
    return _load()[1]


def all_pop_profiles() -> tuple[PopProfile, ...]:
    return _load()[2]


def pop_profile_by_id(pop_id: str) -> PopProfile | None:
    for p in all_pop_profiles():
        if p.id == pop_id:
            return p
    return None


def product_by_id(product_id: str) -> Product:
    for p in all_products():
        if p.id == product_id:
            return p
    raise KeyError(f"unknown product: {product_id!r}")


def carrier_by_id(carrier_id: str) -> Carrier:
    for c in all_carriers():
        if c.id == carrier_id:
            return c
    raise KeyError(f"unknown carrier: {carrier_id!r}")


def products_at_pop(pop_id: str) -> tuple[Product, ...]:
    return tuple(p for p in all_products() if pop_id in p.pop_eligibility)


__all__ = [
    "CapacityOption",
    "Carrier",
    "PopProfile",
    "Product",
    "all_carriers",
    "all_pop_profiles",
    "all_products",
    "carrier_by_id",
    "pop_profile_by_id",
    "product_by_id",
    "products_at_pop",
]
