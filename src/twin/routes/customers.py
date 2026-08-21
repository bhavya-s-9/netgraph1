"""Twin customer + service read routes."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, HTTPException

from src.twin.store.postgres_client import client as pg_client

router = APIRouter(prefix="/twin", tags=["twin", "customers"])


@router.get("/customers")
def list_customers(limit: int = 100, offset: int = 0) -> list[dict[str, Any]]:
    return [asdict(c) for c in pg_client().list_customers(limit=limit, offset=offset)]


@router.get("/customers/{customer_id}")
def get_customer(customer_id: str) -> dict[str, Any]:
    c = pg_client().get_customer(customer_id)
    if c is None:
        raise HTTPException(status_code=404, detail=customer_id)
    return asdict(c)


@router.get("/customers/{customer_id}/services")
def list_services_for_customer(customer_id: str) -> list[dict[str, Any]]:
    if pg_client().get_customer(customer_id) is None:
        raise HTTPException(status_code=404, detail=customer_id)
    return [asdict(s) for s in pg_client().list_services_for_customer(customer_id)]


@router.get("/services")
def list_services(
    limit: int = 200,
    offset: int = 0,
    customer_id: str | None = None,
    q: str | None = None,
) -> list[dict[str, Any]]:
    """Browseable service catalog -- powers the Post-Sales dropdown picker.

    Filters: `customer_id` (exact), `q` (substring across id / customer_id /
    product_id, case-insensitive). Defaults to a generous limit so the UI
    can show everything in one shot for the v2 seed (~hundreds of services).
    """
    all_services = list(pg_client()._services.values())  # noqa: SLF001
    if customer_id:
        all_services = [s for s in all_services if s.customer_id == customer_id]
    if q:
        needle = q.lower()
        all_services = [
            s for s in all_services
            if needle in s.id.lower()
            or needle in (s.customer_id or "").lower()
            or needle in (getattr(s, "product_id", "") or "").lower()
        ]
    page = all_services[offset:offset + limit]
    return [asdict(s) for s in page]


@router.get("/services/{service_id}")
def get_service(service_id: str) -> dict[str, Any]:
    s = pg_client().get_service(service_id)
    if s is None:
        raise HTTPException(status_code=404, detail=service_id)
    return asdict(s)


@router.get("/services/{service_id}/path")
def get_service_path(service_id: str) -> list[dict[str, str]]:
    s = pg_client().get_service(service_id)
    if s is None:
        raise HTTPException(status_code=404, detail=service_id)
    return [{"device": h[0], "interface": h[1]} for h in s.service_path]
