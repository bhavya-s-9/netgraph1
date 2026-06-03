"""HITL approval REST routes (Iter 6.7).

Per `docs_netgraph/05-approval_flow.md` § HITL gate. The agents process
holds the operator-facing approval surface; NAPI holds the execution
side (already wired in Iter 5).

When the operator clicks "Approve" / "Deny" on the Diagnostics tab
HITL banner, the UI posts to one of these routes. The handler:

  1. Calls NAPI to flip the underlying plan's state (approve_plan /
     deny_plan).
  2. Audits the operator click as HUMAN_APPROVAL or APPROVAL_DENIED.
  3. Publishes a `plan.approved` / `plan.denied` event on the bus
     so any agent waiting on the outcome (Troubleshooting agent's
     re-run trigger per the topic catalogue) can react.
"""

from __future__ import annotations

import asyncio
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from src.agents.audit import AuditEvent, get_writer
from src.agents.audit.events import (
    APPROVAL_DENIED,
    APPROVAL_GRANTED,
    APPROVAL_REQUESTED,
    HUMAN_APPROVAL,
    PLAN_PROPOSED,
)
from src.agents.orchestrator import get_bus
from src.agents.orchestrator.registry import get_registry as get_agent_registry
from src.agents.tools._clients import get_napi_client
from src.common.auth import session_operator
from src.common.logging import logger


router = APIRouter(prefix="/approval", tags=["agents", "approval"])


def require_operator(request: Request) -> str:
    """Resolve operator identity from the signed session cookie.

    Body-supplied operator names are NEVER trusted — an attacker who
    could POST to /approval/* would otherwise be able to mint audit
    rows under any name. Returns 401 if no valid session is present.
    """
    operator = session_operator(request)
    if operator is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": "session_required"},
        )
    return operator


class ApprovalRequest(BaseModel):
    """Operator action on a plan that's AWAITING_APPROVAL.

    `operator` is derived server-side from the session cookie via
    `require_operator` — clients MUST NOT supply it.
    """

    plan_id: str = Field(..., min_length=1)
    reason: str | None = Field(default=None, max_length=500)
    situation_id: str | None = None


class PlanProposalRequest(BaseModel):
    """Internal — agents call this to announce a plan needs HITL."""

    plan_id: str = Field(..., min_length=1)
    agent_name: str = Field(..., min_length=1)
    situation_id: str | None = None


async def _napi_set_plan_state(
    plan_id: str, action: str, body: dict[str, Any], *, operator: str,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Forward a grant/deny to NAPI; raise HTTPException on backend failure.

    Sends the verified operator as the `X-Approver-User-Id` header so
    NAPI logs the audit row against the session-verified identity,
    never against a body-supplied string. Retries once on transient 5xx.
    """
    client = get_napi_client()
    headers: dict[str, str] = {"X-Approver-User-Id": operator}
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    last_exc: Exception | None = None
    for attempt in range(2):
        if attempt:
            await asyncio.sleep(0.5)
        try:
            resp = await client.post(
                f"/napi/plans/{plan_id}/{action}",
                json=body,
                headers=headers,
            )
            break
        except httpx.HTTPError as exc:
            last_exc = exc
    else:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"error": "napi_unreachable", "cause": str(last_exc)},
        ) from last_exc
    if resp.status_code == 404:
        raise HTTPException(
            status_code=404, detail={"error": "unknown_plan", "plan_id": plan_id},
        )
    if resp.status_code >= 400:
        raise HTTPException(
            status_code=resp.status_code,
            detail={"error": "napi_rejected", "body": resp.text[:500]},
        )
    return resp.json() if resp.content else {}


@router.post("/grant")
async def grant_approval(
    req: ApprovalRequest, operator: str = Depends(require_operator),
) -> dict[str, Any]:
    """Operator clicked Approve. Forward to NAPI + audit + publish bus event.

    Returns the one-shot `approval_token` so the UI can immediately
    post it to `/napi/execute`. Per 05-approval_flow.md, the plaintext
    token is never re-readable from the server — store it client-side
    only long enough to call execute.
    """
    reason_len = len((req.reason or "").strip())
    if reason_len < 20:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "reason_too_short", "min_length": 20, "provided": reason_len},
        )
    writer = get_writer()
    bus = get_bus()
    napi_body = {"reason": req.reason}
    napi_result = await _napi_set_plan_state(
        req.plan_id, "approve", napi_body, operator=operator,
    )

    await writer.write(
        AuditEvent(
            event_type=APPROVAL_GRANTED,
            actor=operator,
            situation_id=req.situation_id,
            payload={
                "plan_id": req.plan_id,
                "reason": req.reason,
                # napi_result holds the plaintext token; do NOT audit
                # it — the token is single-use bearer credential.
                "napi_state": napi_result.get("state"),
            },
        )
    )
    # Human-action mirror row per F8.4 ("operator action recorded").
    await writer.write(
        AuditEvent(
            event_type=HUMAN_APPROVAL,
            actor=operator,
            situation_id=req.situation_id,
            payload={"plan_id": req.plan_id, "decision": "grant"},
        )
    )

    await bus.publish(
        "plan.approved",
        {
            "plan_id": req.plan_id,
            "operator": operator,
            "situation_id": req.situation_id,
        },
    )

    logger.bind(process="agents").info(
        "HITL plan approved", plan_id=req.plan_id, operator=operator,
    )
    return {
        "ok": True,
        "plan_id": req.plan_id,
        "decision": "granted",
        "approval_token": napi_result.get("approval_token"),
        "expires_at": napi_result.get("expires_at"),
    }


@router.post("/deny")
async def deny_approval(
    req: ApprovalRequest, operator: str = Depends(require_operator),
) -> dict[str, Any]:
    """Operator clicked Deny. Forward to NAPI + audit + publish bus event."""
    writer = get_writer()
    bus = get_bus()
    napi_body = {"reason": req.reason}
    napi_result = await _napi_set_plan_state(
        req.plan_id, "deny", napi_body, operator=operator,
    )

    await writer.write(
        AuditEvent(
            event_type=APPROVAL_DENIED,
            actor=operator,
            situation_id=req.situation_id,
            payload={
                "plan_id": req.plan_id,
                "reason": req.reason,
                "napi_result": napi_result,
            },
        )
    )
    await bus.publish(
        "plan.denied",
        {
            "plan_id": req.plan_id,
            "operator": operator,
            "reason": req.reason,
            "situation_id": req.situation_id,
        },
    )
    logger.bind(process="agents").info(
        "HITL plan denied", plan_id=req.plan_id, operator=operator,
    )
    return {"ok": True, "plan_id": req.plan_id, "decision": "denied"}


@router.post("/request", status_code=202)
async def request_approval(req: PlanProposalRequest) -> dict[str, Any]:
    """Agent-internal: surface that a plan needs operator approval.

    Used by the planning / troubleshooting agents once they've called
    `napi.create_plan` so the operator UI gets a banner immediately
    without re-polling.
    """
    registry = get_agent_registry()
    try:
        registry.get(req.agent_name)
    except KeyError:
        raise HTTPException(
            status_code=400,
            detail={"error": "unknown_agent", "agent_name": req.agent_name},
        )
    writer = get_writer()
    await writer.write(
        AuditEvent(
            event_type=APPROVAL_REQUESTED,
            agent=req.agent_name,
            situation_id=req.situation_id,
            payload={"plan_id": req.plan_id},
        )
    )
    await writer.write(
        AuditEvent(
            event_type=PLAN_PROPOSED,
            agent=req.agent_name,
            situation_id=req.situation_id,
            payload={"plan_id": req.plan_id},
        )
    )
    bus = get_bus()
    await bus.publish(
        "plan.proposed",
        {
            "plan_id": req.plan_id,
            "agent_name": req.agent_name,
            "situation_id": req.situation_id,
        },
    )
    return {"accepted": True, "plan_id": req.plan_id}
