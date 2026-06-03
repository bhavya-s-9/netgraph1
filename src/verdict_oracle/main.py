"""Verdict Oracle entry point (port 8106 per ADR-0016).

Iter 5: real verdict scoring wired up. Endpoints:

- POST /verdict/tickets        — sim posts a `VerdictTicket` on fault close
- GET  /verdict/tickets        — list received tickets (sim console only)
- GET  /verdict/{situation_id} — current verdict for a Situation
- POST /verdict/{ticket_id}/score — re-score given a diagnosis snapshot

Per Iter 5 decision #9: tickets + verdicts visible ONLY to the Sim
Console (port 3001). The Operator Console (3030) never reads from
this process.
"""

from __future__ import annotations

from datetime import datetime
from secrets import compare_digest
from typing import Any

from fastapi import APIRouter, Header, HTTPException, status
from pydantic import BaseModel, Field

from src.common.app_factory import create_app
from src.common.config import settings
from src.common.logging import logger
from src.verdict_oracle.store import TicketRecord, get_store

router = APIRouter(tags=["verdict_oracle"])


class VerdictTicket(BaseModel):
    ticket_id: str
    situation_id: str
    fault_id: str
    fault_category: str
    primary_device: str
    primary_interface: str | None = None
    injected_at: datetime
    cleared_at: datetime
    cleared_by: str
    intent_for_resolution: str | None = None


class DiagnosisBody(BaseModel):
    primary_device: str | None = None
    primary_interface: str | None = None
    fault_category: str | None = None
    proposed_intent: str | None = None
    confidence: str | None = None
    rationale: str | None = None
    extra: dict[str, Any] = Field(default_factory=dict)


def _verify_judge_key(x_judge_key: str | None) -> None:
    if not settings.judge_enabled:
        raise HTTPException(403, {"error": "judge_disabled"})
    # `!=` leaks key length + first-differing-byte position via
    # response-time timing — use a constant-time compare. Reject empty
    # keys explicitly so a placeholder config can't accept an empty
    # header (CRITICAL auth fix corollary).
    expected = settings.judge_key
    if (
        not x_judge_key
        or not expected
        or expected in ("replace-me", "local-dev-shared-key")
        or not compare_digest(x_judge_key, expected)
    ):
        raise HTTPException(401, {"error": "bad_judge_key"})


@router.get("/")
async def root() -> dict[str, Any]:
    return {
        "process": "verdict_oracle",
        "iteration": "5",
        "enabled": settings.judge_enabled,
    }


@router.post("/verdict/tickets", status_code=status.HTTP_202_ACCEPTED)
async def post_ticket(
    body: VerdictTicket,
    x_judge_key: str | None = Header(default=None, alias="X-Judge-Key"),
) -> dict[str, Any]:
    _verify_judge_key(x_judge_key)
    record = TicketRecord(
        ticket_id=body.ticket_id,
        situation_id=body.situation_id,
        fault_id=body.fault_id,
        fault_category=body.fault_category,
        primary_device=body.primary_device,
        primary_interface=body.primary_interface,
        injected_at=body.injected_at,
        cleared_at=body.cleared_at,
        cleared_by=body.cleared_by,
        intent_for_resolution=body.intent_for_resolution,
    )
    get_store().add_ticket(record)
    logger.bind(process="verdict_oracle").info(
        "ticket queued",
        ticket_id=body.ticket_id, situation_id=body.situation_id,
    )
    return {"ticket_id": body.ticket_id, "status": "queued"}


@router.get("/verdict/tickets")
async def list_tickets(
    x_judge_key: str | None = Header(default=None, alias="X-Judge-Key"),
) -> dict[str, Any]:
    _verify_judge_key(x_judge_key)
    tickets = get_store().list_tickets()
    return {"count": len(tickets), "items": [t.to_dict() for t in tickets]}


@router.get("/verdict/{situation_id}")
async def get_verdict(
    situation_id: str,
    x_judge_key: str | None = Header(default=None, alias="X-Judge-Key"),
) -> dict[str, Any]:
    _verify_judge_key(x_judge_key)
    for verdict in get_store().list_verdicts():
        if verdict.situation_id == situation_id:
            return verdict.to_dict()
    raise HTTPException(
        404, {"error": "no_verdict_for_situation", "situation_id": situation_id},
    )


@router.post("/verdict/{ticket_id}/score")
async def score_ticket(
    ticket_id: str,
    diagnosis: DiagnosisBody | None = None,
    x_judge_key: str | None = Header(default=None, alias="X-Judge-Key"),
) -> dict[str, Any]:
    _verify_judge_key(x_judge_key)
    store = get_store()
    ticket = store.get_ticket(ticket_id)
    if ticket is None:
        raise HTTPException(
            404, {"error": "unknown_ticket", "ticket_id": ticket_id},
        )
    diagnosis_dict = diagnosis.model_dump(exclude_none=True) if diagnosis else None
    record = store.record_verdict(ticket=ticket, diagnosis=diagnosis_dict)
    return record.to_dict()


app = create_app(
    process_name="verdict_oracle",
    title="NetGraph Verdict Oracle",
    description="Out-of-trust-band diagnosis grader (port 8106; ADR-0016).",
)
app.include_router(router)
