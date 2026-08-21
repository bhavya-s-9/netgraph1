"""Operational-constraint feasibility tests — the 10 cases in §5/§10 of
the follow-up audit brief.

These prove that CP-SAT feasibility now enforces BOTH constraints per link:
  * class-budget (reservation lens)
  * operational   (0.95 × physical − current_traffic)
and that the two lenses report independently in solver output + Proof.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import networkx as nx
import pytest

from src.sim.traffic_state import (
    LinkTraffic, TrafficState, reset_traffic_state_for_tests, traffic_state,
)
from src.solver.bootstrap import (
    BootstrapError, ensure_bootstrapped, is_bootstrapped, reset_for_tests,
)
from src.solver.capacity_book import CapacityBook, book as global_book
from src.solver.cpsat import FeasibilityRequest, solve_feasibility, solve_sellable_bw
from src.solver.graph import TopologyStats, TopologyView, reset_topology_cache
from src.solver.status import TraceStatus


# ── Fixture builders ─────────────────────────────────────────────────────
@dataclass
class _Svc:
    id: str
    service_class: str
    bandwidth_gbps: float
    service_path: list


def _line_view(links: list[tuple[str, str, str, float]]) -> TopologyView:
    """Build [(link_id, a, b, capacity_gbps), ...]. Every edge is a
    data_plane P↔P edge so k_shortest doesn't filter it out."""
    g: nx.MultiGraph = nx.MultiGraph()
    devices: set[str] = set()
    for lid, a, b, cap in links:
        for n in (a, b):
            if n not in devices:
                g.add_node(n, role="P")
                devices.add(n)
        g.add_edge(a, b, link_id=lid, capacity_gbps=cap, latency_ms=1.0,
                   jitter_ms=0.1, isis_metric=10, srlgs=frozenset(),
                   carrier_id=None, cost_band="mid", link_role="data_plane")
    edge_index = {a["link_id"]: (u, v, k)
                  for u, v, k, a in g.edges(keys=True, data=True)}
    return TopologyView(
        graph=g, edge_index=edge_index, srlgs={},
        topology_hash="test-view", captured_devices=len(devices),
        captured_links=len(links),
        stats=TopologyStats(len(devices), len(links), 0, 0, 0, 0, 0, 0),
    )


def _book_from(view: TopologyView) -> CapacityBook:
    b = CapacityBook()
    for _, _, _, attrs in view.graph.edges(keys=True, data=True):
        b.declare_link(attrs["link_id"], float(attrs["capacity_gbps"]))
    return b


@pytest.fixture()
def clean_traffic():
    """Every test starts with a fresh global traffic snapshot."""
    reset_traffic_state_for_tests()
    yield
    reset_traffic_state_for_tests()


def _install_synthetic_snap(
    view: TopologyView, book: CapacityBook,
    per_link_current: dict[str, float],
    per_link_class_bd: dict[str, dict[str, float]] | None = None,
):
    """Force the global traffic_state to a hand-crafted snapshot so we can
    test how CP-SAT reacts to specific operational states.

    Fills in NO_TRAFFIC entries for any declared link the caller didn't
    mention, so the traffic layer is initialised for the whole view.
    """
    ts = traffic_state()
    at = datetime(2026, 8, 25, 10, 0, tzinfo=UTC)
    snaps: dict[str, LinkTraffic] = {}
    for _, _, _, attrs in view.graph.edges(keys=True, data=True):
        lid = attrs["link_id"]
        physical = float(attrs["capacity_gbps"])
        current = per_link_current.get(lid, 0.0)
        breakdown = (per_link_class_bd or {}).get(lid) or (
            {"standard": current} if current > 0 else {}
        )
        ceiling = 0.95 * physical
        if current > ceiling:
            status = TraceStatus.OVERLOADED
        elif current > 0:
            status = TraceStatus.COMPUTED
        else:
            status = TraceStatus.NO_TRAFFIC
        snaps[lid] = LinkTraffic(
            link_id=lid, physical_gbps=physical,
            committed_gbps=book.committed_total_all_tenants(lid),
            service_traffic_gbps=round(max(0.0, current - 0.0), 6),
            background_traffic_gbps=0.0,
            current_traffic_gbps=round(current, 6),
            class_breakdown={k: round(v, 6) for k, v in breakdown.items()},
            status=status, at=at, seed=42,
        )
    # Poke internals directly — simplest way to install a hand-crafted
    # snapshot without dragging in the whole recompute pipeline.
    ts._snapshots = snaps  # noqa: SLF001
    ts._at = at            # noqa: SLF001
    ts._view = view        # noqa: SLF001
    ts._book = book        # noqa: SLF001
    ts._services = []      # noqa: SLF001
    ts._hash = None        # noqa: SLF001


# ── §5 tests ─────────────────────────────────────────────────────────────
def test_current_traffic_affects_feasibility(clean_traffic):
    """capacity=100, current=80, committed=40, demand=20 → INFEASIBLE
    (operational bottleneck: 80+20 > 95)."""
    view = _line_view([("L1", "A", "B", 100.0)])
    book = _book_from(view)
    book.commit_unsafe("L1", "real_time", 5.0)   # 40 % of class → head is 15
    # But we care about the operational lens here — set committed such
    # that class_head is still > 20 (so only the op constraint bites).
    # class_budget real_time = 20; committed = 5 → class_head = 15 (also
    # binds!). To isolate the operational lens, use a class with a bigger
    # budget: standard's fraction is 0.95 → class_budget 95 → head 90.
    view2 = _line_view([("L2", "A", "B", 100.0)])
    book2 = _book_from(view2)
    _install_synthetic_snap(view2, book2, per_link_current={"L2": 80.0})
    req = FeasibilityRequest(src="A", dst="B", demand_gbps=20.0,
                             service_class="standard")
    res = solve_feasibility(view2.graph, req, cap_book=book2, topology_view=view2)
    assert res.feasible is False
    # binding_reason should be operational_ceiling
    tightest = res.proof.result["tightest_links"]
    assert any(
        t["binding_reason"] == "operational_ceiling" for t in tightest
    ), f"expected operational_ceiling binding, got: {tightest}"


def test_committed_headroom_and_operational_headroom_are_separate(clean_traffic):
    """capacity=100, current=50, committed=40, demand=20 → FEASIBLE.
    Both lenses report their own numbers."""
    view = _line_view([("L1", "A", "B", 100.0)])
    book = _book_from(view)
    book.commit_unsafe("L1", "standard", 40.0)
    _install_synthetic_snap(view, book, per_link_current={"L1": 50.0})
    req = FeasibilityRequest(src="A", dst="B", demand_gbps=20.0,
                             service_class="standard")
    res = solve_feasibility(view.graph, req, cap_book=book, topology_view=view)
    assert res.feasible is True

    sb = solve_sellable_bw(
        view.graph, src="A", dst="B", service_class="standard",
        cap_book=book, redundancy="none", topology_view=view,
    )
    # class budget standard = 95 % of 100 = 95. Committed 40. class_head=55
    # (bounded also by global ceiling 95 − 40 = 55; min=55).
    # oper_head = 95 − 50 = 45.
    # sellable = min(55, 45) = 45.
    assert sb.committed_headroom_gbps == pytest.approx(55.0, abs=0.1)
    assert sb.operational_headroom_gbps == pytest.approx(45.0, abs=0.1)
    assert sb.sellable_gbps == pytest.approx(45.0, abs=0.1)
    assert sb.limiting_reason == "operational_ceiling"


def test_sellable_is_minimum_of_relevant_constraints(clean_traffic):
    """Two scenarios: class-tight vs op-tight."""
    # A: class budget tighter than operational headroom
    view = _line_view([("L1", "A", "B", 100.0)])
    book = _book_from(view)
    book.commit_unsafe("L1", "real_time", 10.0)   # class_head=10
    _install_synthetic_snap(view, book, per_link_current={"L1": 20.0})
    # oper_head = 95 − 20 = 75 → sellable = min(10, 75) = 10
    sb = solve_sellable_bw(view.graph, src="A", dst="B",
                           service_class="real_time",
                           cap_book=book, redundancy="none",
                           topology_view=view)
    assert sb.sellable_gbps == pytest.approx(10.0, abs=0.1)
    assert sb.limiting_reason == "class_budget"

    # B: operational headroom tighter than class budget
    reset_traffic_state_for_tests()
    view2 = _line_view([("L2", "A", "B", 100.0)])
    book2 = _book_from(view2)
    _install_synthetic_snap(view2, book2, per_link_current={"L2": 90.0})
    # class_head standard = 95, oper_head = 95 − 90 = 5 → sellable = 5
    sb2 = solve_sellable_bw(view2.graph, src="A", dst="B",
                            service_class="standard",
                            cap_book=book2, redundancy="none",
                            topology_view=view2)
    assert sb2.sellable_gbps == pytest.approx(5.0, abs=0.1)
    assert sb2.limiting_reason == "operational_ceiling"


def test_class_budget_bottleneck_wins_when_op_has_room(clean_traffic):
    """capacity=100, current=30, class_remaining=10, requested=20 → INFEASIBLE
    (even though op headroom is 65)."""
    view = _line_view([("L1", "A", "B", 100.0)])
    book = _book_from(view)
    book.commit_unsafe("L1", "real_time", 10.0)   # class_head = 10
    _install_synthetic_snap(view, book, per_link_current={"L1": 30.0})
    req = FeasibilityRequest(src="A", dst="B", demand_gbps=20.0,
                             service_class="real_time")
    res = solve_feasibility(view.graph, req, cap_book=book, topology_view=view)
    assert res.feasible is False
    tightest = res.proof.result["tightest_links"]
    # The tightest link must have binding_reason = "class_budget" (not
    # operational_ceiling — 30+20=50 well under 95).
    assert tightest[0]["binding_reason"] == "class_budget"


# ── §10 tests ────────────────────────────────────────────────────────────
def test_bootstrap_failure_returns_unknown(monkeypatch):
    """When bootstrap raises, feasibility & sellable_bw must return
    UNKNOWN with a proof explaining the failure — NOT continue into
    CP-SAT with a possibly-empty book."""
    from src.solver import cpsat as cpsat_mod

    def _boom():
        raise BootstrapError("simulated failure for test")

    # Only monkeypatch the imports actually done at call time.
    monkeypatch.setattr(
        "src.solver.bootstrap.ensure_bootstrapped", _boom,
    )
    view = _line_view([("L1", "A", "B", 100.0)])
    # Do NOT pass cap_book — force the default-book path.
    req = FeasibilityRequest(src="A", dst="B", demand_gbps=1.0,
                             service_class="standard")
    res = solve_feasibility(view.graph, req)
    assert res.feasible is False
    assert res.proof.result["status"] == TraceStatus.UNKNOWN.value
    assert "simulated failure" in str(res.proof.result.get("bootstrap_error", ""))
    assert res.binding_constraints == ("state_unavailable",)


def test_snapshot_for_link_recomputes_requested_time_bucket(clean_traffic):
    """snapshot_for_link(lid, at=t) with `t` in a different bucket must
    recompute — not return UNKNOWN."""
    view = _line_view([("L1", "A", "B", 100.0)])
    book = _book_from(view)
    svc = _Svc("s", "real_time", 20.0, [["A"], ["B"]])
    ts = traffic_state()
    at_peak = datetime(2026, 8, 25, 10, 0, tzinfo=UTC)
    ts.initialize(view, book, [svc], at=at_peak)

    at_off = datetime(2026, 8, 25, 3, 0, tzinfo=UTC)   # different bucket
    snap_off = ts.snapshot_for_link("L1", at=at_off)
    assert snap_off.status != TraceStatus.UNKNOWN
    # Off-bucket has lower real_time factor (0.30) than peak (0.85).
    snap_peak = ts.snapshot_for_link("L1", at=at_peak)
    assert snap_peak.service_traffic_gbps > 2 * snap_off.service_traffic_gbps


def test_overloaded_manifest_is_not_clamped(clean_traffic):
    """A link over-booked by the seeder must show its true service_traffic
    (not silently reduced) with status=OVERLOADED."""
    view = _line_view([("L1", "A", "B", 100.0)])
    book = _book_from(view)
    # Simulate a manifest with 4 services totalling 300 Gbps on a 100 Gbps
    # link — real over-booking.
    services = [
        _Svc(f"s{i}", "standard", 75.0, [["A"], ["B"]]) for i in range(4)
    ]
    for s in services:
        book.commit_unsafe("L1", s.service_class, s.bandwidth_gbps)
    ts = traffic_state()
    ts.initialize(view, book, services,
                  at=datetime(2026, 8, 25, 10, 0, tzinfo=UTC))
    snap = ts.snapshot_for_link("L1")
    assert snap.status == TraceStatus.OVERLOADED
    # service_traffic = 300 × 0.75 (standard peak) = 225 Gbps
    assert snap.service_traffic_gbps == pytest.approx(225.0, abs=1.0)
    # Explicitly NOT clamped to 95.
    assert snap.current_traffic_gbps > 95.0
    # And background is zero, per the OVERLOADED branch.
    assert snap.background_traffic_gbps == 0.0


def test_traffic_snapshot_hash_changes_when_time_bucket_changes(clean_traffic):
    view = _line_view([("L1", "A", "B", 100.0)])
    book = _book_from(view)
    svc = _Svc("s", "real_time", 20.0, [["A"], ["B"]])
    ts = traffic_state()
    ts.initialize(view, book, [svc],
                  at=datetime(2026, 8, 25, 10, 0, tzinfo=UTC))   # peak
    h_peak = ts.snapshot_hash()
    ts.initialize(view, book, [svc],
                  at=datetime(2026, 8, 25, 3, 0, tzinfo=UTC))    # off
    h_off = ts.snapshot_hash()
    assert h_peak != h_off


def test_same_time_bucket_is_deterministic(clean_traffic):
    view = _line_view([("L1", "A", "B", 100.0)])
    svc = _Svc("s", "real_time", 20.0, [["A"], ["B"]])
    b1 = _book_from(view)
    b2 = _book_from(view)
    ts1 = TrafficState(seed=42)
    ts2 = TrafficState(seed=42)
    at = datetime(2026, 8, 25, 10, 0, tzinfo=UTC)
    ts1.initialize(view, b1, [svc], at=at)
    ts2.initialize(view, b2, [svc], at=at)
    assert ts1.snapshot_hash() == ts2.snapshot_hash()


def test_fault_changes_feasibility(clean_traffic):
    """Cutting the only path between endpoints changes a FEASIBLE result
    to INFEASIBLE (status=NO_PATH).

    This uses graph-level exclusion rather than the fault_injector store
    (which is a global process singleton and interferes with parallel
    tests). Semantically the effect is identical — the solver sees a
    topology without the cut edge.
    """
    view = _line_view([("L1", "A", "B", 100.0)])
    book = _book_from(view)
    _install_synthetic_snap(view, book, per_link_current={"L1": 10.0})
    req = FeasibilityRequest(src="A", dst="B", demand_gbps=10.0,
                             service_class="standard")

    # Healthy: feasible
    res_ok = solve_feasibility(view.graph, req, cap_book=book,
                               topology_view=view)
    assert res_ok.feasible is True

    # Now filter out the only edge — simulates the fault_injector's
    # `_view_with_cuts_excluded` effect on the solver's view.
    g_cut = nx.MultiGraph()
    g_cut.add_nodes_from(view.graph.nodes(data=True))
    # No edges → no path.
    res_cut = solve_feasibility(g_cut, req, cap_book=book,
                                topology_view=view)
    assert res_cut.feasible is False
    assert res_cut.proof.result["status"] == TraceStatus.NO_PATH.value


def test_operational_bottleneck_is_reported(clean_traffic):
    """When the operational lens is what refused a solve, the proof's
    binding_reason field must say so — not blame the class budget."""
    view = _line_view([("L1", "A", "B", 100.0)])
    book = _book_from(view)
    # standard class budget = 95. No commitments → class_head = 95.
    _install_synthetic_snap(view, book, per_link_current={"L1": 90.0})
    req = FeasibilityRequest(src="A", dst="B", demand_gbps=10.0,
                             service_class="standard")
    res = solve_feasibility(view.graph, req, cap_book=book, topology_view=view)
    assert res.feasible is False
    tightest = res.proof.result["tightest_links"][0]
    assert tightest["binding_reason"] == "operational_ceiling"
    assert tightest["oper_head_gbps"] == pytest.approx(5.0, abs=0.1)
    assert tightest["class_head_gbps"] == pytest.approx(95.0, abs=0.1)


# ── Bonus: sellable_bw exposes both lenses in the proof result ──────────
def test_sellable_bw_proof_carries_both_headrooms(clean_traffic):
    view = _line_view([("L1", "A", "B", 100.0)])
    book = _book_from(view)
    _install_synthetic_snap(view, book, per_link_current={"L1": 30.0})
    sb = solve_sellable_bw(view.graph, src="A", dst="B",
                           service_class="standard",
                           cap_book=book, redundancy="none",
                           topology_view=view)
    d = sb.proof.result
    assert d["status"] == "computed"
    assert "committed_headroom_gbps" in d
    assert "operational_headroom_gbps" in d
    assert "limiting_reason" in d
