"""Deterministic runtime traffic layer.

Fills the gap the audit surfaced: the sim seeds `CapacityBook` from the ~8,800
manifest services (COMMITTED bandwidth) but has no notion of what those
services are actually PUSHING right now, and no notion of ambient
background/transit traffic. Every UI panel that asks "how loaded is this
link?" today reads `committed / capacity`, which is the peak-reservation
view, not the live view.

Model
-----

For each link L with physical capacity C we compute three quantities:

    service_traffic_gbps   Σ over services S traversing L:
                             S.bandwidth_gbps × class_time_factor(S.class, at)
                           i.e. every reservation applies a class- and
                           time-dependent utilisation factor to its committed
                           bandwidth. Real_time flows are near-full at office
                           hours, mostly idle at 03:00; batch/standard is
                           heavier off-hours.
                           NEVER touches non-committed bandwidth — a service
                           that isn't on link L contributes nothing to L.

    background_traffic     ambient (IP transit, iBGP, ping, other tenants
                           whose commitments we didn't model). Role-scaled:
                             P↔P                      15 % of C
                             PE↔P                      8 % of C
                             local_loop / branch       3 % of C
                             RR / mgmt / control       2 % of C
                             other                     5 % of C
                           Multiplied by the same time factor. Then BOUNDED
                           so `service_traffic + background ≤ 0.95 × C` —
                           we never fabricate traffic that violates the
                           physical ceiling.

    current_traffic        service_traffic + background
                           clamped to [0, 0.95 × C] (see overload note below)

Overload semantics
------------------
If `service_traffic > 0.95 × C` (the seeder already booked more than the
link can physically carry — a real bug in the current manifest seed), we
DO NOT clamp the customer traffic and DO NOT add background. We set
`status = OVERLOADED` and `current_traffic = service_traffic` so the
condition surfaces to the operator instead of being hidden by a clamp.

Class breakdown
---------------
`class_breakdown` sums the service contribution per class exactly; the
background is attributed to `"standard"` — the simplest reconciliation
rule that satisfies `sum(breakdown) == current_traffic`.

Determinism
-----------
Same `(seed, at bucketed to the hour)` → identical numbers for the whole
network. `snapshot_hash()` fingerprints the state; a Proof carrying that
hash can be replayed against a rebuilt snapshot to verify what the solver
saw.

This is intentionally minimal. It is NOT trying to reproduce every ripple
of a real telecom load pattern — that's the historian's job. It's just
enough that:

  1. Every link with services on it shows real traffic derived from those
     services.
  2. Every link WITHOUT services still shows something plausible
     (background), not a misleading 0 %.
  3. `committed`, `current_traffic`, `sellable` are three distinct
     quantities with their own semantics.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from src.solver.status import TraceStatus


# ────────────────────────────────────────────────────────────────────────────
# Config: class × time-bucket utilisation factors.
#
# time_bucket ∈ {"peak", "off", "weekend"}
#   peak     = weekday, 08:00-18:59 UTC
#   off      = weekday, other hours
#   weekend  = Sat / Sun, any hour
#
# Values are "of committed bandwidth, what fraction is instantaneously
# flowing?". Chosen to reflect service-class semantics:
#
#   real_time      : voice/video, heavy during office hours, idle at night
#   critical_data  : ERP / trading, follows business hours
#   business_data  : ordinary business apps, slightly lower
#   standard       : email, batch, backups — runs 24/7, off-hours heavier
#   best_effort    : opportunistic — takes any capacity available
# ────────────────────────────────────────────────────────────────────────────
CLASS_TIME_FACTORS: dict[str, dict[str, float]] = {
    "real_time":              {"peak": 0.85, "off": 0.30, "weekend": 0.10},
    "business_talk_voice":    {"peak": 0.85, "off": 0.30, "weekend": 0.10},
    "critical_data":          {"peak": 0.70, "off": 0.35, "weekend": 0.20},
    "cloud_connect_premium":  {"peak": 0.75, "off": 0.35, "weekend": 0.20},
    "cloud_connect":          {"peak": 0.65, "off": 0.35, "weekend": 0.20},
    "regulatory_sovereign":   {"peak": 0.50, "off": 0.30, "weekend": 0.20},
    "business_data":          {"peak": 0.60, "off": 0.25, "weekend": 0.15},
    "standard":               {"peak": 0.75, "off": 0.40, "weekend": 0.30},
    "best_effort":            {"peak": 0.90, "off": 0.20, "weekend": 0.15},
    "iot_telemetry":          {"peak": 0.60, "off": 0.55, "weekend": 0.50},
}

# Fallback for classes not in the table above.
DEFAULT_CLASS_FACTOR = {"peak": 0.55, "off": 0.30, "weekend": 0.20}


# Role-pair background weights (fraction of physical capacity).
# Keyed by frozenset of two role tokens; unordered.
def _role_bg_fraction(role_a: str | None, role_b: str | None) -> float:
    r = frozenset({(role_a or "").upper(), (role_b or "").upper()})
    # Core-to-core backbone: high ambient.
    if r <= {"P"} or r == {"P", "SPINE"} or r == {"SPINE"}:
        return 0.15
    # Aggregation / PE edge.
    if r <= {"P", "PE_VPN", "PE_INTERNET", "PE"}:
        return 0.08
    if "LEAF" in r or "AGG_SW" in r:
        return 0.06
    # Reflector / management / control.
    if "RR" in r or "MGMT_SW" in r:
        return 0.02
    # Customer-facing access (local loop / branch).
    if "CE" in r or "VCPE" in r or "SDWAN_EDGE" in r:
        return 0.03
    # Unknown mix: modest default.
    return 0.05


GLOBAL_LINK_CEILING_FRACTION = 0.95  # matches capacity_book.py


def _time_bucket(at: datetime) -> str:
    """Deterministic bucket from a UTC datetime."""
    if at.weekday() >= 5:
        return "weekend"
    return "peak" if 8 <= at.hour <= 18 else "off"


def _class_factor(cls: str, bucket: str) -> float:
    return CLASS_TIME_FACTORS.get(cls, DEFAULT_CLASS_FACTOR)[bucket]


def _time_factor_scalar(bucket: str) -> float:
    """Applied to the ROLE_BG background — same weekday/hour envelope as
    services, so background rises and falls with the business day rather
    than being a flat number."""
    return {"peak": 1.0, "off": 0.5, "weekend": 0.35}[bucket]


def _per_link_jitter(seed: int, link_id: str, bucket: str) -> float:
    """±5 % deterministic perturbation so two links with identical inputs
    don't produce byte-identical numbers. Bucketed hash → same at within
    the hour, drifts across hours."""
    h = hashlib.sha256(f"{seed}:{link_id}:{bucket}".encode("utf-8")).digest()
    n = int.from_bytes(h[:4], "big", signed=False)
    # Map uint32 → [-0.05, +0.05]
    return ((n / 0xFFFFFFFF) - 0.5) * 0.10


# ────────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class LinkTraffic:
    """Point-in-time traffic snapshot for a single link.

    Every field is explicit — no 0.0 conflates with "unknown". The `status`
    field is authoritative:

      COMPUTED    all quantities are meaningful
      NO_TRAFFIC  the link is declared and empty (0.0 is legit)
      OVERLOADED  service_traffic already exceeds 95 % ceiling; background=0
      UNKNOWN     link not in the traffic snapshot (undeclared / no capacity)
    """

    link_id: str
    physical_gbps: float
    committed_gbps: float
    service_traffic_gbps: float
    background_traffic_gbps: float
    current_traffic_gbps: float
    class_breakdown: dict[str, float]
    status: TraceStatus
    at: datetime
    seed: int

    @property
    def current_utilisation_pct(self) -> float:
        if self.physical_gbps <= 0:
            return 0.0
        return round(100.0 * self.current_traffic_gbps / self.physical_gbps, 2)

    @property
    def committed_utilisation_pct(self) -> float:
        if self.physical_gbps <= 0:
            return 0.0
        return round(100.0 * self.committed_gbps / self.physical_gbps, 2)

    def as_dict(self) -> dict[str, Any]:
        return {
            "link_id": self.link_id,
            "physical_gbps": self.physical_gbps,
            "committed_gbps": round(self.committed_gbps, 3),
            "service_traffic_gbps": round(self.service_traffic_gbps, 3),
            "background_traffic_gbps": round(self.background_traffic_gbps, 3),
            "current_traffic_gbps": round(self.current_traffic_gbps, 3),
            "current_utilisation_pct": self.current_utilisation_pct,
            "committed_utilisation_pct": self.committed_utilisation_pct,
            "class_breakdown": {
                k: round(v, 3) for k, v in self.class_breakdown.items() if v > 0.0
            },
            "status": self.status.value,
            "at": self.at.isoformat(),
            "seed": self.seed,
        }


@dataclass
class TrafficStateStats:
    links_scanned: int = 0
    links_with_traffic: int = 0
    links_no_traffic: int = 0
    links_overloaded: int = 0
    links_unknown: int = 0
    total_service_gbps: float = 0.0
    total_background_gbps: float = 0.0
    total_current_gbps: float = 0.0
    at_bucket: str = ""


@dataclass
class TrafficState:
    """Runtime traffic snapshot for the whole network.

    Populated by `initialize(view, book, services)` — typically at sim
    startup, right after `capacity_seeder`. Recomputed on demand via
    `recompute(at=...)` (cheap: O(services) + O(links)).
    """

    seed: int = 42
    _snapshots: dict[str, LinkTraffic] = field(default_factory=dict)
    _at: datetime | None = None
    _hash: str | None = None
    _lock: threading.Lock = field(default_factory=threading.Lock)
    stats: TrafficStateStats = field(default_factory=TrafficStateStats)

    # ── public API ───────────────────────────────────────────────────────
    def initialize(
        self,
        view: Any,                        # solver.graph.TopologyView
        book: Any,                        # solver.capacity_book.CapacityBook
        services: dict[str, Any] | list[Any] | None = None,
        *,
        at: datetime | None = None,
    ) -> TrafficStateStats:
        """Build the initial snapshot from the current topology + capacity
        book + service registry. Idempotent — subsequent calls at the same
        `at` produce the same snapshot."""
        return self._recompute(view=view, book=book, services=services, at=at)

    def recompute(self, at: datetime | None = None) -> TrafficStateStats:
        """Re-derive with a new `at` timestamp against the last-supplied
        view/book/services. Cheap enough to call per solver invocation, but
        by default callers can just rely on the initialize-time snapshot."""
        if self._view is None or self._book is None:
            raise RuntimeError(
                "TrafficState.recompute called before initialize(); "
                "the sim must call initialize(view, book, services) first."
            )
        return self._recompute(
            view=self._view, book=self._book, services=self._services, at=at
        )

    def snapshot_for_link(
        self, link_id: str, at: datetime | None = None,
    ) -> LinkTraffic:
        """LinkTraffic for a single link.

        Cache-first: if `at` matches the cached bucket (or is None), returns
        the cached entry in O(1).

        Otherwise (caller passed a different-bucket `at`), we recompute the
        single-link snapshot deterministically for the requested bucket
        without touching the cache. This preserves the invariant

            same (seed, view, book, services, at-bucket) → same LinkTraffic

        which is required for reproducibility across time-of-day queries.

        UNKNOWN is returned ONLY when the link is genuinely not in the
        traffic state (undeclared in the book, or `initialize` was never
        called) — never merely because the cache is stale for a different
        bucket.
        """
        # Cache hit — matching bucket or default.
        if at is None or (self._at is not None and _same_bucket(at, self._at)):
            hit = self._snapshots.get(link_id)
            if hit is not None:
                return hit
            # Not in cache. If we have the view/book/services, compute for
            # cached bucket. Else UNKNOWN.
            if self._view is not None and self._book is not None:
                return self._compute_single_link(link_id, self._at or _now())
            return _unknown_link_snapshot(link_id, at or _now())

        # Different-bucket request — compute on demand without touching cache.
        if self._view is None or self._book is None:
            return _unknown_link_snapshot(link_id, at)
        return self._compute_single_link(link_id, at)

    def _compute_single_link(self, link_id: str, at: datetime) -> LinkTraffic:
        """Deterministically compute one link's LinkTraffic for a given `at`.

        Reuses the same math as the bulk `_recompute` — extracted so the
        single-link path (different-bucket queries from callers like CP-SAT)
        stays byte-identical to the bulk path for the same bucket."""
        view = self._view
        book = self._book
        assert view is not None and book is not None
        g = view.graph
        # Find edge for this link_id.
        triple = view.find_edge(link_id) if hasattr(view, "find_edge") else None
        if triple is None:
            return _unknown_link_snapshot(link_id, at)
        u, v, key = triple
        cap = book.link_capacity(link_id)
        if cap is None:
            return _unknown_link_snapshot(link_id, at)
        bucket = _time_bucket(at)

        # Recompute service contribution for JUST this link.
        svc_by_class = _service_contribution_for_link(
            g, self._services, link_id, u, v, bucket,
        )
        role_a = g.nodes[u].get("role")
        role_b = g.nodes[v].get("role")
        return _compute_link_traffic(
            link_id=link_id,
            cap_f=float(cap),
            svc_by_class=svc_by_class,
            role_a=role_a,
            role_b=role_b,
            committed=book.committed_total_all_tenants(link_id),
            bucket=bucket,
            seed=self.seed,
            at=at,
        )

    def all_snapshots(self) -> dict[str, LinkTraffic]:
        return dict(self._snapshots)

    def snapshot_hash(self) -> str:
        """SHA-256 that fingerprints the whole traffic state. Deterministic
        given the same (seed, at, view topology, book snapshot)."""
        if self._hash is None:
            self._hash = self._compute_hash()
        return self._hash

    def at(self) -> datetime | None:
        return self._at

    def is_initialized(self) -> bool:
        return self._at is not None

    def reset(self) -> None:
        with self._lock:
            self._snapshots.clear()
            self._at = None
            self._hash = None
            self._view = None
            self._book = None
            self._services = None

    # ── implementation ───────────────────────────────────────────────────
    _view: Any | None = None
    _book: Any | None = None
    _services: Any | None = None

    def _recompute(
        self,
        view: Any,
        book: Any,
        services: dict[str, Any] | list[Any] | None,
        at: datetime | None,
    ) -> TrafficStateStats:
        at = at or _now()
        bucket = _time_bucket(at)

        # Normalise services → iterable of objects with .service_path,
        # .service_class, .bandwidth_gbps
        svc_iter = _iter_services(services)

        # First pass: sum service contributions per link, per class.
        # We reuse the graph to resolve consecutive (device_a, device_b)
        # pairs on a service_path to a link_id.
        g = view.graph
        per_link_by_class: dict[str, dict[str, float]] = {}
        for svc in svc_iter:
            path = getattr(svc, "service_path", None) or ()
            if len(path) < 2:
                continue
            bw = float(getattr(svc, "bandwidth_gbps", 0.0) or 0.0)
            if bw <= 0:
                continue
            cls = str(getattr(svc, "service_class", "standard"))
            factor = _class_factor(cls, bucket)
            live = bw * factor
            hosts = [h[0] if isinstance(h, (list, tuple)) else h for h in path]
            for i in range(len(hosts) - 1):
                a, b = hosts[i], hosts[i + 1]
                lid = _resolve_link_id(g, a, b)
                if lid is None:
                    continue
                d = per_link_by_class.setdefault(lid, {})
                d[cls] = d.get(cls, 0.0) + live

        # Second pass: for every DECLARED link in the book, compute the
        # LinkTraffic (service + background + status). Un-declared links
        # are handled on-demand via `snapshot_for_link()`.
        snaps: dict[str, LinkTraffic] = {}
        stats = TrafficStateStats(at_bucket=bucket)
        for u, v, key, attrs in g.edges(keys=True, data=True):
            lid = attrs.get("link_id")
            if not lid:
                continue
            cap = book.link_capacity(lid)
            if cap is None:
                stats.links_unknown += 1
                continue
            stats.links_scanned += 1
            cap_f = float(cap)

            svc_by_class = per_link_by_class.get(lid, {})
            role_a = view.graph.nodes[u].get("role")
            role_b = view.graph.nodes[v].get("role")
            committed = book.committed_total_all_tenants(lid)

            snap = _compute_link_traffic(
                link_id=lid,
                cap_f=cap_f,
                svc_by_class=svc_by_class,
                role_a=role_a,
                role_b=role_b,
                committed=committed,
                bucket=bucket,
                seed=self.seed,
                at=at,
            )
            snaps[lid] = snap

            if snap.status == TraceStatus.OVERLOADED:
                stats.links_overloaded += 1
            elif snap.status == TraceStatus.NO_TRAFFIC:
                stats.links_no_traffic += 1
            else:
                stats.links_with_traffic += 1
            stats.total_service_gbps    += snap.service_traffic_gbps
            stats.total_background_gbps += snap.background_traffic_gbps
            stats.total_current_gbps    += snap.current_traffic_gbps

        with self._lock:
            self._snapshots = snaps
            self._at = at
            self._view = view
            self._book = book
            self._services = services
            self._hash = None  # invalidate; recomputed on demand
            self.stats = stats

        return stats

    def _compute_hash(self) -> str:
        payload = {
            "seed": self.seed,
            "at": self._at.isoformat() if self._at else None,
            "n_links": len(self._snapshots),
            # Include a short digest of per-link current traffic so any
            # change in the underlying view/book/services propagates.
            "per_link": [
                (lid, round(s.current_traffic_gbps, 3),
                 round(s.service_traffic_gbps, 3), s.status.value)
                for lid, s in sorted(self._snapshots.items())
            ],
        }
        blob = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _compute_link_traffic(
    *,
    link_id: str,
    cap_f: float,
    svc_by_class: dict[str, float],
    role_a: str | None,
    role_b: str | None,
    committed: float,
    bucket: str,
    seed: int,
    at: datetime,
) -> LinkTraffic:
    """Pure function: given the inputs, produce a LinkTraffic.

    Shared by the bulk `_recompute` (loops over every link) and the
    single-link `_compute_single_link` (called by `snapshot_for_link`
    when the caller asks for a different-bucket snapshot). Keeping the
    math in exactly one place guarantees bulk-vs-single results are
    byte-identical for the same inputs.
    """
    svc_total = sum(svc_by_class.values())

    bg_fraction = _role_bg_fraction(role_a, role_b)
    bg_raw = bg_fraction * _time_factor_scalar(bucket) * cap_f
    bg_raw *= (1.0 + _per_link_jitter(seed, link_id, bucket))
    ceiling = GLOBAL_LINK_CEILING_FRACTION * cap_f

    if svc_total > ceiling:
        background = 0.0
        current = svc_total
        status = TraceStatus.OVERLOADED
    else:
        remaining_room = max(0.0, ceiling - svc_total)
        background = max(0.0, min(bg_raw, remaining_room))
        current = svc_total + background
        status = TraceStatus.NO_TRAFFIC if current <= 1e-9 else TraceStatus.COMPUTED

    breakdown = dict(svc_by_class)
    if background > 0:
        breakdown["standard"] = breakdown.get("standard", 0.0) + background

    return LinkTraffic(
        link_id=link_id,
        physical_gbps=cap_f,
        committed_gbps=committed,
        service_traffic_gbps=round(svc_total, 6),
        background_traffic_gbps=round(background, 6),
        current_traffic_gbps=round(current, 6),
        class_breakdown={k: round(v, 6) for k, v in breakdown.items()},
        status=status,
        at=at,
        seed=seed,
    )


def _service_contribution_for_link(
    g: Any,
    services: dict[str, Any] | list[Any] | None,
    link_id: str,
    u: str,
    v: str,
    bucket: str,
) -> dict[str, float]:
    """Sum live service traffic (bandwidth × class_time_factor) for every
    service whose path traverses edge (u,v) matching `link_id`. O(services)
    per link — called only for on-demand different-bucket queries; the
    bulk path uses a single sweep instead."""
    out: dict[str, float] = {}
    for svc in _iter_services(services):
        path = getattr(svc, "service_path", None) or ()
        if len(path) < 2:
            continue
        bw = float(getattr(svc, "bandwidth_gbps", 0.0) or 0.0)
        if bw <= 0:
            continue
        cls = str(getattr(svc, "service_class", "standard"))
        hosts = [h[0] if isinstance(h, (list, tuple)) else h for h in path]
        for i in range(len(hosts) - 1):
            a, b = hosts[i], hosts[i + 1]
            if not ({a, b} == {u, v}):
                continue
            lid = _resolve_link_id(g, a, b)
            if lid != link_id:
                continue
            factor = _class_factor(cls, bucket)
            out[cls] = out.get(cls, 0.0) + bw * factor
            break
    return out


def _iter_services(services: dict[str, Any] | list[Any] | None):
    if services is None:
        return ()
    if isinstance(services, dict):
        return services.values()
    return services


def _resolve_link_id(g: Any, a: str, b: str) -> str | None:
    if not g.has_edge(a, b):
        return None
    for k in g[a][b]:
        lid = g.edges[a, b, k].get("link_id")
        if lid:
            return str(lid)
    return None


def _now() -> datetime:
    return datetime.now(UTC).replace(minute=0, second=0, microsecond=0)


def _same_bucket(a: datetime, b: datetime) -> bool:
    return (
        a.date() == b.date()
        and a.hour == b.hour
        and _time_bucket(a) == _time_bucket(b)
    )


def _unknown_link_snapshot(link_id: str, at: datetime) -> LinkTraffic:
    return LinkTraffic(
        link_id=link_id,
        physical_gbps=0.0,
        committed_gbps=0.0,
        service_traffic_gbps=0.0,
        background_traffic_gbps=0.0,
        current_traffic_gbps=0.0,
        class_breakdown={},
        status=TraceStatus.UNKNOWN,
        at=at,
        seed=0,
    )


# ── module-level singleton ────────────────────────────────────────────────
_STATE = TrafficState(seed=int(os.environ.get("NETGRAPH_SIM_SEED", "42")))


def traffic_state() -> TrafficState:
    return _STATE


def reset_traffic_state_for_tests() -> None:
    _STATE.reset()


__all__ = [
    "CLASS_TIME_FACTORS",
    "LinkTraffic",
    "TrafficState",
    "TrafficStateStats",
    "reset_traffic_state_for_tests",
    "traffic_state",
]
