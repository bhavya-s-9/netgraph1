"""Customer credit history — past SLA credits per customer per corridor.

Round-5: Feasibility Agent uses this to recommend SRLG-disjoint routing on
corridors where the customer has been credited before. v3 swap is a query
against the billing/credits system.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class CreditRecord:
    customer_id: str
    corridor: str          # e.g. "PAR-FRA"
    credits_eur: float
    incident_count: int
    last_incident_iso: str | None


@dataclass
class CustomerCreditStore:
    _records: dict[tuple[str, str], CreditRecord] = field(default_factory=dict)

    def record_credit(self, rec: CreditRecord) -> None:
        self._records[(rec.customer_id, rec.corridor)] = rec

    def lookup(self, customer_id: str, corridor: str) -> CreditRecord | None:
        return self._records.get((customer_id, corridor))

    def recommend_srlg_disjoint(self, customer_id: str, corridor: str) -> bool:
        rec = self.lookup(customer_id, corridor)
        # Trigger SRLG-disjoint recommendation if customer has been credited
        # for any incident on this corridor in the past.
        return rec is not None and rec.incident_count > 0

    def reset(self) -> None:
        self._records.clear()


_STORE = CustomerCreditStore()


def store() -> CustomerCreditStore:
    return _STORE
