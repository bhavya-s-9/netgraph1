"""In-memory ticket + verdict store for the oracle.

Per `docs_netgraph/05-verdict_oracle.md`. Sim posts a `VerdictTicket`
when a fault closes. The oracle queues the ticket, polls Agents for a
diagnosis (one-way; agents never call back), scores, then writes a
`VERDICT_EMITTED` audit event + PATCHes `situations.verdict` on Ingest.

Iter 5 lands the in-memory queue + scorer wiring; Iter 6 adds the
audit-chain write (single-writer per `04-schema_addenda.md`) and a
real Agents-side `/reasoning/diagnoses/{situation_id}` reader.
"""

from __future__ import annotations

import threading
from collections import deque
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any

from src.verdict_oracle.scorer import score


@dataclass(slots=True)
class TicketRecord:
    ticket_id: str
    situation_id: str
    fault_id: str
    fault_category: str
    primary_device: str
    primary_interface: str | None
    injected_at: datetime
    cleared_at: datetime
    cleared_by: str
    intent_for_resolution: str | None = None
    received_at: datetime = field(default_factory=lambda: datetime.now(tz=UTC))

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        for k in ("injected_at", "cleared_at", "received_at"):
            v = d.get(k)
            if isinstance(v, datetime):
                d[k] = v.isoformat()
        return d


@dataclass(slots=True)
class VerdictRecord:
    ticket_id: str
    situation_id: str
    verdict: str
    score: int
    total: int
    field_results: dict[str, bool]
    emitted_at: datetime = field(default_factory=lambda: datetime.now(tz=UTC))

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        if isinstance(d.get("emitted_at"), datetime):
            d["emitted_at"] = d["emitted_at"].isoformat()
        return d


class OracleStore:
    """Process-local store; persistent storage deferred to Iter 6."""

    def __init__(self, *, capacity: int = 10_000) -> None:
        self._tickets: dict[str, TicketRecord] = {}
        self._verdicts: dict[str, VerdictRecord] = {}
        self._pending: deque[str] = deque(maxlen=capacity)
        self._lock = threading.RLock()

    def add_ticket(self, ticket: TicketRecord) -> None:
        with self._lock:
            if self._pending.maxlen and len(self._pending) == self._pending.maxlen:
                oldest = self._pending[0]
                self._tickets.pop(oldest, None)
            self._tickets[ticket.ticket_id] = ticket
            self._pending.append(ticket.ticket_id)

    def list_tickets(self) -> list[TicketRecord]:
        with self._lock:
            return list(self._tickets.values())

    def get_ticket(self, ticket_id: str) -> TicketRecord | None:
        with self._lock:
            return self._tickets.get(ticket_id)

    def record_verdict(
        self,
        *,
        ticket: TicketRecord,
        diagnosis: dict[str, Any] | None,
    ) -> VerdictRecord:
        result = score(
            ticket={
                "primary_device": ticket.primary_device,
                "primary_interface": ticket.primary_interface,
                "fault_category": ticket.fault_category,
                "fault_id": ticket.fault_id,
                "cleared_by": ticket.cleared_by,
                "intent_for_resolution": ticket.intent_for_resolution,
            },
            diagnosis=diagnosis,
        )
        record = VerdictRecord(
            ticket_id=ticket.ticket_id,
            situation_id=ticket.situation_id,
            verdict=result.verdict,
            score=result.score,
            total=result.total,
            field_results=result.field_results,
        )
        with self._lock:
            self._verdicts[ticket.ticket_id] = record
        return record

    def list_verdicts(self) -> list[VerdictRecord]:
        with self._lock:
            return list(self._verdicts.values())

    def reset(self) -> None:
        with self._lock:
            self._tickets.clear()
            self._verdicts.clear()
            self._pending.clear()


_STORE: OracleStore | None = None


def get_store() -> OracleStore:
    global _STORE
    if _STORE is None:
        _STORE = OracleStore()
    return _STORE


def reset_store() -> None:
    global _STORE
    if _STORE is not None:
        _STORE.reset()
    _STORE = None


__all__ = [
    "OracleStore",
    "TicketRecord",
    "VerdictRecord",
    "get_store",
    "reset_store",
]
