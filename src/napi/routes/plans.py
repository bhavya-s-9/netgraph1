"""Plan lifecycle endpoints — create, list, approve, deny, execute, confirm."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Header, HTTPException, Query, status
from pydantic import BaseModel, Field

from src.napi.catalogue import get_intent
from src.napi.executor import ExecutionError, execute_plan
from src.napi.plans import (
    Plan,
    PlanState,
    get_plan_store,
    hash_token,
    mint_token,
)
from src.napi.renderer import RenderError, render
from src.napi.safety import evaluate as safety_evaluate

router = APIRouter(prefix="/napi", tags=["napi", "plans"])


class PlanCreateRequest(BaseModel):
    situation_id: str
    agent: str
    intent: str
    params: dict[str, Any] = Field(default_factory=dict)
    rationale: str = Field(min_length=20)
    confidence: str = Field(default="MEDIUM")
    vendor: str
    device: str
    context: dict[str, Any] | None = None
    predecessor_plan_id: str | None = None
    ttl_minutes: int = Field(default=15, ge=1, le=240)


class ApprovalBody(BaseModel):
    reason: str = Field(min_length=20)


class ExecuteRequest(BaseModel):
    plan_id: str
    approval_token: str


@router.post("/plans", status_code=status.HTTP_201_CREATED)
async def create_plan(req: PlanCreateRequest) -> dict[str, Any]:
    """Iter-5 plan creation endpoint.

    Per Iter 5 decision #1: any caller (test / operator / Iter 6 agents)
    can create a plan. Safety evaluated synchronously at create time.
    """
    # Unknown intent name used to bubble out of `render` as a KeyError
    # at template lookup, which the framework translated to a 500. The
    # operator can do nothing with a 500; reject with 422 so the UI can
    # surface a typo.
    try:
        get_intent(req.intent)
    except KeyError as e:
        raise HTTPException(
            422,
            {"error": "unknown_intent", "intent": req.intent},
        ) from e
    try:
        commands = render(req.intent, vendor=req.vendor, params=req.params)
    except RenderError as e:
        raise HTTPException(
            422, {"error": "render_failed", "detail": str(e)},
        ) from e
    safety = safety_evaluate(
        req.intent, req.params,
        context={**(req.context or {}), "confidence": req.confidence},
    )
    plan = Plan.new(
        situation_id=req.situation_id,
        agent=req.agent,
        intent=req.intent,
        params=req.params,
        rationale=req.rationale,
        confidence=req.confidence if req.confidence in ("HIGH", "MEDIUM", "LOW") else "MEDIUM",  # type: ignore[arg-type]
        safety_result=safety.to_dict(),
        rendered_commands=commands,
        vendor=req.vendor,
        device=req.device,
        ttl_minutes=req.ttl_minutes,
        predecessor_plan_id=req.predecessor_plan_id,
    )
    await get_plan_store().insert(plan)
    return plan.to_dict()


@router.get("/plans")
async def list_plans(
    state: PlanState | None = None,
    situation_id: str | None = None,
    limit: int = Query(default=100, ge=1, le=1000),  # noqa: B008
) -> dict[str, Any]:
    plans = await get_plan_store().list(
        state=state, situation_id=situation_id, limit=limit,
    )
    return {"count": len(plans), "items": [p.to_dict() for p in plans]}


@router.get("/plans/{plan_id}")
async def get_plan(plan_id: str) -> dict[str, Any]:
    plan = await get_plan_store().get(plan_id)
    if plan is None:
        raise HTTPException(404, {"error": "not_found", "plan_id": plan_id})
    return plan.to_dict()


@router.post("/plans/{plan_id}/approve")
async def approve_plan(
    plan_id: str,
    body: ApprovalBody,
    approver: str | None = Header(default=None, alias="X-Approver-User-Id"),
) -> dict[str, Any]:
    """Approve a SAFETY_OK plan. Returns the one-shot approval_token."""
    if not approver:
        raise HTTPException(400, {"error": "approver_required", "detail": "X-Approver-User-Id header is required"})
    store = get_plan_store()
    plan = await store.get(plan_id)
    if plan is None:
        raise HTTPException(404, {"error": "not_found", "plan_id": plan_id})
    if plan.is_expired:
        await store.transition_atomic(
            plan_id, from_state=plan.state, to_state="EXPIRED",
        )
        raise HTTPException(410, {"error": "plan_expired"})
    # SAFETY_OK plans transition through AWAITING_APPROVAL first; we
    # collapse both into a single approve call for v1 since the agent
    # process that emits the WS hop is Iter 6.
    if plan.state not in ("SAFETY_OK", "AWAITING_APPROVAL", "AWAITING_OVERRIDE_APPROVAL"):
        raise HTTPException(
            409,
            {"error": "wrong_state", "current_state": plan.state},
        )

    # Re-eval safety to guard against state drift since plan creation.
    safety = safety_evaluate(
        plan.intent, plan.params,
        context={**(plan.safety_result.get("context") or {}), "confidence": plan.confidence},
    )
    if safety.outcome != "OK":
        await store.transition_atomic(
            plan_id, from_state=plan.state, to_state="SAFETY_BLOCKED",
        )
        raise HTTPException(
            409,
            {"error": "safety_blocked", "detail": safety.reason},
        )

    token = mint_token()
    token_hash = hash_token(token)
    transitioned = await store.transition_atomic(
        plan_id,
        from_state=plan.state,
        to_state="APPROVED",
        approval_token_hash=token_hash,
        approver_user_id=approver,
        approval_reason=body.reason,
    )
    if not transitioned:
        raise HTTPException(409, {"error": "race", "detail": "another approval won"})

    return {
        "plan_id": plan_id,
        "state": "APPROVED",
        "approval_token": token,  # returned ONCE; never re-readable
        "expires_at": plan.expires_at.isoformat(),
    }


@router.post("/plans/{plan_id}/deny")
async def deny_plan(
    plan_id: str,
    body: ApprovalBody,
    approver: str | None = Header(default=None, alias="X-Approver-User-Id"),
) -> dict[str, Any]:
    store = get_plan_store()
    plan = await store.get(plan_id)
    if plan is None:
        raise HTTPException(404, {"error": "not_found", "plan_id": plan_id})
    if plan.state not in ("SAFETY_OK", "AWAITING_APPROVAL", "AWAITING_OVERRIDE_APPROVAL"):
        raise HTTPException(409, {"error": "wrong_state", "current_state": plan.state})
    await store.transition_atomic(
        plan_id, from_state=plan.state, to_state="DENIED",
        approver_user_id=approver, approval_reason=body.reason,
    )
    return {"plan_id": plan_id, "state": "DENIED"}


@router.post("/execute")
async def execute(
    body: ExecuteRequest,
    idempotency_key: str | None = Header(
        default=None, alias="Idempotency-Key",
    ),
) -> dict[str, Any]:
    store = get_plan_store()
    plan = await store.get(body.plan_id)
    if plan is None:
        raise HTTPException(404, {"error": "not_found"})
    try:
        return await execute_plan(
            plan, approval_token=body.approval_token,
            idempotency_key=idempotency_key,
        )
    except ExecutionError as e:
        raise HTTPException(409, {"error": e.code, "detail": str(e)}) from e


@router.get("/confirm/{plan_id}")
async def confirm_status(plan_id: str) -> dict[str, Any]:
    plan = await get_plan_store().get(plan_id)
    if plan is None:
        raise HTTPException(404, {"error": "not_found"})
    return {
        "plan_id": plan_id,
        "state": plan.state,
        "confirmation_result": plan.confirmation_result,
    }


# Catalogue helpers (referenced for sanity, not exposed).
_ = get_intent

__all__ = ["router"]
