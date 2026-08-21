"""In-process EP catalog client — the adapter contract agents go through.

Audit #6 — agents previously imported `from src.twin.store.catalog import
all_products`, which is a direct file-read into Netgraph's INTERNAL store.
The Phase-5 exit criterion is "Feasibility Agent answers catalog questions
via the adapter, not direct file reads."

This module exposes the EP-facing catalog SHAPES (matching
src/ep/catalog_adapter.py's response formats). In v2 it calls the adapter
functions directly in-process — no HTTP overhead. In v3 it becomes an
httpx client to the catalog_adapter REST endpoint. Agents import from
here and DON'T import from src.twin.store.catalog directly.
"""

from __future__ import annotations

from typing import Any

from src.ep.catalog_adapter import (
    _serialize_carrier,
    _serialize_pop,
    _serialize_product,
)


def list_products() -> list[dict[str, Any]]:
    from src.twin.store.catalog import all_products
    return [_serialize_product(p) for p in all_products()]


def get_product(product_id: str) -> dict[str, Any] | None:
    from src.twin.store.catalog import product_by_id
    try:
        return _serialize_product(product_by_id(product_id))
    except KeyError:
        return None


def list_pops() -> list[dict[str, Any]]:
    from src.twin.store.catalog import all_pop_profiles
    return [_serialize_pop(p) for p in all_pop_profiles()]


def get_pop(pop_id: str) -> dict[str, Any] | None:
    from src.twin.store.catalog import pop_profile_by_id
    try:
        return _serialize_pop(pop_profile_by_id(pop_id))
    except KeyError:
        return None


def list_carriers() -> list[dict[str, Any]]:
    from src.twin.store.catalog import all_carriers
    return [_serialize_carrier(c) for c in all_carriers()]
