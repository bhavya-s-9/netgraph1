"""Plan dataclass + state machine constants.

Per `docs_netgraph/05-approval_flow.md`.
"""

from __future__ import annotations

import uuid as _uuid
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

PlanState = Literal[
    "DRAFT", "SAFETY_OK", "SAFETY_BLOCKED", "OVERRIDE_REQUIRED",
    "AWAITING_OVERRIDE_APPROVAL",
    "AWAITING_APPROVAL", "APPROVED", "DENIED",
    "EXECUTING", "CONFIRMED", "ROLLED_BACK", "ROLLED_BACK_PARTIAL",
    "ROLLBACK_FAILED", "EXPIRED",
]

TERMINAL_STATES: frozenset[PlanState] = frozenset({
    "SAFETY_BLOCKED", "DENIED", "CONFIRMED",
    "ROLLED_BACK", "ROLLED_BACK_PARTIAL", "ROLLBACK_FAILED",
    "EXPIRED",
})

ConfidenceLevel = Literal["HIGH", "MEDIUM", "LOW"]


@dataclass(slots=True)
class Plan:
    """One materialised proposal awaiting (or going through) the
    approve→execute→confirm pipeline."""

    plan_id: str
    situation_id: str
    agent: str
    intent: str
    params: dict[str, Any]
    rationale: str
    confidence: ConfidenceLevel
    safety_result: dict[str, Any]
    rendered_commands: list[str]
    vendor: str
    device: str
    state: PlanState
    created_at: datetime
    expires_at: datetime
    approval_token_hash: bytes | None = None
    approver_user_id: str | None = None
    approval_reason: str | None = None
    executed_at: datetime | None = None
    confirmation_result: dict[str, Any] | None = None
    predecessor_plan_id: str | None = None
    snapshot_id: str | None = None
    tenant_id: str = "00000000-0000-0000-0000-000000000001"
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def new(
        cls,
        *,
        situation_id: str,
        agent: str,
        intent: str,
        params: dict[str, Any],
        rationale: str,
        confidence: ConfidenceLevel,
        safety_result: dict[str, Any],
        rendered_commands: list[str],
        vendor: str,
        device: str,
        ttl_minutes: int = 15,
        predecessor_plan_id: str | None = None,
        tenant_id: str | None = None,
    ) -> Plan:
        now = datetime.now(tz=UTC)
        outcome = safety_result.get("outcome")
        if outcome == "OK":
            state: PlanState = "SAFETY_OK"
        elif outcome == "OVERRIDE_REQUIRED":
            # Soft block — operator can still override after explicit
            # acknowledgement. Routing it to SAFETY_BLOCKED previously
            # made it indistinguishable from a hard reject and left the
            # override path dead. AWAITING_OVERRIDE_APPROVAL signals that
            # an explicit override-class approval is needed before execution.
            state = "AWAITING_OVERRIDE_APPROVAL"
        else:
            state = "SAFETY_BLOCKED"
        return cls(
            plan_id=str(_uuid.uuid4()),
            situation_id=situation_id,
            agent=agent,
            intent=intent,
            params=params,
            rationale=rationale,
            confidence=confidence,
            safety_result=safety_result,
            rendered_commands=rendered_commands,
            vendor=vendor,
            device=device,
            state=state,
            created_at=now,
            expires_at=now + timedelta(minutes=ttl_minutes),
            predecessor_plan_id=predecessor_plan_id,
            tenant_id=tenant_id or "00000000-0000-0000-0000-000000000001",
        )

    @property
    def is_terminal(self) -> bool:
        return self.state in TERMINAL_STATES

    @property
    def is_expired(self) -> bool:
        return datetime.now(tz=UTC) > self.expires_at

    def to_dict(self) -> dict[str, Any]:
        out = asdict(self)
        # Don't ever leak the hash bytes outside the process.
        out.pop("approval_token_hash", None)
        for key in ("created_at", "expires_at", "executed_at"):
            value = out.get(key)
            if isinstance(value, datetime):
                out[key] = value.isoformat()
        return out


__all__ = [
    "ConfidenceLevel",
    "Plan",
    "PlanState",
    "TERMINAL_STATES",
]
