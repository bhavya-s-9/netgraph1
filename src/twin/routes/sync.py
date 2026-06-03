"""POST /twin/sync + POST /twin/sync/batch.

Real implementation — replaces the Iter-3 stub.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Header, HTTPException, status
from pydantic import BaseModel, Field

from src.twin.sync import apply_sync

router = APIRouter(tags=["twin", "sync"])


class TwinSyncRequest(BaseModel):
    device: str
    property: str
    value: Any
    observed_at: datetime
    source_alarm_id: str


class TwinSyncBatch(BaseModel):
    items: list[TwinSyncRequest] = Field(min_length=1)


@router.post("/twin/sync", status_code=status.HTTP_200_OK)
async def twin_sync(
    body: TwinSyncRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    tenant_id: str | None = Header(default=None, alias="X-Tenant-Id"),
) -> dict[str, Any]:
    result = await apply_sync(
        device=body.device,
        property=body.property,
        value=body.value,
        observed_at=body.observed_at,
        source_alarm_id=body.source_alarm_id,
        tenant_id=tenant_id,
    )
    if result.get("status") == "unknown_device":
        raise HTTPException(404, {"error": "unknown_device", "device": body.device})
    result["idempotency_key"] = idempotency_key
    return result


@router.post("/twin/sync/batch", status_code=status.HTTP_200_OK)
async def twin_sync_batch(
    body: TwinSyncBatch,
    tenant_id: str | None = Header(default=None, alias="X-Tenant-Id"),
) -> dict[str, Any]:
    outcomes = []
    for item in body.items:
        res = await apply_sync(
            device=item.device,
            property=item.property,
            value=item.value,
            observed_at=item.observed_at,
            source_alarm_id=item.source_alarm_id,
            tenant_id=tenant_id,
        )
        outcomes.append(res)
    return {"count": len(outcomes), "results": outcomes}


__all__ = ["router"]
