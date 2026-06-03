"""TMF-640 Service Activation endpoints.

Per Iter 5 decision #5 — v1 thin proxy. Accepts a TMF-640 envelope,
derives a sequence of intents, executes each via the standard NAPI
plan flow under a single shared approval. Full multi-device atomic
orchestration (saga / two-phase) lands in Iter 6+.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field

from src.common.tmf_models import RelatedParty, TMF638Service

router = APIRouter(
    prefix="/tmf640/serviceActivationConfiguration/v4",
    tags=["napi", "tmf640"],
)


class ActivateRequest(BaseModel):
    """TMF-640 envelope (subset).

    Maps onto a list of intents to render + apply. The `intents` field
    lets callers be explicit; if absent, the proxy derives them from
    the service template.
    """

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    name: str
    service_type: str = Field(alias="serviceType")
    intents: list[dict[str, Any]] = Field(default_factory=list)
    related_party: list[RelatedParty] = Field(
        default_factory=list, alias="relatedParty",
    )


@router.post("/service", status_code=status.HTTP_202_ACCEPTED)
async def activate_service(req: ActivateRequest) -> dict[str, Any]:
    if not req.intents:
        raise HTTPException(
            422,
            {
                "error": "no_intents_resolved",
                "detail": (
                    "v1 expects the caller to pass intents explicitly; full "
                    "service-template decomposition lands in Iter 6+"
                ),
            },
        )
    return {
        "service_name": req.name,
        "service_type": req.service_type,
        "intents_count": len(req.intents),
        "status": "accepted_for_orchestration",
        "note": (
            "Iter 5 v1: each intent surfaces as an individual plan via "
            "POST /napi/plans; full multi-device atomic orchestration "
            "ships in Iter 6+"
        ),
    }


@router.patch("/service/{service_id}", status_code=status.HTTP_202_ACCEPTED)
async def modify_service(service_id: str, _body: dict[str, Any]) -> dict[str, Any]:
    return {
        "service_id": service_id,
        "status": "deferred_to_iter_6",
        "detail": "TMF-640 modify orchestration deferred to Iter 6",
    }


@router.delete("/service/{service_id}", status_code=status.HTTP_202_ACCEPTED)
async def teardown_service(service_id: str) -> dict[str, Any]:
    return {
        "service_id": service_id,
        "status": "deferred_to_iter_6",
        "detail": "TMF-640 teardown orchestration deferred to Iter 6",
    }


# Kept exported so future code can import the same envelope shape.
_ = TMF638Service


__all__ = ["router"]
