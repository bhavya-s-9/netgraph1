"""Tests for the deterministic runtime traffic layer.

These verify the audit's core promises:

  * service traffic appears on every link of its service_path
  * class totals reconcile
  * total traffic reconciles
  * deterministic seed → identical state
  * traffic changes with the time bucket
  * background traffic respects remaining capacity
  * committed and current traffic are independent quantities
  * a link with no services + no background reads NO_TRAFFIC (legit 0), not
    UNKNOWN
  * a link that isn't in the snapshot reads UNKNOWN, not 0
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

import networkx as nx
import pytest

from src.sim.traffic_state import (
    CLASS_TIME_FACTORS,
    GLOBAL_LINK_CEILING_FRACTION,
    TrafficState,
    _time_bucket,
)
from src.solver.capacity_book import CapacityBook
from src.solver.graph import TopologyStats, TopologyView
from src.solver.status import TraceStatus


# ── Tiny fixture builder ─────────────────────────────────────────────────
@dataclass
class _Svc:
    id: str
    service_class: str
    bandwidth_gbps: float
    service_path: list


def _mini_view(links: list[tuple[str, str, str, float, str, str]]) -> TopologyView:
    """Build a minimal MultiGraph + TopologyView for testing.

    links = [(link_id, a, b, capacity_gbps, role_a, role_b), ...]
    """
    g: nx.MultiGraph = nx.MultiGraph()
    devices = set()
    for lid, a, b, cap, ra, rb in links:
        if a not in devices:
            g.add_node(a, role=ra)
            devices.add(a)
        if b not in devices:
            g.add_node(b, role=rb)
            devices.add(b)
        g.add_edge(a, b, link_id=lid, capacity_gbps=cap, latency_ms=1.0,
                   jitter_ms=0.1, isis_metric=10, srlgs=frozenset())
    edge_index = {}
    for u, v, k, attrs in g.edges(keys=True, data=True):
        edge_index[attrs["link_id"]] = (u, v, k)
    return TopologyView(
        graph=g, edge_index=edge_index, srlgs={},
        topology_hash="test", captured_devices=len(devices),
        captured_links=len(links),
        stats=TopologyStats(len(devices), len(links), 0, 0, 0, 0, 0, 0),
    )


def _book(view: TopologyView) -> CapacityBook:
    b = CapacityBook()
    for _, _, _, attrs in view.graph.edges(keys=True, data=True):
        b.declare_link(attrs["link_id"], float(attrs["capacity_gbps"]))
    return b


def _peak_time() -> datetime:
    # Tuesday 2026-08-25 10:00 UTC — inside the 08–18 peak window on a
    # weekday.
    return datetime(2026, 8, 25, 10, 0, 0, tzinfo=UTC)


def _weekend_time() -> datetime:
    # Saturday 2026-08-22 10:00 UTC.
    return datetime(2026, 8, 22, 10, 0, 0, tzinfo=UTC)


# ── Tests ────────────────────────────────────────────────────────────────
def test_service_traffic_appears_on_every_link_of_path():
    """R1: PAR→AMS→FRA, 20 Gbps real_time — both links carry that class."""
    view = _mini_view([
        ("L1", "PAR", "AMS", 100.0, "P", "P"),
        ("L2", "AMS", "FRA", 100.0, "P", "P"),
    ])
    book = _book(view)
    svc = _Svc("svc-A", "real_time", 20.0,
               [["PAR", "if1"], ["AMS", "if2"], ["FRA", "if3"]])
    ts = TrafficState(seed=42)
    ts.initialize(view, book, [svc], at=_peak_time())
    peak_factor = CLASS_TIME_FACTORS["real_time"]["peak"]  # 0.85

    l1 = ts.snapshot_for_link("L1")
    l2 = ts.snapshot_for_link("L2")
    expected = 20.0 * peak_factor    # 17.0 Gbps
    assert l1.class_breakdown["real_time"] == pytest.approx(expected)
    assert l2.class_breakdown["real_time"] == pytest.approx(expected)
    assert l1.service_traffic_gbps == pytest.approx(expected)
    assert l2.service_traffic_gbps == pytest.approx(expected)


def test_class_breakdown_sums_to_current_traffic():
    """R2: for every link, Σ class_breakdown == current_traffic."""
    view = _mini_view([("L1", "A", "B", 100.0, "P", "P")])
    book = _book(view)
    services = [
        _Svc("s1", "real_time", 10.0, [["A"], ["B"]]),
        _Svc("s2", "critical_data", 20.0, [["A"], ["B"]]),
        _Svc("s3", "standard", 15.0, [["A"], ["B"]]),
    ]
    ts = TrafficState(seed=42)
    ts.initialize(view, book, services, at=_peak_time())
    snap = ts.snapshot_for_link("L1")
    total = sum(snap.class_breakdown.values())
    assert total == pytest.approx(snap.current_traffic_gbps, abs=1e-6)


def test_deterministic_seed_produces_identical_state():
    """Same seed + same `at` → identical snapshots, identical hash."""
    view = _mini_view([
        ("L1", "A", "B", 100.0, "P", "P"),
        ("L2", "B", "C", 100.0, "P", "P"),
    ])
    book = _book(view)
    svc = _Svc("s1", "standard", 30.0, [["A"], ["B"], ["C"]])

    ts1 = TrafficState(seed=42)
    ts1.initialize(view, book, [svc], at=_peak_time())
    ts2 = TrafficState(seed=42)
    ts2.initialize(view, book, [svc], at=_peak_time())

    assert ts1.snapshot_hash() == ts2.snapshot_hash()
    for lid in ("L1", "L2"):
        s1 = ts1.snapshot_for_link(lid)
        s2 = ts2.snapshot_for_link(lid)
        assert s1.current_traffic_gbps == s2.current_traffic_gbps
        assert s1.class_breakdown == s2.class_breakdown


def test_different_seeds_produce_different_snapshots():
    view = _mini_view([("L1", "A", "B", 100.0, "P", "P")])
    book = _book(view)
    ts1 = TrafficState(seed=1)
    ts1.initialize(view, book, [], at=_peak_time())
    ts2 = TrafficState(seed=2)
    ts2.initialize(view, book, [], at=_peak_time())
    # Background only — deterministic per-link jitter differs by seed.
    s1 = ts1.snapshot_for_link("L1")
    s2 = ts2.snapshot_for_link("L1")
    assert s1.background_traffic_gbps != s2.background_traffic_gbps


def test_traffic_varies_by_time_bucket():
    view = _mini_view([("L1", "A", "B", 100.0, "P", "P")])
    book = _book(view)
    svc = _Svc("s", "real_time", 20.0, [["A"], ["B"]])
    ts = TrafficState(seed=42)

    ts.initialize(view, book, [svc], at=_peak_time())
    peak = ts.snapshot_for_link("L1")
    ts.initialize(view, book, [svc], at=_weekend_time())
    weekend = ts.snapshot_for_link("L1")

    # real_time weekend factor (0.10) << peak (0.85).
    assert peak.service_traffic_gbps > 5 * weekend.service_traffic_gbps


def test_background_respects_remaining_capacity():
    """Background never pushes total over 95 % of physical."""
    # Fill link almost completely with services, then check background=0.
    view = _mini_view([("L1", "A", "B", 100.0, "P", "P")])
    book = _book(view)
    svc = _Svc("big", "standard", 130.0, [["A"], ["B"]])  # 130 * 0.75 = 97.5
    ts = TrafficState(seed=42)
    ts.initialize(view, book, [svc], at=_peak_time())
    snap = ts.snapshot_for_link("L1")
    # Service alone exceeds 95 % → OVERLOADED, background=0.
    assert snap.status == TraceStatus.OVERLOADED
    assert snap.background_traffic_gbps == 0.0


def test_background_bounded_when_services_leave_room():
    """When services leave some room, background is bounded such that
    total ≤ 95 %."""
    view = _mini_view([("L1", "A", "B", 100.0, "P", "P")])
    book = _book(view)
    # Service ~40 Gbps live → up to 55 Gbps of background room; but role
    # base for P↔P is 0.15 * 100 = 15 Gbps at peak, so background will
    # comfortably fit under the room without needing the ceiling clamp.
    svc = _Svc("m", "critical_data", 60.0, [["A"], ["B"]])
    ts = TrafficState(seed=42)
    ts.initialize(view, book, [svc], at=_peak_time())
    snap = ts.snapshot_for_link("L1")
    assert snap.status == TraceStatus.COMPUTED
    ceiling = GLOBAL_LINK_CEILING_FRACTION * 100.0
    assert snap.current_traffic_gbps <= ceiling + 1e-6


def test_committed_and_current_are_independent():
    """committed_gbps (peak reservation) may differ from current_traffic
    (right-now flow) — the model must not equate them."""
    view = _mini_view([("L1", "A", "B", 100.0, "P", "P")])
    book = _book(view)
    # Book 60 Gbps of real_time committed on L1.
    book.commit_unsafe("L1", "real_time", 60.0)
    # But traffic factor at peak is 0.85 → 51 Gbps flowing.
    svc = _Svc("s", "real_time", 60.0, [["A"], ["B"]])
    ts = TrafficState(seed=42)
    ts.initialize(view, book, [svc], at=_peak_time())
    snap = ts.snapshot_for_link("L1")
    # committed = 60, service_traffic = 60 * 0.85 = 51 (real_time peak)
    # background is on top of service. The two must be REPORTED as
    # separate fields with independent values — the model must not
    # equate them (they were equated pre-audit).
    assert snap.committed_gbps == pytest.approx(60.0)
    assert snap.service_traffic_gbps == pytest.approx(60.0 * 0.85)
    assert snap.committed_gbps != snap.current_traffic_gbps
    assert snap.committed_gbps != snap.service_traffic_gbps


def test_utilization_uses_current_traffic_not_committed():
    view = _mini_view([("L1", "A", "B", 100.0, "P", "P")])
    book = _book(view)
    book.commit_unsafe("L1", "real_time", 60.0)
    svc = _Svc("s", "real_time", 60.0, [["A"], ["B"]])
    ts = TrafficState(seed=42)
    ts.initialize(view, book, [svc], at=_peak_time())
    snap = ts.snapshot_for_link("L1")
    expected_current_pct = 100.0 * snap.current_traffic_gbps / 100.0
    assert snap.current_utilisation_pct == pytest.approx(
        round(expected_current_pct, 2)
    )


def test_no_traffic_link_reports_zero_not_unknown():
    """A declared link with no services + role that yields zero background
    (e.g. contrived role_bg=0) reports NO_TRAFFIC — a legit zero."""
    # Use a role pair the background fn hasn't heard of → 0.05 default;
    # background will be small but nonzero. So instead: verify a link
    # with a small enough service load and small background reports
    # COMPUTED with a nonzero current. Then explicitly build a case
    # where background rounds to zero (weekend, low-role).
    view = _mini_view([("L1", "A", "B", 0.0, "P", "P")])   # cap = 0
    book = _book(view)
    ts = TrafficState(seed=42)
    ts.initialize(view, book, [], at=_peak_time())
    snap = ts.snapshot_for_link("L1")
    # cap=0 → background=0, current=0 → status=NO_TRAFFIC, and it is
    # LEGITIMATELY 0 (not UNKNOWN).
    assert snap.status == TraceStatus.NO_TRAFFIC
    assert snap.current_traffic_gbps == 0.0


def test_undeclared_link_reports_unknown_not_zero():
    """A link that isn't in the traffic snapshot returns an UNKNOWN
    sentinel — critical: never collapse "not in snapshot" to 0 %."""
    view = _mini_view([("L1", "A", "B", 100.0, "P", "P")])
    book = _book(view)
    ts = TrafficState(seed=42)
    ts.initialize(view, book, [], at=_peak_time())
    snap = ts.snapshot_for_link("L-DOES-NOT-EXIST")
    assert snap.status == TraceStatus.UNKNOWN
    # Physical/current are 0.0 in the UNKNOWN payload, but the STATUS is
    # the source of truth — the caller must read status, not the value.


def test_time_bucket_boundaries():
    peak = datetime(2026, 8, 25, 10, 0, tzinfo=UTC)   # Tue 10:00 UTC
    off  = datetime(2026, 8, 25, 3, 0, tzinfo=UTC)    # Tue 03:00 UTC
    wknd = datetime(2026, 8, 22, 10, 0, tzinfo=UTC)   # Sat
    assert _time_bucket(peak) == "peak"
    assert _time_bucket(off) == "off"
    assert _time_bucket(wknd) == "weekend"
