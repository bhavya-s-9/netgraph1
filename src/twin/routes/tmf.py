"""TMF-639 / 638 / 629 endpoints.

Reads via Postgres for customers/services and Neo4j for devices/sites.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from src.common.tmf_models import (
    ContactMedium,
    RelatedParty,
    ResourceCharacteristic,
    ResourcePlace,
    ServiceCharacteristic,
    TMF629Customer,
    TMF638Service,
    TMF639Resource,
)
from src.twin.store import get_store
from src.twin.store.postgres_client import get_pg

router = APIRouter(tags=["twin", "tmf"])


# ─── TMF-639 Resource Inventory ─────────────────────────────────────


def _device_to_tmf639(d: dict[str, Any]) -> TMF639Resource:
    """Map a Neo4j Device row → TMF-639 envelope."""
    oper = (d.get("oper_status") or "UP").upper()
    return TMF639Resource(
        id=d["hostname"],
        name=d["hostname"],
        category=str(d.get("role") or ""),
        operational_state="enable" if oper != "DOWN" else "disable",
        resource_status="available" if oper == "UP" else "alarm",
        resource_version=str(d.get("os_version") or ""),
        place=ResourcePlace(id=str(d.get("site") or "")),
        resource_characteristic=[
            ResourceCharacteristic(name="vendor", value=d.get("vendor")),
            ResourceCharacteristic(name="role", value=d.get("role")),
            ResourceCharacteristic(name="bgp_as", value=d.get("bgp_as")),
            ResourceCharacteristic(name="management_ip", value=d.get("management_ip")),
            ResourceCharacteristic(name="loopback_ip", value=d.get("loopback_ip")),
            ResourceCharacteristic(name="tier", value=d.get("tier")),
        ],
        valid_for_start=datetime.now(tz=UTC),
        type_="LogicalResource",
        base_type="Resource",
    )


@router.get("/tmf639/resourceInventoryManagement/v4/resource")
async def tmf639_list(
    limit: int = Query(default=100, ge=1, le=1000),  # noqa: B008
    role: str | None = None,
    site: str | None = None,
    vendor: str | None = None,
) -> list[dict[str, Any]]:
    store = get_store()
    devs = await store.list_devices(role=role, site=site, vendor=vendor, limit=limit)
    return [_device_to_tmf639(d).model_dump(by_alias=True, exclude_none=True) for d in devs]


@router.get("/tmf639/resourceInventoryManagement/v4/resource/{resource_id}")
async def tmf639_get(resource_id: str) -> dict[str, Any]:
    store = get_store()
    device = await store.get_device(resource_id)
    if device is None:
        raise HTTPException(404, {"error": "not_found", "id": resource_id})
    return _device_to_tmf639(device).model_dump(by_alias=True, exclude_none=True)


# ─── TMF-638 Service Inventory ──────────────────────────────────────


def _service_to_tmf638(s: dict[str, Any]) -> TMF638Service:
    return TMF638Service(
        id=s["id"],
        name=f"Service {s['id']}",
        service_type=str(s.get("service_type") or ""),
        state="active" if s.get("current_sla_state") != "breached" else "inactive",
        is_service_enabled=True,
        service_characteristic=[
            ServiceCharacteristic(name="bandwidth_gbps", value=s.get("bandwidth_gbps")),
            ServiceCharacteristic(name="sla_target_avail", value=s.get("sla_target_avail")),
            ServiceCharacteristic(
                name="sla_target_latency_ms", value=s.get("sla_target_latency_ms"),
            ),
            ServiceCharacteristic(name="primary_path", value=s.get("primary_path")),
            ServiceCharacteristic(name="backup_path", value=s.get("backup_path")),
            ServiceCharacteristic(name="ingress_device", value=s.get("ingress_device")),
            ServiceCharacteristic(name="egress_device", value=s.get("egress_device")),
        ],
        related_party=[
            RelatedParty(
                id=str(s["customer_id"]),
                referred_type="Customer",
                role="customer",
            ),
        ] if s.get("customer_id") else [],
        type_="Service",
        base_type="Entity",
    )


@router.get("/tmf638/serviceInventoryManagement/v4/service")
async def tmf638_list(
    limit: int = Query(default=100, ge=1, le=1000),  # noqa: B008
    customer_id: str | None = None,
    device: str | None = None,
) -> list[dict[str, Any]]:
    pg = get_pg()
    services = await pg.list_services(
        customer_id=customer_id, device=device, limit=limit,
    )
    return [
        _service_to_tmf638(s).model_dump(by_alias=True, exclude_none=True)
        for s in services
    ]


@router.get("/tmf638/serviceInventoryManagement/v4/service/{service_id}")
async def tmf638_get(service_id: str) -> dict[str, Any]:
    pg = get_pg()
    service = await pg.get_service(service_id)
    if service is None:
        raise HTTPException(404, {"error": "not_found", "id": service_id})
    return _service_to_tmf638(service).model_dump(by_alias=True, exclude_none=True)


# ─── TMF-629 Customer Inventory ─────────────────────────────────────


def _customer_to_tmf629(c: dict[str, Any]) -> TMF629Customer:
    contact_methods_raw = c.get("contact_methods") or []
    if isinstance(contact_methods_raw, str):
        # JSONB sometimes round-trips as string
        import json
        try:
            contact_methods_raw = json.loads(contact_methods_raw)
        except json.JSONDecodeError:
            contact_methods_raw = []
    contact = []
    for m in contact_methods_raw:
        kind = str(m).lower() if isinstance(m, str) else "email"
        if kind in {"email", "sms", "phone", "voice"}:
            contact.append(ContactMedium.model_validate(
                {"mediumType": kind, "preferred": False},
            ))
    return TMF629Customer(
        id=c["id"],
        name=str(c.get("name") or c["id"]),
        status="active",
        contact_medium=contact,
        characteristic={
            "sla_tier": c.get("sla_tier"),
            "region": c.get("region"),
            "country": c.get("country"),
            "language": c.get("language"),
            "current_nps": c.get("current_nps"),
            "contract_monthly_eur": (
                float(c["contract_monthly_eur"])
                if c.get("contract_monthly_eur") is not None else None
            ),
        },
        type_="Customer",
        base_type="Party",
    )


@router.get("/tmf629/customerManagement/v4/customer")
async def tmf629_list(
    limit: int = Query(default=100, ge=1, le=1000),  # noqa: B008
) -> list[dict[str, Any]]:
    pg = get_pg()
    customers = await pg.list_customers(limit=limit)
    return [
        _customer_to_tmf629(c).model_dump(by_alias=True, exclude_none=True)
        for c in customers
    ]


@router.get("/tmf629/customerManagement/v4/customer/{customer_id}")
async def tmf629_get(customer_id: str) -> dict[str, Any]:
    pg = get_pg()
    customer = await pg.get_customer(customer_id)
    if customer is None:
        raise HTTPException(404, {"error": "not_found", "id": customer_id})
    return _customer_to_tmf629(customer).model_dump(by_alias=True, exclude_none=True)


__all__ = ["router"]
