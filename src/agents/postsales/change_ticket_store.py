"""SNOW change-ticket store — distinct from the incident store the Mitigation
Agent uses. Change tickets cover planned post-sales work: bandwidth upgrades,
path swaps, carrier migrations.

v3 swap: each method becomes a ServiceNow Change Management API call
(`/api/now/table/change_request`).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal

ChangeState = Literal["draft", "scheduled", "in_progress", "completed", "cancelled"]


@dataclass(frozen=True, slots=True)
class ChangeTicket:
    change_id: str
    service_id: str
    customer_id: str
    operator: str | None
    state: ChangeState
    summary: str
    option_id: str
    affected_link_ids: tuple[str, ...]
    requires_two_person_approval: bool
    approvers: tuple[str, ...]
    requested_window_start: datetime | None
    requested_window_end: datetime | None
    created_at: datetime
    tenant_id: str = "default"


@dataclass
class ChangeTicketStore:
    _records: dict[str, ChangeTicket] = field(default_factory=dict)

    def create(
        self,
        *,
        service_id: str,
        customer_id: str,
        operator: str | None,
        summary: str,
        option_id: str,
        affected_link_ids: tuple[str, ...],
        requires_two_person_approval: bool,
        requested_window_start: datetime | None = None,
        requested_window_end: datetime | None = None,
        tenant_id: str = "default",
    ) -> ChangeTicket:
        ticket = ChangeTicket(
            change_id=f"CHG-{uuid.uuid4().hex[:10].upper()}",
            service_id=service_id,
            customer_id=customer_id,
            operator=operator,
            state="draft",
            summary=summary,
            option_id=option_id,
            affected_link_ids=affected_link_ids,
            requires_two_person_approval=requires_two_person_approval,
            approvers=(),
            requested_window_start=requested_window_start,
            requested_window_end=requested_window_end,
            created_at=datetime.now(UTC),
            tenant_id=tenant_id,
        )
        self._records[ticket.change_id] = ticket
        return ticket

    def get(self, change_id: str) -> ChangeTicket | None:
        return self._records.get(change_id)

    def approve(self, change_id: str, approver: str) -> ChangeTicket | None:
        cur = self._records.get(change_id)
        if cur is None:
            return None
        if approver in cur.approvers:
            return cur
        new = ChangeTicket(
            change_id=cur.change_id,
            service_id=cur.service_id,
            customer_id=cur.customer_id,
            operator=cur.operator,
            state=cur.state,
            summary=cur.summary,
            option_id=cur.option_id,
            affected_link_ids=cur.affected_link_ids,
            requires_two_person_approval=cur.requires_two_person_approval,
            approvers=tuple([*cur.approvers, approver]),
            requested_window_start=cur.requested_window_start,
            requested_window_end=cur.requested_window_end,
            created_at=cur.created_at,
            tenant_id=cur.tenant_id,
        )
        self._records[change_id] = new
        # Audit #3 — chain-record every HITL approval. Decision is
        # `fully_approved` when the quorum is met (otherwise it's just a
        # partial approval). Wrapped in try/except so an audit-chain
        # failure can't kill the ticket flow.
        try:
            from src.audit.chain import record_hitl_approval
            decision = "fully_approved" if self.fully_approved(change_id) else "partial"
            record_hitl_approval(
                change_id=change_id, approver_id=approver,
                tenant_id=cur.tenant_id,
                role="ticket_approver",
                decision=decision,
            )
        except Exception:  # noqa: BLE001
            pass
        return new

    def fully_approved(self, change_id: str) -> bool:
        cur = self._records.get(change_id)
        if cur is None:
            return False
        # Two-person rule: needs TWO distinct approvers, neither of whom may
        # be the operator who raised the change. Normal rule: ONE approver,
        # distinct from the operator. The operator is never auto-credited —
        # otherwise a one-person submitter satisfies a two-person policy.
        needed = 2 if cur.requires_two_person_approval else 1
        approvers = {a for a in cur.approvers if a and a != cur.operator}
        return len(approvers) >= needed

    def list(
        self,
        *,
        service_id: str | None = None,
        tenant_id: str | None = None,
    ) -> list[ChangeTicket]:
        out = list(self._records.values())
        if service_id is not None:
            out = [t for t in out if t.service_id == service_id]
        if tenant_id is not None:
            out = [t for t in out if t.tenant_id == tenant_id]
        return out

    def reset(self) -> None:
        self._records.clear()


_STORE = ChangeTicketStore()


def store() -> ChangeTicketStore:
    return _STORE
