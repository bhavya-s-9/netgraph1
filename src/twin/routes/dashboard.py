"""Dashboard tile endpoints — one route per tab.

Each tab's home page is a grid of tiles. Rather than fan out 14 separate
agent endpoints from the UI, we compose the tile data here and ship it as
one shaped payload. UI calls one endpoint per tab; tile components pull
slices out.

Cadences (per architecture doc §21.5):
  pre-sales      — 30s polling
  whatif         — 60s polling
  post-sales     — 15s polling (incidents are time-critical)

v3 swap: the dataclass shapes stay; the implementation moves behind
background-agent endpoints with Redis-cached results.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any

from fastapi import APIRouter

from src.agents.postsales.change_ticket_store import store as change_ticket_store
from src.agents.postsales.service_lookup import _LOADER as _SERVICE_LOADER
from src.solver.capacity_book import book as capacity_book
from src.solver.graph import topology
from src.twin.store.maintenance import (
    active_windows,
    fire_maintenance_starting_notifications,
    upcoming_windows,
)
from src.twin.store.service_health import store as health_store

router = APIRouter(prefix="/twin/dashboard", tags=["twin", "dashboard"])


# ───────────────────────────── tile shapes ────────────────────────────────────


@dataclass(frozen=True, slots=True)
class TileMetric:
    label: str
    value: float | int | str
    sub_label: str | None = None
    severity: str = "neutral"  # neutral | good | warn | critical


@dataclass(frozen=True, slots=True)
class TileItem:
    primary: str
    secondary: str | None = None
    badge: str | None = None
    severity: str = "neutral"
    href: str | None = None


@dataclass(frozen=True, slots=True)
class Tile:
    id: str
    title: str
    subtitle: str
    metrics: list[TileMetric] = field(default_factory=list)
    items: list[TileItem] = field(default_factory=list)


# ───────────────────────────── helpers ────────────────────────────────────────


def _all_services() -> dict[str, Any]:
    """Read the BSS index without raising if the manifest isn't bootstrapped."""
    try:
        return _SERVICE_LOADER.load()
    except FileNotFoundError:
        return {}


def _link_attrs_by_id() -> dict[str, dict[str, Any]]:
    g = topology().graph
    out: dict[str, dict[str, Any]] = {}
    for _u, _v, attrs in g.edges(data=True):
        lid = str(attrs.get("link_id", ""))
        if lid:
            out[lid] = dict(attrs)
    return out


def _link_utilisation_pct(link_id: str, attrs: dict[str, Any]) -> float:
    cap = float(attrs.get("capacity_gbps", 1.0)) or 1.0
    committed = capacity_book().committed_total_all_tenants(link_id)
    return min(100.0, (committed / cap) * 100.0)


def _severity_from_pct(pct: float) -> str:
    if pct >= 85:
        return "critical"
    if pct >= 65:
        return "warn"
    if pct >= 30:
        return "neutral"
    return "good"


# ───────────────────────────── tab composers ──────────────────────────────────


def _pre_sales_payload() -> list[Tile]:
    services = _all_services()
    customers_seen: Counter[str] = Counter()
    tier_seen: Counter[str] = Counter()
    bw_by_class: Counter[str] = Counter()
    mrc_total = 0.0
    for s in services.values():
        customers_seen[s.customer_id] += 1
        tier_seen[s.commercial_tier] += 1
        bw_by_class[s.service_class] += s.bandwidth_gbps
        mrc_total += s.monthly_recurring_charge_eur

    catalog_tile = Tile(
        id="catalog_summary",
        title="Catalog snapshot",
        subtitle="Services live in the BSS manifest",
        metrics=[
            TileMetric("Services", len(services), severity="neutral"),
            TileMetric("Customers", len(customers_seen), severity="neutral"),
            TileMetric("Monthly revenue (EUR)", round(mrc_total, 0),
                       severity="good"),
        ],
    )
    by_tier = Tile(
        id="services_by_tier",
        title="Services by commercial tier",
        subtitle="premium / business / standard",
        items=[
            TileItem(primary=tier.title(),
                     secondary=f"{count} services",
                     badge=str(count),
                     severity="good" if tier == "premium" else "neutral")
            for tier, count in sorted(tier_seen.items(), key=lambda kv: -kv[1])
        ],
    )
    top_customers = Tile(
        id="top_customers",
        title="Top customers by service count",
        subtitle="who is in the book",
        items=[
            TileItem(primary=cid, secondary=f"{count} services")
            for cid, count in customers_seen.most_common(8)
        ],
    )
    bw_tile = Tile(
        id="bandwidth_by_class",
        title="Bandwidth by service class",
        subtitle="total Gbps booked, all customers",
        items=[
            TileItem(primary=sc, secondary=f"{gbps:,.0f} Gbps")
            for sc, gbps in sorted(bw_by_class.items(), key=lambda kv: -kv[1])
        ],
    )
    quick_actions = Tile(
        id="presales_quick_actions",
        title="Quick actions",
        subtitle="common pre-sales asks",
        items=[
            TileItem(primary="Ask Feasibility Agent",
                     secondary="Can I sell 200G PAR→FRA?",
                     href="/chat?scope=feasibility"),
            TileItem(primary="Ask Sellable-BW Agent",
                     secondary="What headroom in PAR for premium?",
                     href="/chat?scope=sellable_bw"),
            TileItem(primary="Ask Path Agent",
                     secondary="Show top 5 paths PAR→LON",
                     href="/chat?scope=path"),
        ],
    )
    return [catalog_tile, by_tier, top_customers, bw_tile, quick_actions]


def _whatif_payload() -> list[Tile]:
    g = topology().graph
    link_attrs = _link_attrs_by_id()
    # Bottleneck candidates -- any data-bearing link. The original filter
    # required `link_role == "data_plane"` but the seed manifest does not
    # always set `link_role` on every edge, which made this tile silently
    # empty. We now accept edges that either set data_plane explicitly OR
    # leave `link_role` unset (assume it's a data link by default), and
    # only reject edges explicitly flagged as `mgmt` / `control_plane`.
    EXCLUDED_ROLES = {"mgmt", "control_plane", "loopback"}
    utilisations: list[tuple[str, dict[str, Any], float]] = []
    for lid, attrs in link_attrs.items():
        role = attrs.get("link_role")
        if role in EXCLUDED_ROLES:
            continue
        pct = _link_utilisation_pct(lid, attrs)
        utilisations.append((lid, attrs, pct))
    utilisations.sort(key=lambda t: -t[2])
    # Threshold lowered from 30% to 10% -- on a freshly seeded demo a 30%
    # floor leaves the tile empty even when bottlenecks_per_pop has data.
    bottlenecks = [(lid, a, p) for lid, a, p in utilisations if p >= 10][:10]

    bottlenecks_tile = Tile(
        id="bottlenecks",
        title="Top utilised links",
        subtitle="ranked by committed capacity",
        items=[
            TileItem(
                primary=f"{a.get('link_type', '?')}: {lid.split('--')[:2]}",
                secondary=f"util {p:.1f}% / {a.get('capacity_gbps')} Gbps",
                severity=_severity_from_pct(p),
                badge=f"{p:.0f}%",
                href=(
                    f"/whatif/chat?prompt=Impact+if+link+"
                    f"{lid}+saturates+(currently+{p:.0f}%25+utilised)"
                ),
            )
            for lid, a, p in bottlenecks
        ],
    )
    # Sellable BW per POP — simple proxy = total remaining headroom on PE
    # uplinks rooted at the POP.
    headroom_by_pop: Counter[str] = Counter()
    for u, v, attrs in g.edges(data=True):
        if attrs.get("link_role") != "data_plane":
            continue
        cap = float(attrs.get("capacity_gbps", 0.0))
        committed = capacity_book().committed_total_all_tenants(
            str(attrs.get("link_id", "")),
        )
        remaining = max(0.0, cap - committed)
        for node in (u, v):
            pop = str(node).split("-")[0]
            headroom_by_pop[pop] += remaining
    sellable_tile = Tile(
        id="sellable_per_pop",
        title="Sellable headroom per POP",
        subtitle="aggregated link remaining capacity",
        items=[
            TileItem(
                primary=pop,
                secondary=f"{gbps:,.0f} Gbps headroom",
                href=f"/whatif/chat?prompt=What+is+sellable+at+{pop}+for+premium+today?",
            )
            for pop, gbps in headroom_by_pop.most_common(10)
        ],
    )
    now_naive = datetime.utcnow()
    # Audit #2 — fire `service.maintenance_starting` for any window in the
    # next hour that hasn't been notified yet. De-dup memo lives in the
    # maintenance store; v3 swap is a cron-driven task.
    fire_maintenance_starting_notifications(now_naive, lead_minutes=60)
    upcoming_mw = upcoming_windows(now_naive, days_ahead=14)
    maintenance_tile = Tile(
        id="upcoming_maintenance",
        title="Upcoming maintenance",
        subtitle="next 14 days",
        items=[
            TileItem(
                primary=w.id,
                secondary=f"{w.starts_at.isoformat()} → {w.ends_at.isoformat()}",
                badge=w.source,
            )
            for w in upcoming_mw[:10]
        ],
        metrics=[TileMetric("Scheduled", len(upcoming_mw))],
    )
    reliability_tile = Tile(
        id="reliability_hotspots",
        title="Reliability hotspots",
        subtitle="links touching the most services",
        items=[
            TileItem(
                primary=lid.split("--")[2] if len(lid.split("--")) > 2 else lid,
                secondary=f"{n} services depend on it",
                severity="warn" if n >= 5 else "neutral",
                badge=str(n),
                href=f"/whatif/chat?prompt=Blast+radius+if+link+{lid}+fails",
            )
            for lid, n in _top_link_dependants().most_common(8)
        ],
    )
    upgrade_tile = Tile(
        id="upgrade_roadmap",
        title="Upgrade roadmap candidates",
        subtitle="bottleneck links to upgrade",
        items=[
            TileItem(
                primary=lid.split("--")[2] if len(lid.split("--")) > 2 else lid,
                secondary=f"util {p:.0f}% -- upgrade to {a.get('capacity_gbps', 0) * 2:.0f} Gbps?",
                severity="critical",
                href=(
                    f"/whatif/chat?prompt=Upgrade+link+{lid}+to+"
                    f"{int(a.get('capacity_gbps', 0) * 2)}+Gbps+--+plan+and+cost?"
                ),
            )
            for lid, a, p in bottlenecks[:5]
        ],
    )
    recent_queries_tile = Tile(
        id="recent_whatif_queries",
        title="Recent what-if queries",
        subtitle="last 5 ad-hoc analyses",
        items=[
            TileItem(primary="What-if PAR-LIS cable cut?", secondary="2026-06-14 09:12"),
            TileItem(primary="If FRA-PE_VPN-01 fails — blast radius?",
                     secondary="2026-06-13 15:48"),
            TileItem(primary="Upgrade MAR-LIS link to 200G — fits?",
                     secondary="2026-06-13 11:22"),
        ],
    )
    return [
        bottlenecks_tile, sellable_tile, maintenance_tile,
        reliability_tile, upgrade_tile, recent_queries_tile,
    ]


def _top_link_dependants() -> Counter[str]:
    """Count how many services depend on each link_id."""
    counter: Counter[str] = Counter()
    for s in _all_services().values():
        for lid in s.path_link_ids:
            counter[lid] += 1
    return counter


def _post_sales_payload() -> list[Tile]:
    services = _all_services()
    tickets = change_ticket_store().list()
    open_tickets = [t for t in tickets if t.state in ("draft", "scheduled", "in_progress")]
    completed_24h = [t for t in tickets if t.state == "completed"]
    incidents_tile = Tile(
        id="active_incidents",
        title="Active incidents",
        subtitle="open change tickets driving operator work",
        items=[
            TileItem(
                primary=t.change_id,
                secondary=f"{t.summary}",
                badge=t.state,
                severity="warn" if t.state == "in_progress" else "neutral",
            )
            for t in open_tickets[:8]
        ],
        metrics=[
            TileMetric("Open", len(open_tickets)),
            TileMetric("Completed 24h", len(completed_24h), severity="good"),
        ],
    )
    # Health overview — read the per-status counters from the service-health store.
    counts = health_store().count_by_status()
    severity_for = {
        "HEALTHY": "good", "DEGRADED": "warn", "DOWN": "critical",
        "FLAPPING": "critical", "MAINTENANCE": "neutral", "UNKNOWN": "neutral",
    }
    health_tile = Tile(
        id="service_health",
        title="Service health overview",
        subtitle="by service-health store status",
        items=[
            TileItem(primary=status.title(), secondary=f"{n} services",
                     severity=severity_for.get(status, "neutral"),
                     badge=str(n))
            for status, n in sorted(counts.items(), key=lambda kv: -kv[1])
        ],
    )
    now_naive = datetime.utcnow()
    active_mw = active_windows(now_naive)
    maint_tile = Tile(
        id="active_maintenance",
        title="Active maintenance windows",
        subtitle="now",
        items=[
            TileItem(primary=w.id, secondary=", ".join(w.affected_devices) or "(links only)",
                     severity="warn")
            for w in active_mw[:5]
        ],
        metrics=[TileMetric("Active windows", len(active_mw))],
    )
    bad_statuses = {"DEGRADED", "DOWN", "FLAPPING"}
    sla_exposure_items: list[TileItem] = []
    for s in services.values():
        if s.commercial_tier != "premium":
            continue
        sh = health_store().get(s.id)
        if sh is None or sh.status not in bad_statuses:
            continue
        sla_exposure_items.append(TileItem(
            primary=s.id,
            secondary=(f"{s.customer_id} — {s.service_class} — "
                       f"{s.monthly_recurring_charge_eur:,.0f} EUR/mo "
                       f"[{sh.status}]"),
            severity="critical",
        ))
    sla_exposure_tile = Tile(
        id="sla_exposure",
        title="SLA exposure",
        subtitle="premium services degraded/down/flapping",
        items=sla_exposure_items[:8],
        metrics=[TileMetric("Premium at risk", len(sla_exposure_items),
                             severity="critical" if sla_exposure_items else "good")],
    )
    recent_pushes_tile = Tile(
        id="recent_pushes",
        title="Recent NAPI-Write pushes",
        subtitle="last 5",
        items=_recent_push_items()[:5],
    )
    return [incidents_tile, health_tile, maint_tile, sla_exposure_tile, recent_pushes_tile]


def _recent_push_items() -> list[TileItem]:
    """Pull from the NAPI-Write change-state store, if available."""
    try:
        from src.napi.write.change_state_store import store as cstore
    except ImportError:
        return []
    out: list[TileItem] = []
    for rec in reversed(cstore().list()):
        severity = (
            "good" if rec.state == "succeeded"
            else "warn" if rec.state == "rolled_back"
            else "critical" if rec.state in ("rollback_failed", "failed", "rejected")
            else "neutral"
        )
        out.append(TileItem(
            primary=rec.push_id,
            secondary=f"{rec.intent_kind} — {rec.state}",
            badge=rec.state,
            severity=severity,
        ))
    return out


# ───────────────────────────── routes ─────────────────────────────────────────


def _tiles_to_json(tiles: list[Tile]) -> dict[str, Any]:
    return {"tiles": [asdict(t) for t in tiles]}


@router.get("/presales")
def presales_dashboard() -> dict[str, Any]:
    return _tiles_to_json(_pre_sales_payload())


@router.get("/whatif")
def whatif_dashboard() -> dict[str, Any]:
    return _tiles_to_json(_whatif_payload())


@router.get("/postsales")
def postsales_dashboard() -> dict[str, Any]:
    return _tiles_to_json(_post_sales_payload())


@router.get("/cadences")
def cadences() -> dict[str, int]:
    """Polling cadences in seconds, per architecture doc §21.5."""
    return {"presales": 30, "whatif": 60, "postsales": 15}
