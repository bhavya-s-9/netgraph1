"""NOC dashboard endpoints — read-only aggregations of live network state.

Five routes:
  GET /dashboard/summary    — top-line numbers for the landing page
  GET /dashboard/faults     — ranked fault tickets for the queue view
  GET /dashboard/timeline   — 24h event-volume bucketed by hour
  GET /dashboard/incidents  — open SNOW INCs + change tickets + maint windows
  GET /dashboard/downtime   — per-cut projected downtime + alternate paths

Everything here is deterministic + read-only. No LLM calls. Safe to poll
every 10-30 seconds from the front-end.

Data sources:
  * `src.sim.fault_injector.store()` — active cuts + fire/heal counters
  * `src/splunk_adapter/history.py` — cold-store event counts by severity
  * `src.twin.store.postgres_client` — customers + services (for exposure)
  * `src.agents.mitigation.what_if.what_if_link_down` — per-fault credit math
"""

from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


def _safe_active_cuts() -> list[dict[str, Any]]:
    """Return the sim's active cuts, or [] if the sim isn't loaded (e.g. tests)."""
    try:
        from src.sim.fault_injector import store as fault_store
        return [c.to_dict() for c in fault_store().snapshot()]
    except Exception:
        return []


def _safe_recent_events(hours: int = 24) -> dict[str, Any]:
    """Aggregate event counts from the cold-store JSONL over the last N hours.
    Silent on IO errors — dashboard should never 500 because history is empty."""
    try:
        from src.splunk_adapter.history import search as history_search
        res = history_search(since_hours=hours, limit=1000)
        by_severity: Counter[str] = Counter()
        by_code: Counter[str] = Counter()
        by_site: Counter[str] = Counter()
        for ev in res.matches:
            if s := ev.get("severity"): by_severity[str(s).lower()] += 1
            if c := ev.get("code"):     by_code[str(c)] += 1
            if st := ev.get("site"):    by_site[str(st).upper()] += 1
        return {
            "n_events": res.n_matches,
            "by_severity": dict(by_severity),
            "top_codes": dict(by_code.most_common(5)),
            "top_sites": dict(by_site.most_common(5)),
            "oldest_at": res.oldest_match_at,
            "newest_at": res.newest_match_at,
        }
    except Exception:
        return {
            "n_events": 0, "by_severity": {}, "top_codes": {},
            "top_sites": {}, "oldest_at": None, "newest_at": None,
        }


def _safe_pop_counts() -> dict[str, int]:
    """POP + device + service + customer totals from the manifest."""
    try:
        from src.twin.store.postgres_client import client as pg_client
        pg = pg_client()
        if not pg._customers:  # noqa: SLF001
            pg.load_from_manifest()
        return {
            "customers": len(pg._customers),           # noqa: SLF001
            "services":  len(pg._services),            # noqa: SLF001
            "anchor_customers": sum(
                1 for c in pg._customers.values()      # noqa: SLF001
                if getattr(c, "is_anchor", False)
            ),
        }
    except Exception:
        return {"customers": 0, "services": 0, "anchor_customers": 0}


def _safe_pop_count() -> int:
    """Number of POPs in the current topology."""
    try:
        from src.solver.graph import topology
        view = topology()
        pops: set[str] = set()
        for n in view.graph.nodes():
            code = str(n).split("-", 1)[0].upper()
            if len(code) == 3 and code.isalpha():
                pops.add(code)
        return len(pops)
    except Exception:
        return 0


def _safe_device_online_offline() -> dict[str, int]:
    """Count devices online vs offline. A device is 'offline' if any active
    fiber cut touches it. Everything else is online (this is a heuristic —
    real device-liveness would come from an OpenTelemetry heartbeat, out
    of scope for v2)."""
    try:
        from src.solver.graph import topology
        from src.sim.fault_injector import store as fault_store
        view = topology()
        total = view.graph.number_of_nodes()
        cuts = fault_store().snapshot()
        offline_hosts: set[str] = set()
        for c in cuts:
            if c.a: offline_hosts.add(c.a)
            if c.b: offline_hosts.add(c.b)
        return {
            "online": max(0, total - len(offline_hosts)),
            "offline": len(offline_hosts),
            "total": total,
        }
    except Exception:
        return {"online": 0, "offline": 0, "total": 0}


def _safe_snow_counts() -> dict[str, int]:
    """Counts of open INCs, dispatched engineers, change tickets by state."""
    from collections import Counter
    try:
        from src.agents.mitigation.snow_store import store as snow
        from src.agents.postsales.change_ticket_store import store as chg
        incs = snow().list_all()
        open_incs = [i for i in incs if i.state in ("new", "in_progress", "on_hold")]
        dispatched = sum(1 for i in open_incs if i.field_engineer_dispatched)
        chgs = chg().list()
        by_state: Counter[str] = Counter(t.state for t in chgs)
        return {
            "open_incidents": len(open_incs),
            "engineers_dispatched": dispatched,
            "change_tickets_total": len(chgs),
            "change_draft": by_state.get("draft", 0),
            "change_scheduled": by_state.get("scheduled", 0),
            "change_in_progress": by_state.get("in_progress", 0),
            "change_completed": by_state.get("completed", 0),
        }
    except Exception:
        return {
            "open_incidents": 0, "engineers_dispatched": 0,
            "change_tickets_total": 0, "change_draft": 0,
            "change_scheduled": 0, "change_in_progress": 0,
            "change_completed": 0,
        }


def _safe_maintenance_windows(days_ahead: int = 14) -> list[dict[str, Any]]:
    """Upcoming maintenance windows from the twin store."""
    from datetime import datetime as _dt
    try:
        from src.twin.store.maintenance import upcoming_windows
        wins = upcoming_windows(_dt.now(), days_ahead=days_ahead)
        return [
            {
                "id": w.id,
                "starts_at": w.starts_at.isoformat(),
                "ends_at": w.ends_at.isoformat(),
                "n_devices": len(w.affected_devices),
                "n_links": len(w.affected_links),
                "affected_devices": list(w.affected_devices)[:3],
                "affected_links": list(w.affected_links)[:3],
            }
            for w in wins[:20]
        ]
    except Exception:
        return []


def _credit_exposure_for_cuts(cuts: list[dict[str, Any]]) -> dict[str, Any]:
    """For every active cut, compute credit exposure using the SLA engine.
    Returns aggregate + per-cut so the queue view can show it inline."""
    try:
        from src.agents.mitigation.what_if import what_if_link_down
    except Exception:
        return {"total_credit_eur": 0.0, "total_services": 0,
                "total_breaches": 0, "per_cut": []}
    total_credit = 0.0
    total_services = 0
    total_breaches = 0
    per_cut: list[dict[str, Any]] = []
    now = datetime.now(UTC)
    for cut in cuts:
        # Duration remaining until heal (heal time in UTC).
        try:
            heals = datetime.fromisoformat(cut["heals_at"])
            if heals.tzinfo is None:
                heals = heals.replace(tzinfo=UTC)
            remaining_h = max(0.0, (heals - now).total_seconds() / 3600.0)
        except Exception:
            remaining_h = 4.0
        try:
            impact = what_if_link_down(
                cut["link_id"],
                duration_hours=max(1.0, remaining_h),  # min 1h so SLA math kicks in
                limit=50,
            ).to_dict()
        except Exception:
            impact = {
                "n_services_touched": 0, "n_sla_breaches": 0,
                "total_credit_exposure_eur": 0.0,
            }
        total_credit += impact.get("total_credit_exposure_eur", 0.0)
        total_services += impact.get("n_services_touched", 0)
        total_breaches += impact.get("n_sla_breaches", 0)
        per_cut.append({
            "link_id": cut["link_id"],
            "a": cut.get("a"), "b": cut.get("b"),
            "started_at": cut.get("started_at"),
            "heals_at": cut.get("heals_at"),
            "remaining_hours": round(remaining_h, 2),
            "n_services": impact.get("n_services_touched", 0),
            "n_customers": impact.get("n_customers_touched", 0),
            "n_breaches": impact.get("n_sla_breaches", 0),
            "credit_eur": round(impact.get("total_credit_exposure_eur", 0.0), 2),
            "anchor_customers_hit": impact.get("n_anchor_customers_touched", 0),
            "top_affected": impact.get("affected", [])[:3],
        })
    return {
        "total_credit_eur": round(total_credit, 2),
        "total_services": total_services,
        "total_breaches": total_breaches,
        "per_cut": per_cut,
    }


def _severity_from_cuts_and_events(
    n_cuts: int, events: dict[str, Any], credit_eur: float,
) -> str:
    """One overall network-health severity for the top-of-dashboard chip."""
    if n_cuts >= 3 or credit_eur >= 50_000:
        return "critical"
    if n_cuts >= 1 or credit_eur >= 5_000:
        return "warn"
    critical_events = events.get("by_severity", {}).get("critical", 0)
    error_events = events.get("by_severity", {}).get("error", 0)
    if critical_events > 0 or error_events > 10:
        return "warn"
    return "good"


@router.get("/summary")
def dashboard_summary() -> dict[str, Any]:
    """Top-line landing-page numbers. Cheap enough to poll every 15s."""
    cuts = _safe_active_cuts()
    events_24h = _safe_recent_events(hours=24)
    exposure = _credit_exposure_for_cuts(cuts)
    totals = _safe_pop_counts()
    n_pops = _safe_pop_count()
    devices = _safe_device_online_offline()
    snow = _safe_snow_counts()
    severity = _severity_from_cuts_and_events(
        n_cuts=len(cuts),
        events=events_24h,
        credit_eur=exposure["total_credit_eur"],
    )
    return {
        "as_of": datetime.now(UTC).isoformat(),
        "severity": severity,               # good | warn | critical
        "network": {
            "pops": n_pops,
            "customers": totals["customers"],
            "anchor_customers": totals["anchor_customers"],
            "services": totals["services"],
        },
        "devices": devices,                 # {online, offline, total}
        "active_faults": {
            "n_cuts": len(cuts),
            "n_services_at_risk": exposure["total_services"],
            "n_breaches_pending": exposure["total_breaches"],
            "credit_exposure_eur": exposure["total_credit_eur"],
        },
        "snow": snow,                       # incident + change counts
        "events_last_24h": events_24h,
    }


@router.get("/faults")
def dashboard_faults() -> dict[str, Any]:
    """Ranked fault queue — every active cut as a ticket, sorted by
    credit exposure descending, then by anchor-customer hits."""
    cuts = _safe_active_cuts()
    exposure = _credit_exposure_for_cuts(cuts)
    tickets = sorted(
        exposure["per_cut"],
        key=lambda t: (-t["credit_eur"], -t["anchor_customers_hit"], -t["n_services"]),
    )
    return {
        "as_of": datetime.now(UTC).isoformat(),
        "n_tickets": len(tickets),
        "total_credit_exposure_eur": exposure["total_credit_eur"],
        "total_services_at_risk": exposure["total_services"],
        "tickets": tickets,
    }


# ────────────────── NEW ENDPOINTS ──────────────────


@router.get("/timeline")
def dashboard_timeline(hours: int = 24) -> dict[str, Any]:
    """Event volume bucketed by hour over the last N hours, broken out by
    severity band. Renders as the trend spark on the dashboard."""
    try:
        from src.splunk_adapter.history import search as history_search
        res = history_search(since_hours=hours, limit=5000)
    except Exception:
        return {"as_of": datetime.now(UTC).isoformat(), "hours": hours,
                "buckets": []}
    # Bucket by hour-of-window (0 = oldest, hours-1 = newest).
    now = datetime.now(UTC)
    buckets: list[dict[str, Any]] = [
        {"hour_offset": h, "hour_start": (now - timedelta(hours=hours - h)).isoformat(),
         "error": 0, "warning": 0, "notice": 0, "info": 0, "other": 0, "total": 0}
        for h in range(hours)
    ]
    for ev in res.matches:
        # Real events emitted by the Splunk adapter use `occurred_at` (event
        # time at source) or `received_at` (adapter ingest time). Older
        # shapes used `timestamp`/`ts`/`time` — keep the fallbacks for
        # cross-version compatibility.
        ts_raw = (
            ev.get("occurred_at")
            or ev.get("received_at")
            or ev.get("timestamp")
            or ev.get("ts")
            or ev.get("time")
        )
        if not ts_raw:
            continue
        try:
            ts = datetime.fromisoformat(str(ts_raw).replace("Z", "+00:00"))
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=UTC)
        except Exception:
            continue
        offset_h = int((ts - (now - timedelta(hours=hours))).total_seconds() / 3600)
        if offset_h < 0 or offset_h >= hours:
            continue
        sev = str(ev.get("severity") or "other").lower()
        bucket = buckets[offset_h]
        if sev in ("error", "warning", "notice", "info"):
            bucket[sev] += 1
        else:
            bucket["other"] += 1
        bucket["total"] += 1
    return {
        "as_of": datetime.now(UTC).isoformat(),
        "hours": hours,
        "buckets": buckets,
        "peak_total": max((b["total"] for b in buckets), default=0),
    }


@router.get("/incidents")
def dashboard_incidents() -> dict[str, Any]:
    """Unified SNOW view: open INCs + change tickets + upcoming maintenance."""
    try:
        from src.agents.mitigation.snow_store import store as snow
        from src.agents.postsales.change_ticket_store import store as chg
    except Exception:
        return {
            "as_of": datetime.now(UTC).isoformat(),
            "open_incidents": [], "change_tickets": [],
            "upcoming_maintenance": [],
        }
    incs = [
        {
            "inc_id": i.inc_id,
            "state": i.state,
            "affected_link_ids": list(i.affected_link_ids),
            "affected_device_hostnames": list(i.affected_device_hostnames),
            "field_engineer_dispatched": i.field_engineer_dispatched,
            "opened_at": i.opened_at.isoformat(),
            "age_minutes": int(
                (datetime.now(UTC) - i.opened_at.replace(tzinfo=UTC)).total_seconds() / 60
            ),
            "short_description": i.short_description,
        }
        for i in snow().list_open()
    ]
    incs.sort(key=lambda i: (-i["age_minutes"]))
    # Change tickets — show non-completed first (they're actionable), then
    # a few recently-completed for context.
    all_chgs = chg().list()
    active_chgs = [
        t for t in all_chgs if t.state not in ("completed", "cancelled")
    ]
    completed_chgs = [t for t in all_chgs if t.state == "completed"]
    def _chg_dict(t: Any) -> dict[str, Any]:
        return {
            "change_id": t.change_id,
            "service_id": t.service_id,
            "customer_id": t.customer_id,
            "state": t.state,
            "summary": t.summary,
            "requires_two_person_approval": t.requires_two_person_approval,
            "approvers": list(t.approvers),
            "requested_window_start": (
                t.requested_window_start.isoformat()
                if t.requested_window_start else None
            ),
            "requested_window_end": (
                t.requested_window_end.isoformat()
                if t.requested_window_end else None
            ),
            "affected_link_ids": list(t.affected_link_ids)[:3],
        }
    return {
        "as_of": datetime.now(UTC).isoformat(),
        "open_incidents": incs,
        "change_tickets": {
            "active": [_chg_dict(t) for t in active_chgs[:20]],
            "recently_completed": [_chg_dict(t) for t in completed_chgs[:5]],
        },
        "upcoming_maintenance": _safe_maintenance_windows(days_ahead=14),
    }


@router.get("/downtime")
def dashboard_downtime() -> dict[str, Any]:
    """Per-cut projected downtime + alternate-path availability.
    Answers the operator's 'when do these come back and do we have plan B?'"""
    from src.solver.graph import topology as _topology
    from src.solver.kshortest import yen_k_shortest

    cuts = _safe_active_cuts()
    view = _topology()
    g = view.graph

    rows: list[dict[str, Any]] = []
    total_alt_paths = 0
    total_isolated = 0
    for cut in cuts:
        a = cut.get("a")
        b = cut.get("b")
        remaining_h = 0.0
        try:
            heals = datetime.fromisoformat(cut["heals_at"])
            if heals.tzinfo is None:
                heals = heals.replace(tzinfo=UTC)
            remaining_h = max(0.0, (heals - datetime.now(UTC)).total_seconds() / 3600.0)
        except Exception:
            pass
        # k-shortest between the same endpoints — the graph loader already
        # excludes the cut link, so any path returned uses different edges.
        alt_paths_n = 0
        alt_latencies: list[float] = []
        if a and b and g.has_node(a) and g.has_node(b):
            try:
                paths = yen_k_shortest(g, a, b, k=3)
                alt_paths_n = len(paths)
                alt_latencies = [round(p.total_latency_ms, 2) for p in paths[:3]]
            except Exception:
                alt_paths_n = 0
        total_alt_paths += alt_paths_n
        if alt_paths_n == 0:
            total_isolated += 1
        rows.append({
            "link_id": cut.get("link_id"),
            "a": a, "b": b,
            "started_at": cut.get("started_at"),
            "heals_at": cut.get("heals_at"),
            "remaining_hours": round(remaining_h, 2),
            "n_alternate_paths": alt_paths_n,
            "alt_latencies_ms": alt_latencies,
            "isolated": alt_paths_n == 0,
        })
    return {
        "as_of": datetime.now(UTC).isoformat(),
        "n_active_cuts": len(cuts),
        "total_alternate_paths": total_alt_paths,
        "cuts_with_no_alternate": total_isolated,
        "per_cut": rows,
    }
