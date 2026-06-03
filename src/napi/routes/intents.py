"""Intent catalogue + render + dry-run endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from src.napi.catalogue import get_intent, list_intent_ids, load_catalogue
from src.napi.drivers import get_driver
from src.napi.renderer import RenderError, render

router = APIRouter(prefix="/napi", tags=["napi", "intents"])


class RenderRequest(BaseModel):
    intent: str
    device: str
    vendor: str
    params: dict[str, Any] = Field(default_factory=dict)


class DryRunRequest(BaseModel):
    intent: str
    device: str
    vendor: str
    params: dict[str, Any] = Field(default_factory=dict)


@router.get("/intents")
async def intents_list() -> dict[str, Any]:
    catalogue = load_catalogue()
    return {
        "count": len(catalogue.intents),
        "items": [
            {
                "id": i.id,
                "description": i.description,
                "safety_class": i.safety_class,
                "vendors": i.vendors,
                "default_sla_sec": i.default_sla_sec,
                "reversal_intent": i.reversal_intent,
            }
            for i in catalogue.intents
        ],
        "reversal_map": catalogue.reversal_map,
    }


@router.get("/intents/{intent_id}")
async def intent_detail(intent_id: str) -> dict[str, Any]:
    if intent_id not in list_intent_ids():
        raise HTTPException(404, {"error": "unknown_intent", "intent_id": intent_id})
    intent = get_intent(intent_id)
    return intent.model_dump()


@router.post("/render")
async def render_endpoint(req: RenderRequest) -> dict[str, Any]:
    try:
        commands = render(req.intent, vendor=req.vendor, params=req.params)
    except RenderError as e:
        raise HTTPException(422, {"error": "render_failed", "detail": str(e)}) from e
    return {
        "intent": req.intent,
        "vendor": req.vendor,
        "device": req.device,
        "commands": commands,
        "command_count": len(commands),
    }


@router.post("/dry-run")
async def dry_run(req: DryRunRequest) -> dict[str, Any]:
    """Render + grade without applying. Hits sim_driver in dry-run mode."""
    import httpx

    from src.common.config import settings

    try:
        commands = render(req.intent, vendor=req.vendor, params=req.params)
    except RenderError as e:
        raise HTTPException(422, {"error": "render_failed", "detail": str(e)}) from e
    async with httpx.AsyncClient(timeout=5.0) as client:
        resp = await client.post(
            f"{settings.sim_base}/sim/remediate/dry-run",
            json={
                "device": req.device, "vendor": req.vendor,
                "protocol": "ssh_cli", "intent": req.intent,
                "commands": commands,
            },
            headers={
                "X-Inter-Service-Key": settings.inter_service_key,
                "X-Tenant-Id": settings.default_tenant_id,
            },
        )
    return {
        "intent": req.intent,
        "vendor": req.vendor,
        "device": req.device,
        "commands": commands,
        "grader_status": resp.status_code,
        "grader_response": (
            resp.json() if resp.headers.get("content-type", "").startswith(
                "application/json",
            ) else {"raw": resp.text}
        ),
    }



__all__ = ["router"]
