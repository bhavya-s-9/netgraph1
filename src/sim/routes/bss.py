"""BSS / CRM endpoints. Per `docs_netgraph/09-api_reference.md`."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from src.sim.state import get_state

router = APIRouter(prefix="/bss", tags=["bss"])


def _customer_dict(c) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    return {
        "id": c.id,
        "name": c.name,
        "region": c.region,
        "country": c.country,
        "language": c.language,
        "sla_tier": c.sla_tier,
        "contact_methods": list(c.contact_methods),
        "contract_state": c.contract_state,
        "current_nps": c.current_nps,
        "contract_monthly_eur": c.contract_monthly_eur,
    }


def _service_dict(s) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    return {
        "id": s.id,
        "customer_id": s.customer_id,
        "service_type": s.service_type,
        "bandwidth_gbps": s.bandwidth_gbps,
        "sla_target_avail": s.sla_target_avail,
        "sla_target_latency_ms": s.sla_target_latency_ms,
        "current_sla_state": s.current_sla_state,
        "primary_path": list(s.primary_path),
        "backup_path": list(s.backup_path) if s.backup_path else None,
        "ingress_device": s.ingress_device,
        "egress_device": s.egress_device,
    }


@router.get("/customers")
async def list_customers(
    region: str | None = None,
    sla_tier: str | None = None,
    limit: int = 200,
    offset: int = 0,
) -> dict[str, Any]:
    state = get_state()
    if state is None:
        raise HTTPException(503, "sim not ready")
    items = list(state.bss.customers)
    if region:
        items = [c for c in items if c.region == region]
    if sla_tier:
        items = [c for c in items if c.sla_tier == sla_tier]
    total = len(items)
    page = items[offset : offset + limit]
    return {"total": total, "items": [_customer_dict(c) for c in page]}


@router.get("/customers/{customer_id}")
async def get_customer(customer_id: str) -> dict[str, Any]:
    state = get_state()
    if state is None:
        raise HTTPException(503, "sim not ready")
    c = state.bss.customers_by_id.get(customer_id)
    if c is None:
        raise HTTPException(404, "customer_not_found")
    return _customer_dict(c)


@router.get("/customers/{customer_id}/services")
async def services_for_customer(customer_id: str) -> dict[str, Any]:
    state = get_state()
    if state is None:
        raise HTTPException(503, "sim not ready")
    if customer_id not in state.bss.customers_by_id:
        raise HTTPException(404, "customer_not_found")
    services = [s for s in state.bss.services if s.customer_id == customer_id]
    return {"total": len(services), "items": [_service_dict(s) for s in services]}


@router.get("/services/{service_id}")
async def get_service(service_id: str) -> dict[str, Any]:
    state = get_state()
    if state is None:
        raise HTTPException(503, "sim not ready")
    s = state.bss.services_by_id.get(service_id)
    if s is None:
        raise HTTPException(404, "service_not_found")
    return _service_dict(s)


@router.get("/services/affected-by/{device}")
async def services_affected_by(device: str) -> dict[str, Any]:
    state = get_state()
    if state is None:
        raise HTTPException(503, "sim not ready")
    matches = [
        s for s in state.bss.services
        if device in s.primary_path or (s.backup_path and device in s.backup_path)
    ]
    return {"total": len(matches), "items": [_service_dict(s) for s in matches]}


__all__ = ["router"]
