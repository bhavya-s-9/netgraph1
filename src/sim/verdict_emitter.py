"""Sim-side verdict ticket emitter.

Per `docs_netgraph/05-verdict_oracle.md` § "VerdictTicket emitted by
Sim on fault close" + Iter 5 decision #10. When a fault is cleared
(naturally or via NAPI), sim emits one ticket to the Oracle. Fail-soft
if the Oracle is disabled or unreachable.

The ticket flow is one-way: sim → oracle. Sim never reads back.
"""

from __future__ import annotations

import uuid as _uuid
from datetime import UTC, datetime
from typing import Any

import httpx

from src.common.config import settings
from src.common.logging import logger


async def emit_ticket(
    *,
    situation_id: str,
    fault_id: str,
    fault_category: str,
    primary_device: str,
    primary_interface: str | None,
    injected_at: datetime,
    cleared_at: datetime,
    cleared_by: str,
    intent_for_resolution: str | None = None,
) -> dict[str, Any] | None:
    """POST one ticket to the Oracle. Returns None on failure (fail-soft)."""
    if not settings.judge_enabled:
        return None
    body = {
        "ticket_id": f"vt_{_uuid.uuid4().hex[:12]}",
        "situation_id": situation_id,
        "fault_id": fault_id,
        "fault_category": fault_category,
        "primary_device": primary_device,
        "primary_interface": primary_interface,
        "injected_at": injected_at.isoformat(),
        "cleared_at": cleared_at.isoformat(),
        "cleared_by": cleared_by,
        "intent_for_resolution": intent_for_resolution,
    }
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            resp = await client.post(
                f"{settings.verdict_base}/verdict/tickets",
                json=body,
                headers={
                    "X-Inter-Service-Key": settings.inter_service_key,
                    "X-Judge-Key": settings.judge_key,
                },
            )
            resp.raise_for_status()
            return {"ticket_id": body["ticket_id"], "status_code": resp.status_code}
    except (httpx.HTTPError, TimeoutError) as e:
        logger.bind(process="sim").warning(
            "verdict ticket emit failed (fail-soft)",
            situation_id=situation_id, error=str(e),
        )
        return None


def now_iso() -> str:
    return datetime.now(tz=UTC).isoformat()


__all__ = ["emit_ticket", "now_iso"]
