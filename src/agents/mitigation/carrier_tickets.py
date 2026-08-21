"""Carrier maintenance tickets — schema for Phase 0.5 amendment.

Round-5 ask: if Telia opened a maintenance ticket on the link, the
Mitigation Agent must wait, not re-route around. v3 swap is a feed from the
carrier-mailbox NLP pipeline.

Audit #4: every datetime is normalised to UTC tz-aware so naive/aware
mixing can't raise TypeError at compare time.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime


def _to_utc(dt: datetime) -> datetime:
    """Normalise to tz-aware UTC. Naive input is interpreted as UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


@dataclass(frozen=True, slots=True)
class CarrierTicket:
    ticket_id: str
    carrier_id: str
    affected_link_ids: tuple[str, ...]
    starts_at: datetime
    ends_at: datetime
    expected_action: str
    customer_impact_expected: bool

    @classmethod
    def make(
        cls,
        *,
        ticket_id: str,
        carrier_id: str,
        affected_link_ids: tuple[str, ...],
        starts_at: datetime,
        ends_at: datetime,
        expected_action: str,
        customer_impact_expected: bool,
    ) -> CarrierTicket:
        return cls(
            ticket_id=ticket_id,
            carrier_id=carrier_id,
            affected_link_ids=affected_link_ids,
            starts_at=_to_utc(starts_at),
            ends_at=_to_utc(ends_at),
            expected_action=expected_action,
            customer_impact_expected=customer_impact_expected,
        )


@dataclass
class CarrierTicketStore:
    _records: dict[str, CarrierTicket] = field(default_factory=dict)

    def upsert(self, t: CarrierTicket) -> None:
        self._records[t.ticket_id] = t

    def active_for_link(self, link_id: str, now: datetime) -> list[CarrierTicket]:
        now_utc = _to_utc(now)
        return [
            t for t in self._records.values()
            if link_id in t.affected_link_ids
            and _to_utc(t.starts_at) <= now_utc <= _to_utc(t.ends_at)
        ]

    def reset(self) -> None:
        self._records.clear()


_STORE = CarrierTicketStore()


def store() -> CarrierTicketStore:
    return _STORE
