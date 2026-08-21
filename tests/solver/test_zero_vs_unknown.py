"""Solver responses must distinguish 0 from UNKNOWN, NO_PATH, INFEASIBLE.

Pre-audit: `solve_sellable_bw` returned `0.0` when there was no path AND
when there were paths but no headroom. Now the return type carries a
`status: TraceStatus` field the caller MUST inspect.
"""

from __future__ import annotations

from dataclasses import dataclass

import networkx as nx
import pytest

from src.solver.capacity_book import CapacityBook
from src.solver.cpsat import (
    FeasibilityRequest,
    SellableBwResult,
    solve_feasibility,
    solve_sellable_bw,
)
from src.solver.graph import TopologyStats, TopologyValidationError, TopologyView, _build_view
from src.solver.status import TraceStatus


def _line_graph(links: list[tuple[str, str, str, float]]) -> tuple[nx.MultiGraph, CapacityBook]:
    """Build a linear MultiGraph — [(link_id, a, b, capacity_gbps), ...]"""
    g: nx.MultiGraph = nx.MultiGraph()
    b = CapacityBook()
    for lid, a, bhost, cap in links:
        if a not in g:
            g.add_node(a, role="P")
        if bhost not in g:
            g.add_node(bhost, role="P")
        g.add_edge(a, bhost, link_id=lid, capacity_gbps=cap, latency_ms=1.0,
                   jitter_ms=0.1, isis_metric=10, srlgs=frozenset(),
                   carrier_id=None, cost_band="mid", link_role="data_plane")
        b.declare_link(lid, cap)
    return g, b


# ── NO_PATH ──────────────────────────────────────────────────────────────
def test_sellable_bw_no_path_returns_typed_status():
    """Two disconnected islands → no path → status=NO_PATH, sellable=None.

    Pre-audit this would return sellable_gbps=0.0 with no way to tell it
    apart from a legitimate 0-headroom answer.
    """
    g, b = _line_graph([("L1", "A", "B", 100.0), ("L2", "C", "D", 100.0)])
    res = solve_sellable_bw(g, src="A", dst="D", cap_book=b, redundancy="none")
    assert res.status == TraceStatus.NO_PATH
    assert res.sellable_gbps is None
    assert res.limiting_link_id is None
    assert res.per_class_sellable == {}
    # Proof mirrors the status.
    assert res.proof.result["status"] == "no_path"
    assert res.proof.result["sellable_gbps"] is None


def test_feasibility_no_path_returns_infeasible_with_typed_status():
    g, b = _line_graph([("L1", "A", "B", 100.0), ("L2", "C", "D", 100.0)])
    req = FeasibilityRequest(
        src="A", dst="D", demand_gbps=5.0, service_class="standard",
    )
    res = solve_feasibility(g, req, cap_book=b)
    assert res.feasible is False
    assert res.proof.result["status"] == "no_path"


# ── COMPUTED + real number ──────────────────────────────────────────────
def test_sellable_bw_computed_returns_real_number():
    g, b = _line_graph([("L1", "A", "B", 100.0), ("L2", "B", "C", 100.0)])
    res = solve_sellable_bw(g, src="A", dst="C", service_class="real_time",
                            cap_book=b, redundancy="none")
    assert res.status == TraceStatus.COMPUTED
    assert res.sellable_gbps is not None
    # real_time budget is 20 % of 100 = 20 Gbps → the class ceiling is
    # the bottleneck.
    assert res.sellable_gbps == pytest.approx(20.0, abs=0.1)
    assert res.limiting_link_id in {"L1", "L2"}
    assert res.per_class_status["real_time"] == "computed"


# ── COMPUTED + legit 0 ─────────────────────────────────────────────────
def test_sellable_bw_computed_zero_is_legit_zero_not_no_path():
    """A path exists but the class budget is fully committed. Sellable = 0.0
    with status=COMPUTED — distinguishable from NO_PATH's None."""
    g, b = _line_graph([("L1", "A", "B", 100.0)])
    # Book out the real_time class budget (20 % of 100 = 20 Gbps).
    b.commit_unsafe("L1", "real_time", 20.0)
    res = solve_sellable_bw(g, src="A", dst="B", service_class="real_time",
                            cap_book=b, redundancy="none")
    assert res.status == TraceStatus.COMPUTED
    assert res.sellable_gbps == pytest.approx(0.0, abs=1e-6)
    # It is NOT None — a caller inspecting only sellable_gbps could
    # (correctly) see "0 Gbps left". A caller inspecting status sees
    # "computed" and knows the answer is real.


# ── Loader validation ────────────────────────────────────────────────────
def test_loader_rejects_missing_capacity():
    """A manifest link without capacity_gbps must raise, not silently 0."""
    bad = {
        "devices": [{"hostname": "A"}, {"hostname": "B"}],
        "links": [
            {"a": "A", "b": "B", "latency_ms": 1.0, "link_id": "L1"},
        ],
    }
    with pytest.raises(TopologyValidationError, match="capacity_gbps"):
        _build_view(bad)


def test_loader_rejects_missing_latency():
    bad = {
        "devices": [{"hostname": "A"}, {"hostname": "B"}],
        "links": [
            {"a": "A", "b": "B", "capacity_gbps": 100.0, "link_id": "L1"},
        ],
    }
    with pytest.raises(TopologyValidationError, match="latency_ms"):
        _build_view(bad)


def test_loader_stats_populated():
    ok = {
        "devices": [{"hostname": "A"}, {"hostname": "B"}, {"hostname": "C"}],
        "links": [
            {"a": "A", "b": "B", "capacity_gbps": 100.0, "latency_ms": 1.0,
             "link_id": "L1", "jitter_ms": 0.1,
             "carrier_id": "telia", "cable_system_id": "marea"},
            {"a": "B", "b": "C", "capacity_gbps": 100.0, "latency_ms": 2.0,
             "link_id": "L2"},  # missing jitter/carrier/cable — counted
        ],
    }
    view = _build_view(ok)
    assert view.stats.links == 2
    assert view.stats.links_missing_capacity == 0
    assert view.stats.links_missing_jitter == 1
    assert view.stats.links_missing_carrier == 1
    assert view.stats.links_missing_cable == 1


# ── CapacityBook UNKNOWN semantics ───────────────────────────────────────
def test_capacity_book_link_capacity_returns_none_for_undeclared():
    b = CapacityBook()
    assert b.link_capacity("never-heard-of-this") is None
    assert b.is_declared("never-heard-of-this") is False
    b.declare_link("L1", 100.0)
    assert b.link_capacity("L1") == 100.0
    assert b.is_declared("L1") is True


def test_capacity_book_remaining_none_for_undeclared():
    b = CapacityBook()
    # UNKNOWN capacity → UNKNOWN headroom, NOT 0.0.
    assert b.remaining_for_class("undeclared", "real_time") is None


def test_capacity_book_remaining_zero_when_class_full():
    b = CapacityBook()
    b.declare_link("L1", 100.0)
    b.commit_unsafe("L1", "real_time", 20.0)   # fills class budget
    # LEGIT 0.0 — not None.
    assert b.remaining_for_class("L1", "real_time") == pytest.approx(0.0)


def test_capacity_book_snapshot_hash_stable():
    b = CapacityBook()
    b.declare_link("L1", 100.0)
    b.commit_unsafe("L1", "real_time", 5.0)
    h1 = b.snapshot_hash()
    b2 = CapacityBook()
    b2.declare_link("L1", 100.0)
    b2.commit_unsafe("L1", "real_time", 5.0)
    assert b2.snapshot_hash() == h1


def test_capacity_book_snapshot_hash_changes_on_commit():
    b = CapacityBook()
    b.declare_link("L1", 100.0)
    h1 = b.snapshot_hash()
    b.commit_unsafe("L1", "real_time", 5.0)
    assert b.snapshot_hash() != h1
