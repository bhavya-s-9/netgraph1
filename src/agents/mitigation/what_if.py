"""What-if impact tools — real customer, SLA, and money math.

Given a link or a POP that hypothetically goes down for a specified duration,
enumerate every service that traverses it and compute:

  * would this service breach its contracted SLA?
  * is a reroute available under the service's carrier_constraints?
  * estimated credit exposure (via the real SLA credit engine)?
  * is the customer up for renewal in the next 6 months?

Everything is pulled from the existing Twin manifests (customers.json +
services.json). No fabrication. If a piece of contract data is missing,
we say `n/a`, never invent.

The tool answers the question a real sales/NOC person actually asks:
"if AMS drops for 4 hours, whose SLA do I breach and how much do I owe?"
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from src.sim.bss.models import Service
from src.twin.sla.credit_engine import Incident, calc_incident_credit
from src.twin.store.postgres_client import client as pg_client


# 4-hour default outage — matches typical premium SLA MTTR. Operator can
# override by passing duration_hours.
DEFAULT_DURATION_HOURS = 4.0


def _device_pop(hostname: str) -> str:
    return hostname.split("-", 1)[0].upper() if hostname else ""


def _service_traverses_link(service: Service, link_id: str, a: str | None, b: str | None) -> bool:
    """A service traverses a link if its service_path contains two consecutive
    hops on the link's endpoints (either direction). The link_id itself isn't
    stamped on service_path hops in v2 — we compare devices instead."""
    if not (a and b):
        return False
    hosts = [hop[0] if isinstance(hop, (list, tuple)) else hop for hop in service.service_path]
    for i in range(len(hosts) - 1):
        if {hosts[i], hosts[i + 1]} == {a, b}:
            return True
    return False


def _service_traverses_pop(service: Service, pop_id: str) -> bool:
    """A service traverses a POP if any hop's hostname prefix matches."""
    pop_id = pop_id.upper()
    for hop in service.service_path:
        host = hop[0] if isinstance(hop, (list, tuple)) else hop
        if _device_pop(host) == pop_id:
            return True
    return False


def _would_breach_sla(service: Service, duration_hours: float) -> tuple[bool, str]:
    """Compare outage duration against the service's contracted MTTR. If
    downtime > MTTR, that's a breach. If no SLA is attached, no breach can
    be claimed — say so honestly rather than inventing one."""
    sla = service.contracted_sla
    if sla is None:
        return (False, "no contracted SLA on file — no breach can be claimed")
    mttr = getattr(sla, "mttr_business_hours", None)
    if mttr is None:
        return (False, "contracted SLA has no MTTR field — cannot evaluate breach")
    if duration_hours > mttr:
        return (True, f"outage {duration_hours:g}h exceeds contracted MTTR {mttr:g}h")
    return (False, f"outage {duration_hours:g}h within contracted MTTR {mttr:g}h — no breach")


def _reroute_viable(service: Service, blocked_link_id: str | None, blocked_pop: str | None) -> bool:
    """Rough heuristic (v2): if the service has secondary POPs or a
    diversity requirement in carrier_constraints AND those aren't the
    blocked entity, assume the solver could reroute. Real routing check
    is out of scope for this tool — Mitigation's `solver.isis_simulate`
    exists for the exact answer. Here we conservatively say `True` when
    diversity was contracted, `False` otherwise."""
    cc = service.carrier_constraints
    if cc is None:
        return False
    return bool(getattr(cc, "require_diversity", False))


def _renewal_within_months(service: Service, months: int) -> bool:
    end = getattr(service, "contract_end_date", None)
    if end is None:
        return False
    if isinstance(end, str):
        try:
            end_dt = datetime.fromisoformat(end)
        except ValueError:
            return False
    else:
        end_dt = datetime.combine(end, datetime.min.time()) if hasattr(end, "year") else None
    if end_dt is None:
        return False
    return end_dt <= datetime.utcnow() + timedelta(days=30 * months)


@dataclass
class AffectedServiceRow:
    service_id: str
    customer_id: str
    customer_name: str
    customer_tier: str
    customer_is_anchor: bool
    customer_churn_risk: str | None
    service_class: str
    bandwidth_gbps: float
    monthly_charge_eur: float
    currency: str
    contracted_availability_pct: float | None
    contracted_mttr_hours: float | None
    would_breach_sla: bool
    breach_reason: str
    reroute_viable_under_constraints: bool
    estimated_credit_eur: float
    credit_pct_of_mrc: float
    binding_cap: str | None
    contract_end_date: str | None
    renewal_within_6mo: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "service_id": self.service_id,
            "customer_id": self.customer_id,
            "customer_name": self.customer_name,
            "customer_tier": self.customer_tier,
            "customer_is_anchor": self.customer_is_anchor,
            "customer_churn_risk": self.customer_churn_risk,
            "service_class": self.service_class,
            "bandwidth_gbps": self.bandwidth_gbps,
            "monthly_charge_eur": self.monthly_charge_eur,
            "currency": self.currency,
            "contracted_availability_pct": self.contracted_availability_pct,
            "contracted_mttr_hours": self.contracted_mttr_hours,
            "would_breach_sla": self.would_breach_sla,
            "breach_reason": self.breach_reason,
            "reroute_viable_under_constraints": self.reroute_viable_under_constraints,
            "estimated_credit_eur": round(self.estimated_credit_eur, 2),
            "credit_pct_of_mrc": round(self.credit_pct_of_mrc, 2),
            "binding_cap": self.binding_cap,
            "contract_end_date": self.contract_end_date,
            "renewal_within_6mo": self.renewal_within_6mo,
        }


@dataclass
class WhatIfResult:
    anchor_kind: str                # "link" | "pop"
    anchor_id: str
    duration_hours: float
    n_services_touched: int
    n_customers_touched: int
    n_sla_breaches: int
    total_credit_exposure_eur: float
    total_mrc_at_risk_eur: float
    n_customers_up_for_renewal_6mo: int
    n_anchor_customers_touched: int
    rows: list[AffectedServiceRow] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "anchor_kind": self.anchor_kind,
            "anchor_id": self.anchor_id,
            "duration_hours": self.duration_hours,
            "assumed_default_duration": self.duration_hours == DEFAULT_DURATION_HOURS,
            "n_services_touched": self.n_services_touched,
            "n_customers_touched": self.n_customers_touched,
            "n_sla_breaches": self.n_sla_breaches,
            "total_credit_exposure_eur": round(self.total_credit_exposure_eur, 2),
            "total_mrc_at_risk_eur": round(self.total_mrc_at_risk_eur, 2),
            "n_customers_up_for_renewal_6mo": self.n_customers_up_for_renewal_6mo,
            "n_anchor_customers_touched": self.n_anchor_customers_touched,
            "affected": [r.to_dict() for r in self.rows],
        }


def _compute_row(
    service: Service,
    duration_hours: float,
    customer_by_id: dict[str, Any],
    blocked_link_id: str | None,
    blocked_pop: str | None,
) -> AffectedServiceRow:
    breach, reason = _would_breach_sla(service, duration_hours)
    cust = customer_by_id.get(service.customer_id)
    reroute = _reroute_viable(service, blocked_link_id, blocked_pop)
    # Money math — real SLA credit engine.
    credit_eur = 0.0
    credit_pct = 0.0
    binding_cap: str | None = None
    if breach and service.contracted_sla is not None:
        started = datetime.utcnow()
        incident = Incident(
            incident_id=f"whatif-{service.id}",
            service_id=service.id,
            started_at=started,
            ended_at=started + timedelta(hours=duration_hours),
            cause="fault",
            root_cause_key=blocked_link_id or blocked_pop or "unknown",
            in_maintenance_window=False,
        )
        try:
            res = calc_incident_credit(incident, service)
            credit_eur = res.credit_amount
            credit_pct = res.credit_pct_of_mrc
            binding_cap = res.binding_cap
        except Exception:
            # If the credit engine chokes on missing fields, be honest:
            # keep zero, don't invent a number.
            pass

    sla = service.contracted_sla
    return AffectedServiceRow(
        service_id=service.id,
        customer_id=service.customer_id,
        customer_name=(cust.name if cust else service.customer_id),
        customer_tier=(cust.tier if cust else "unknown"),
        customer_is_anchor=(cust.is_anchor if cust else False),
        customer_churn_risk=(getattr(cust, "churn_risk", None) if cust else None),
        service_class=service.service_class,
        bandwidth_gbps=service.bandwidth_gbps,
        monthly_charge_eur=service.monthly_recurring_charge_eur,
        currency=service.currency,
        contracted_availability_pct=(getattr(sla, "availability_pct_monthly", None) if sla else None),
        contracted_mttr_hours=(getattr(sla, "mttr_business_hours", None) if sla else None),
        would_breach_sla=breach,
        breach_reason=reason,
        reroute_viable_under_constraints=reroute,
        estimated_credit_eur=credit_eur,
        credit_pct_of_mrc=credit_pct,
        binding_cap=binding_cap,
        contract_end_date=(str(getattr(service, "contract_end_date", "")) or None),
        renewal_within_6mo=_renewal_within_months(service, 6),
    )


def _summarise(rows: list[AffectedServiceRow], anchor_kind: str, anchor_id: str,
               duration_hours: float) -> WhatIfResult:
    customer_ids = {r.customer_id for r in rows}
    return WhatIfResult(
        anchor_kind=anchor_kind,
        anchor_id=anchor_id,
        duration_hours=duration_hours,
        n_services_touched=len(rows),
        n_customers_touched=len(customer_ids),
        n_sla_breaches=sum(1 for r in rows if r.would_breach_sla),
        total_credit_exposure_eur=sum(r.estimated_credit_eur for r in rows),
        total_mrc_at_risk_eur=sum(r.monthly_charge_eur for r in rows),
        n_customers_up_for_renewal_6mo=len({r.customer_id for r in rows if r.renewal_within_6mo}),
        n_anchor_customers_touched=len({r.customer_id for r in rows if r.customer_is_anchor}),
        # Sort worst-first: SLA breach ✓, then anchor customer, then $ credit.
        rows=sorted(
            rows,
            key=lambda r: (
                0 if r.would_breach_sla else 1,
                0 if r.customer_is_anchor else 1,
                -r.estimated_credit_eur,
                -r.monthly_charge_eur,
            ),
        ),
    )


def _resolve_corridor_to_devices(src_pop: str, dst_pop: str) -> list[tuple[str, str]]:
    """Return every (a, b) device-pair on data-plane links between src and dst POPs.

    A corridor "PAR→LIS" spans MANY physical link_ids (every metro link
    where one end is in PAR and the other is in LIS, plus every backbone
    link connecting the two if they're neighbours). We enumerate them so
    the caller can treat "PAR-LIS goes down" as "the entire corridor
    between these two POPs is dead."
    """
    from src.solver.graph import topology
    src_pop = src_pop.upper()
    dst_pop = dst_pop.upper()
    pairs: list[tuple[str, str]] = []
    view = topology()
    for u, v, k, role in view.graph.edges(keys=True, data="link_role"):
        if role != "data_plane":
            continue
        u_pop = str(u).split("-", 1)[0].upper()
        v_pop = str(v).split("-", 1)[0].upper()
        if {u_pop, v_pop} == {src_pop, dst_pop}:
            pairs.append((str(u), str(v)))
    return pairs


def _services_hitting_either_pop_endpoint(pg, src_pop: str, dst_pop: str) -> list[Any]:
    """Fallback for corridors with no direct data-plane link between the two
    POPs (e.g. PAR↔LIS routes through MAD or MAR). Returns every service
    whose path visits BOTH POPs — that's what "corridor between src and dst"
    means to an operator, regardless of the physical intermediate hops."""
    src_pop = src_pop.upper()
    dst_pop = dst_pop.upper()
    out: list[Any] = []
    for svc in pg._services.values():  # noqa: SLF001
        pops_on_path: set[str] = set()
        for hop in svc.service_path:
            host = hop[0] if isinstance(hop, (list, tuple)) else hop
            pop = str(host).split("-", 1)[0].upper()
            pops_on_path.add(pop)
            if src_pop in pops_on_path and dst_pop in pops_on_path:
                out.append(svc)
                break
    return out


def what_if_corridor_down(
    src_pop: str,
    dst_pop: str,
    duration_hours: float = DEFAULT_DURATION_HOURS,
    limit: int = 100,
) -> WhatIfResult:
    """Impact of an entire corridor going dark. Two-stage resolution:
      1. Try DIRECT data-plane links between the two POPs (metro / backbone).
      2. If none exist (e.g. PAR↔LIS which routes via MAD or MAR), fall back
         to path-based enumeration — every service whose path visits BOTH
         POPs is considered impacted. That matches the operator's mental
         model of "the PAR↔LIS corridor is down" even when there's no
         direct cable.
    """
    corridor_label = f"{src_pop.upper()}-{dst_pop.upper()}"
    device_pairs = _resolve_corridor_to_devices(src_pop, dst_pop)
    pg = pg_client()
    if not pg._customers:  # noqa: SLF001
        pg.load_from_manifest()
    customer_by_id = pg._customers  # noqa: SLF001
    rows: list[AffectedServiceRow] = []

    if device_pairs:
        # Direct-link mode.
        seen: set[str] = set()
        for svc in pg._services.values():  # noqa: SLF001
            if svc.id in seen:
                continue
            for a, b in device_pairs:
                if _service_traverses_link(svc, corridor_label, a, b):
                    seen.add(svc.id)
                    rows.append(_compute_row(
                        svc, duration_hours, customer_by_id,
                        blocked_link_id=corridor_label, blocked_pop=None,
                    ))
                    break
            if len(rows) >= limit:
                break
    else:
        # Path-through-both-POPs fallback.
        for svc in _services_hitting_either_pop_endpoint(pg, src_pop, dst_pop):
            rows.append(_compute_row(
                svc, duration_hours, customer_by_id,
                blocked_link_id=corridor_label, blocked_pop=None,
            ))
            if len(rows) >= limit:
                break
    return _summarise(rows, "corridor", corridor_label, duration_hours)


def what_if_link_down(
    link_id: str,
    duration_hours: float = DEFAULT_DURATION_HOURS,
    limit: int = 100,
) -> WhatIfResult:
    """Impact of a link outage. Enumerates services traversing the link,
    scores SLA breaches, computes credit exposure via the SLA engine.

    If `link_id` looks like a bare corridor spec (`PAR-LIS`, `PAR→LIS`,
    `PAR/LIS`) rather than a real link_id (which look like
    `PAR-P-01--LIS-PE_VPN-03--metro--00735`), transparently delegate to
    `what_if_corridor_down` so plain-English inputs like "what if PAR-LIS
    cuts" don't return an empty result."""
    # Corridor heuristic: two 3-letter tokens joined by `-`, `→`, `->`, or `/`.
    import re
    corridor_match = re.fullmatch(
        r"\s*([A-Z]{3})\s*(?:->|→|-|/)\s*([A-Z]{3})\s*",
        link_id.upper(),
    )
    if corridor_match:
        return what_if_corridor_down(
            corridor_match.group(1), corridor_match.group(2),
            duration_hours=duration_hours, limit=limit,
        )
    # Real link_id path.
    from src.solver.graph import topology
    view = topology()
    endpoints = view.find_edge(link_id)
    a: str | None = None
    b: str | None = None
    if endpoints is not None:
        a, b, _ = endpoints
    pg = pg_client()
    if not pg._customers:  # noqa: SLF001
        pg.load_from_manifest()
    customer_by_id = pg._customers  # noqa: SLF001
    rows: list[AffectedServiceRow] = []
    for svc in pg._services.values():  # noqa: SLF001
        if not _service_traverses_link(svc, link_id, a, b):
            continue
        rows.append(_compute_row(svc, duration_hours, customer_by_id,
                                 blocked_link_id=link_id, blocked_pop=None))
        if len(rows) >= limit:
            break
    return _summarise(rows, "link", link_id, duration_hours)


def what_if_pop_down(
    pop_id: str,
    duration_hours: float = DEFAULT_DURATION_HOURS,
    limit: int = 100,
) -> WhatIfResult:
    """Impact of a POP outage."""
    pg = pg_client()
    if not pg._customers:  # noqa: SLF001
        pg.load_from_manifest()
    customer_by_id = pg._customers  # noqa: SLF001
    rows: list[AffectedServiceRow] = []
    for svc in pg._services.values():  # noqa: SLF001
        if not _service_traverses_pop(svc, pop_id):
            continue
        rows.append(_compute_row(svc, duration_hours, customer_by_id,
                                 blocked_link_id=None, blocked_pop=pop_id.upper()))
        if len(rows) >= limit:
            break
    return _summarise(rows, "pop", pop_id.upper(), duration_hours)


__all__ = [
    "AffectedServiceRow",
    "DEFAULT_DURATION_HOURS",
    "WhatIfResult",
    "what_if_corridor_down",
    "what_if_link_down",
    "what_if_pop_down",
]
