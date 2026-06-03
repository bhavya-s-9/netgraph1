"""Iter 11 C8/C9 — service path + customer impact endpoints.

C8 GET /twin/services/{id}/path  — ordered interface list (A6 fold-in)
C9 GET /twin/customer-impact/{service_id}?scenario=worst
      — Customer-Ops-renderer payload (per-service severity row)
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query

from src.twin.algorithms import impact_for, sla_breach_check
from src.twin.store.postgres_client import get_pg

router = APIRouter(prefix="/twin", tags=["twin", "iter11"])


@router.get("/services/{service_id}/path")
async def get_service_path(service_id: str) -> dict[str, Any]:
    pg = get_pg()
    svc = await pg.get_service(service_id)
    if svc is None:
        raise HTTPException(
            404, {"error": "unknown_service", "service_id": service_id}
        )
    # A6 — interface-level path lives on `service_path`; device-level on
    # `primary_path`. Surface both so callers can render whichever they need.
    return {
        "service_id": service_id,
        "customer_id": svc.get("customer_id"),
        "service_type": svc.get("service_type"),
        "service_class": svc.get("service_class"),
        "bandwidth_gbps": svc.get("bandwidth_gbps"),
        "ingress_device": svc.get("ingress_device"),
        "egress_device": svc.get("egress_device"),
        "primary_path_devices": svc.get("primary_path") or [],
        "backup_path_devices": svc.get("backup_path") or [],
        "service_path_interfaces": svc.get("service_path") or [],
        "sla_target_avail": svc.get("sla_target_avail"),
        "sla_target_latency_ms": svc.get("sla_target_latency_ms"),
    }


@router.get("/customer-impact/{service_id}")
async def get_customer_impact(
    service_id: str,
    scenario: Annotated[Literal["worst", "normal"], Query()] = "worst",
) -> dict[str, Any]:
    pg = get_pg()
    svc = await pg.get_service(service_id)
    if svc is None:
        raise HTTPException(
            404, {"error": "unknown_service", "service_id": service_id}
        )
    customer = (
        await pg.get_customer(svc["customer_id"]) if svc.get("customer_id") else None
    )
    svc_class = svc.get("service_class") or ""
    try:
        rule = impact_for(svc_class).to_dict() if svc_class else None
    except KeyError:
        rule = None
    breach = await sla_breach_check(service_id, {})
    severity = (
        "CRITICAL" if breach.breach or scenario == "worst" and rule is not None
        else "WARN" if rule is None
        else "OK"
    )
    return {
        "service_id": service_id,
        "scenario": scenario,
        "service_class": svc_class,
        "service_class_rule": rule,
        "customer": (
            {
                "id": customer["id"], "name": customer["name"],
                "sla_tier": customer.get("sla_tier"),
                "contract_monthly_eur": float(
                    customer.get("contract_monthly_eur") or 0.0
                ),
            }
            if customer else None
        ),
        "sla_breach": breach.to_dict(),
        "impact_severity": severity,
    }


__all__ = ["router"]
