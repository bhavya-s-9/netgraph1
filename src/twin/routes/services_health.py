"""Twin route — per-service health read endpoints.

Reads from the shared `service_health` store; writes are owned by the
prober (`src/napi/read/probe_scheduler.py`). Audit gap #30 — accepts
`X-Tenant-Id` to scope reads.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Header, HTTPException

from src.twin.store.service_health import store

router = APIRouter(tags=["service-health"])


def _serialise(health: Any) -> dict[str, Any]:
    return {
        "service_id": health.service_id,
        "service_class": health.service_class,
        "tenant_id": health.tenant_id,
        "status": health.status,
        "consecutive_green": health.consecutive_green,
        "consecutive_red": health.consecutive_red,
        "flap_alternations_in_window": health.flap_alternations_in_window,
        "vantage_suspect": health.vantage_suspect,
        "last_probe_at": health.last_probe_at.isoformat() if health.last_probe_at else None,
        "last_status_change_at": (
            health.last_status_change_at.isoformat() if health.last_status_change_at else None
        ),
        "hold_down_until": (
            health.hold_down_until.isoformat() if health.hold_down_until else None
        ),
        "last_verdict": health.last_verdict,
        "last_vantage_results": dict(health.last_vantage_results),
    }


@router.get("/twin/services/{service_id}/health")
def get_service_health(
    service_id: str,
    x_tenant_id: str = Header(default="default", alias="X-Tenant-Id"),
) -> dict[str, Any]:
    s = store().get(service_id, tenant_id=x_tenant_id)
    if s is None:
        raise HTTPException(status_code=404, detail="service not tracked yet")
    return _serialise(s)


@router.get("/twin/services/health/summary")
def health_summary(
    x_tenant_id: str | None = Header(default=None, alias="X-Tenant-Id"),
) -> dict[str, Any]:
    return {
        "by_status": store().count_by_status(tenant_id=x_tenant_id),
        "tracked_total": len(store().all(tenant_id=x_tenant_id)),
    }
