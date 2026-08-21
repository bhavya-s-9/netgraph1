"""Entity drawer endpoint — unified read-only lookup for the UI's right-side
drawer. One endpoint that dispatches to the right store based on `kind`.

Supported kinds:
  customer  → customer profile + services + total MRC + past credits
  service   → service_lookup shape + SLA + endpoints + current path
  pop       → device count + service count + top anchor customers on it
  device    → hostname + role + vendor + services touching + open INCs
  link      → endpoints + capacity + services + reliability projection
  incident  → INC from SnowStore (state, description, dispatched flag, age)
  change    → ChangeTicket from postsales store

Every endpoint is read-only, silent on IO errors (never 500 a UI drawer).
"""

from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/entity", tags=["entity"])


# ─────────────────────── customer ───────────────────────


def _customer_entity(customer_id: str) -> dict[str, Any] | None:
    from src.twin.store.postgres_client import client as pg_client
    pg = pg_client()
    if not pg._customers:  # noqa: SLF001
        pg.load_from_manifest()
    cust = pg._customers.get(customer_id)  # noqa: SLF001
    if cust is None:
        return None
    services = pg.list_services_for_customer(customer_id)
    total_mrc = sum(s.monthly_recurring_charge_eur for s in services)
    total_bw = sum(s.bandwidth_gbps for s in services)
    by_class: Counter[str] = Counter(s.service_class for s in services)
    corridors: Counter[str] = Counter(
        f"{s.endpoint_a_pop}-{s.endpoint_b_pop}" for s in services
    )
    return {
        "kind": "customer",
        "id": customer_id,
        "name": getattr(cust, "name", None),
        "industry": getattr(cust, "industry", None),
        "tier": getattr(cust, "tier", None),
        "is_anchor": getattr(cust, "is_anchor", False),
        "region": getattr(cust, "region", None),
        "headquarters_pop": getattr(cust, "headquarters_pop", None),
        "secondary_pops": list(getattr(cust, "secondary_pops", []) or []),
        "contract_years": getattr(cust, "contract_years", None),
        "churn_risk": getattr(cust, "churn_risk", None),
        "nps_score": getattr(cust, "nps_score", None),
        "payment_status": getattr(cust, "payment_status", None),
        "tickets_last_quarter": getattr(cust, "tickets_last_quarter", None),
        "expansion_signals": getattr(cust, "expansion_signals", None),
        "currency": getattr(cust, "currency", None),
        "n_services": len(services),
        "total_bandwidth_gbps": round(total_bw, 2),
        "total_mrc_eur": round(total_mrc, 2),
        "services_by_class": dict(by_class),
        "top_corridors": dict(corridors.most_common(5)),
        "services": [
            {
                "id": s.id,
                "class": s.service_class,
                "bandwidth_gbps": s.bandwidth_gbps,
                "endpoint_a_pop": s.endpoint_a_pop,
                "endpoint_b_pop": s.endpoint_b_pop,
                "mrc_eur": s.monthly_recurring_charge_eur,
            }
            for s in services[:20]
        ],
    }


# ─────────────────────── service ───────────────────────


def _service_entity(service_id: str) -> dict[str, Any] | None:
    from src.agents.postsales.service_lookup import get_service
    rec = get_service(service_id)
    if rec is None:
        return None
    sla = rec.contracted_sla if isinstance(rec.contracted_sla, dict) else {}
    return {
        "kind": "service",
        "id": rec.id,
        "customer_id": rec.customer_id,
        "service_class": rec.service_class,
        "commercial_tier": rec.commercial_tier,
        "bandwidth_gbps": rec.bandwidth_gbps,
        "endpoint_a_pop": rec.endpoint_a_pop,
        "endpoint_b_pop": rec.endpoint_b_pop,
        "n_hops": len(rec.service_path),
        "current_path": [
            hop[0] if isinstance(hop, (list, tuple)) else hop
            for hop in rec.service_path
        ],
        "current_path_link_ids": list(rec.path_link_ids),
        "monthly_recurring_charge_eur": rec.monthly_recurring_charge_eur,
        "sla_availability_pct": sla.get("availability_pct_monthly"),
        "sla_mttr_hours": sla.get("mttr_business_hours"),
        "sla_latency_intracontinental": sla.get("latency_ms_p95_intracontinental"),
        "sla_delivery_credit_pct_per_breach": sla.get("delivery_credit_pct_per_breach"),
        "sla_monthly_cap_pct": sla.get("service_credit_cap_pct_monthly"),
    }


# ─────────────────────── POP ───────────────────────


def _pop_entity(pop_id: str) -> dict[str, Any] | None:
    from src.solver.graph import topology
    from src.twin.store.postgres_client import client as pg_client
    pop_id = pop_id.upper()
    view = topology()
    devices_here = [
        n for n in view.graph.nodes()
        if str(n).split("-", 1)[0].upper() == pop_id
    ]
    if not devices_here:
        return None

    pg = pg_client()
    if not pg._services:  # noqa: SLF001
        pg.load_from_manifest()
    services = pg._services  # noqa: SLF001
    customers = pg._customers  # noqa: SLF001

    services_on_pop: list[Any] = []
    for s in services.values():
        for hop in s.service_path:
            host = hop[0] if isinstance(hop, (list, tuple)) else hop
            if str(host).split("-", 1)[0].upper() == pop_id:
                services_on_pop.append(s)
                break

    anchor_customer_ids: Counter[str] = Counter()
    for s in services_on_pop:
        cust = customers.get(s.customer_id)
        if cust and getattr(cust, "is_anchor", False):
            anchor_customer_ids[s.customer_id] += 1

    role_counts: Counter[str] = Counter(
        view.graph.nodes[n].get("role", "?") for n in devices_here
    )

    # Any active cuts touching this POP?
    active_cuts_on_pop: list[str] = []
    try:
        from src.sim.fault_injector import store as fault_store
        for c in fault_store().snapshot():
            if (c.a and c.a.split("-")[0].upper() == pop_id) or \
               (c.b and c.b.split("-")[0].upper() == pop_id):
                active_cuts_on_pop.append(c.link_id)
    except Exception:
        pass

    return {
        "kind": "pop",
        "id": pop_id,
        "n_devices": len(devices_here),
        "role_breakdown": dict(role_counts.most_common()),
        "n_services": len(services_on_pop),
        "n_customers": len({s.customer_id for s in services_on_pop}),
        "n_anchor_customers": len(anchor_customer_ids),
        "top_anchor_customers": [
            {
                "customer_id": cid,
                "name": customers[cid].name if cid in customers else cid,
                "n_services": n,
            }
            for cid, n in anchor_customer_ids.most_common(5)
        ],
        "active_cuts": active_cuts_on_pop,
    }


# ─────────────────────── device ───────────────────────


def _device_entity(hostname: str) -> dict[str, Any] | None:
    from src.agents.mitigation.snow_store import store as snow_store
    from src.solver.graph import topology
    from src.twin.store.postgres_client import client as pg_client
    view = topology()
    if not view.graph.has_node(hostname):
        return None
    attrs = view.graph.nodes[hostname]

    pg = pg_client()
    if not pg._services:  # noqa: SLF001
        pg.load_from_manifest()
    svcs = pg.services_traversing_device(hostname)

    # Open INCs on this device
    open_incs = [
        {"inc_id": i.inc_id, "state": i.state,
         "short_description": i.short_description}
        for i in snow_store().list_open()
        if hostname in i.affected_device_hostnames
    ]

    return {
        "kind": "device",
        "id": hostname,
        "pop": hostname.split("-", 1)[0].upper(),
        "role": attrs.get("role"),
        "vendor": attrs.get("vendor"),
        "site_id": attrs.get("site_id"),
        "n_services_traversing": len(svcs),
        "top_services": [
            {"id": s.id, "customer_id": s.customer_id,
             "class": s.service_class, "bandwidth_gbps": s.bandwidth_gbps}
            for s in svcs[:10]
        ],
        "open_incidents": open_incs,
    }


# ─────────────────────── link ───────────────────────


def _link_entity(link_id: str) -> dict[str, Any] | None:
    from src.solver.capacity_book import book as capacity_book
    from src.solver.graph import topology
    from src.twin.store.postgres_client import client as pg_client

    view = topology()
    triple = view.find_edge(link_id)
    if triple is None:
        return None
    u, v, k = triple
    attrs = view.graph.edges[u, v, k]

    book = capacity_book()
    cap = float(attrs.get("capacity_gbps", 0) or 0)
    committed_all = book.committed_total_all_tenants(link_id)
    per_class: dict[str, float] = {}
    for cls in ("real_time", "critical_data", "standard", "best_effort"):
        # Sum bookings across tenants for the class.
        booked = 0.0
        for (tenant, lid, c), gb in book._booked.items():  # noqa: SLF001
            if lid == link_id and c == cls:
                booked += gb
        per_class[cls] = round(booked, 2)

    # Services traversing this link
    pg = pg_client()
    if not pg._services:  # noqa: SLF001
        pg.load_from_manifest()
    svcs = pg.services_traversing_link(u, v)

    # Reliability projection if we can
    reliability_pct: float | None = None
    try:
        from src.solver.reliability import project_reliability
        rel = project_reliability(view.graph, link_id, horizon_days=90)
        if rel is not None:
            reliability_pct = round(100 * (1.0 - rel.failure_prob), 3)
    except Exception:
        pass

    return {
        "kind": "link",
        "id": link_id,
        "endpoint_a": u,
        "endpoint_b": v,
        "pop_pair": f"{u.split('-')[0]}-{v.split('-')[0]}",
        "link_type": attrs.get("link_type"),
        "capacity_gbps": cap,
        "committed_gbps_all_tenants": round(committed_all, 2),
        "utilisation_pct": (
            round(100 * committed_all / cap, 1) if cap > 0 else None
        ),
        "per_class_committed_gbps": per_class,
        "carrier_id": attrs.get("carrier_id"),
        "cable_system_id": attrs.get("cable_system_id"),
        "latency_ms": attrs.get("latency_ms"),
        "isis_metric": attrs.get("isis_metric"),
        "srlgs": sorted(attrs.get("srlgs", frozenset())),
        "n_services_traversing": len(svcs),
        "top_services": [
            {"id": s.id, "customer_id": s.customer_id,
             "class": s.service_class, "bandwidth_gbps": s.bandwidth_gbps}
            for s in svcs[:10]
        ],
        "reliability_90d_pct": reliability_pct,
    }


# ─────────────────────── INC / change ───────────────────────


def _incident_entity(inc_id: str) -> dict[str, Any] | None:
    from src.agents.mitigation.snow_store import store as snow_store
    inc = snow_store()._records.get(inc_id)  # noqa: SLF001
    if inc is None:
        return None
    age_min = int(
        (datetime.now(UTC) - inc.opened_at.replace(tzinfo=UTC)).total_seconds() / 60
    )
    return {
        "kind": "incident",
        "id": inc.inc_id,
        "state": inc.state,
        "short_description": inc.short_description,
        "affected_link_ids": list(inc.affected_link_ids),
        "affected_device_hostnames": list(inc.affected_device_hostnames),
        "field_engineer_dispatched": inc.field_engineer_dispatched,
        "opened_at": inc.opened_at.isoformat(),
        "age_minutes": age_min,
    }


def _change_entity(change_id: str) -> dict[str, Any] | None:
    from src.agents.postsales.change_ticket_store import store as chg_store
    t = chg_store().get(change_id)
    if t is None:
        return None
    return {
        "kind": "change",
        "id": t.change_id,
        "state": t.state,
        "summary": t.summary,
        "customer_id": t.customer_id,
        "service_id": t.service_id,
        "operator": t.operator,
        "requires_two_person_approval": t.requires_two_person_approval,
        "approvers": list(t.approvers),
        "affected_link_ids": list(t.affected_link_ids),
        "requested_window_start": (
            t.requested_window_start.isoformat()
            if t.requested_window_start else None
        ),
        "requested_window_end": (
            t.requested_window_end.isoformat()
            if t.requested_window_end else None
        ),
        "created_at": t.created_at.isoformat(),
    }


# ─────────────────────── dispatcher ───────────────────────


_DISPATCH = {
    "customer":  _customer_entity,
    "service":   _service_entity,
    "pop":       _pop_entity,
    "device":    _device_entity,
    "link":      _link_entity,
    "incident":  _incident_entity,
    "change":    _change_entity,
}


@router.get("/{kind}/{entity_id:path}")
def get_entity(kind: str, entity_id: str) -> dict[str, Any]:
    """Unified read-only entity lookup. Never 500s — returns 404 for
    unknown IDs, empty shape for IO errors."""
    fn = _DISPATCH.get(kind.lower())
    if fn is None:
        raise HTTPException(
            status_code=400,
            detail=f"unknown entity kind {kind!r} — valid: {sorted(_DISPATCH)}",
        )
    try:
        result = fn(entity_id)
    except Exception as e:
        return {"kind": kind, "id": entity_id, "error": f"lookup_failed: {e}"}
    if result is None:
        raise HTTPException(status_code=404, detail=f"unknown {kind}: {entity_id}")
    return result
