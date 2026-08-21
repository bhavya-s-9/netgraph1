"""Per-link, per-service-class capacity book.

Round-5 critical: encoding only total Gbps means RT bursting over 20%
breaches SLA for everyone on the link. We track committed Gbps per
(link_id, service_class) — the CP-SAT layer reads remaining headroom from
this book when deciding feasibility.

Class budget defaults (% of link capacity):
  real_time            20%
  critical_data        30%
  cloud_connect_premium 30%
  business_data        25%
  standard             unbounded (consumes remaining)
  best_effort          unbounded
  iot_telemetry         5%
  regulatory_sovereign 15%

Total cannot exceed 95% (5% reserved for control + headroom).
"""

from __future__ import annotations

from dataclasses import dataclass, field

# Per-class budget as fraction of link capacity.
CLASS_BUDGET_FRACTIONS: dict[str, float] = {
    "real_time": 0.20,
    "business_talk_voice": 0.20,
    "critical_data": 0.30,
    "cloud_connect_premium": 0.30,
    "regulatory_sovereign": 0.15,
    "business_data": 0.25,
    "iot_telemetry": 0.05,
    "standard": 0.95,        # fills remaining
    "best_effort": 0.95,
    "cloud_connect": 0.30,
}

GLOBAL_LINK_CEILING_FRACTION = 0.95


def class_budget_gbps(service_class: str, link_capacity_gbps: float) -> float:
    frac = CLASS_BUDGET_FRACTIONS.get(service_class, 0.95)
    return round(link_capacity_gbps * frac, 6)


def link_ceiling_gbps(link_capacity_gbps: float) -> float:
    return round(link_capacity_gbps * GLOBAL_LINK_CEILING_FRACTION, 6)


@dataclass
class CapacityBook:
    """Per-(tenant, link_id, service_class) committed Gbps.

    Reads return remaining headroom; writes commit/release demand.
    """

    _booked: dict[tuple[str, str, str], float] = field(default_factory=dict)
    _link_capacities: dict[str, float] = field(default_factory=dict)

    def declare_link(self, link_id: str, capacity_gbps: float) -> None:
        self._link_capacities[link_id] = float(capacity_gbps)

    def link_capacity(self, link_id: str) -> float:
        return self._link_capacities.get(link_id, 0.0)

    def committed(
        self, link_id: str, service_class: str, *, tenant_id: str = "default"
    ) -> float:
        return self._booked.get((tenant_id, link_id, service_class), 0.0)

    def committed_total(self, link_id: str, *, tenant_id: str = "default") -> float:
        """Committed Gbps on this link for the given tenant."""
        return sum(
            v for (t, lid, _), v in self._booked.items()
            if t == tenant_id and lid == link_id
        )

    def committed_total_all_tenants(self, link_id: str) -> float:
        """Audit gap #4 — global ceiling enforcement.

        Total committed across ALL tenants on the same physical link. The
        95% link ceiling is a physical-capacity invariant: tenant A and
        tenant B can't each book 95% of the same link.
        """
        return sum(
            v for (_, lid, _), v in self._booked.items() if lid == link_id
        )

    def remaining_for_class(
        self,
        link_id: str,
        service_class: str,
        *,
        tenant_id: str = "default",
    ) -> float:
        cap = self.link_capacity(link_id)
        if cap <= 0:
            return 0.0
        class_budget = class_budget_gbps(service_class, cap)
        class_committed = self.committed(link_id, service_class, tenant_id=tenant_id)
        class_headroom = max(0.0, class_budget - class_committed)
        global_ceiling = link_ceiling_gbps(cap)
        # Audit #4: count ALL tenants against the global physical ceiling.
        global_committed = self.committed_total_all_tenants(link_id)
        global_headroom = max(0.0, global_ceiling - global_committed)
        return min(class_headroom, global_headroom)

    def commit(
        self,
        link_id: str,
        service_class: str,
        gbps: float,
        *,
        tenant_id: str = "default",
    ) -> bool:
        """Reserve `gbps` on `(link_id, service_class)` for this tenant.

        Audit gap #5: return False without booking when the request would
        exceed either the class budget or the global ceiling. Callers must
        check the return value; never silently over-commit.
        """
        gbps_f = float(gbps)
        if gbps_f <= 0:
            return True
        remaining = self.remaining_for_class(
            link_id, service_class, tenant_id=tenant_id
        )
        if gbps_f > remaining + 1e-9:
            return False
        key = (tenant_id, link_id, service_class)
        self._booked[key] = self._booked.get(key, 0.0) + gbps_f
        return True

    def commit_unsafe(
        self,
        link_id: str,
        service_class: str,
        gbps: float,
        *,
        tenant_id: str = "default",
    ) -> None:
        """Pre-audit-#5 behaviour: book without checking. Reserved for
        admin/manual overrides + restoring snapshots. Standard callers must
        use `commit()` and check the return value."""
        key = (tenant_id, link_id, service_class)
        self._booked[key] = self._booked.get(key, 0.0) + float(gbps)

    def release(
        self,
        link_id: str,
        service_class: str,
        gbps: float,
        *,
        tenant_id: str = "default",
    ) -> float:
        """Release up to `gbps`. Returns the amount actually released (never
        more than what was committed)."""
        key = (tenant_id, link_id, service_class)
        cur = self._booked.get(key, 0.0)
        actual = min(cur, float(gbps))
        self._booked[key] = cur - actual
        return actual

    def snapshot(self) -> dict[str, float]:
        return {
            f"{t}|{lid}|{c}": v for (t, lid, c), v in self._booked.items()
        }

    def reset(self) -> None:
        self._booked.clear()


_BOOK = CapacityBook()


def book() -> CapacityBook:
    return _BOOK
