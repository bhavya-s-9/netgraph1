"""Tests for the round-3 audit fixes (the 12 correctness bugs)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import networkx as nx
import pytest

from src.solver.capacity_book import CapacityBook
from src.solver.cpsat import FeasibilityRequest, solve_feasibility
from src.solver.filter import SubgraphConstraints, subgraph_filter
from src.solver.impact_rules import (
    Measurement,
    OutageInterval,
    _apply_rider,
    _severity_for_metric,
    burn_report,
    evaluate,
    thresholds_for,
)
from src.solver.kshortest import (
    k_shortest_feasible,
    latency_bounded_k_shortest,
    yen_k_shortest,
)
from src.solver.protocol_sim import isis_fib, precompute_tilfa, simulate_isis
from src.solver.reliability import cascade_probability


def _common(**extra) -> dict:
    return {
        "link_role": "data_plane",
        "isis_metric": 10,
        "capacity_gbps": 100.0,
        "latency_ms": 5.0,
        **extra,
    }


# ────────────────────────────── #1 control-plane edges ─────────────────────────


def test_yen_excludes_control_plane_edges() -> None:
    """A direct A→D control-plane edge with metric=0 must NOT be picked over
    a data-plane A→B→D path with metric=20."""
    g: nx.MultiGraph = nx.MultiGraph()
    for n in ("A", "B", "D"):
        g.add_node(n)
    # Data-plane path A→B→D.
    g.add_edge("A", "B", link_id="AB", **_common())
    g.add_edge("B", "D", link_id="BD", **_common())
    # "Free" control-plane edge A→D (e.g. ibgp_rr overlay).
    g.add_edge(
        "A", "D", link_id="ibgp_AD",
        link_role="control_plane", isis_metric=0,
        capacity_gbps=0.0, latency_ms=0.0,
    )
    paths = yen_k_shortest(g, "A", "D", k=2)
    assert len(paths) >= 1
    # The path must go through B (data-plane), not the control-plane shortcut.
    assert paths[0].nodes == ("A", "B", "D")


def test_k_shortest_feasible_excludes_control_plane() -> None:
    g: nx.MultiGraph = nx.MultiGraph()
    for n in ("A", "B"):
        g.add_node(n)
    g.add_edge("A", "B", link_id="AB", **_common(capacity_gbps=10.0))
    # Control-plane edge with huge "capacity" attribute (e.g., it's a probe link
    # with a misleading cap) — must still be excluded.
    g.add_edge(
        "A", "B", link_id="probe_AB",
        link_role="measurement",
        capacity_gbps=10000.0, latency_ms=0.0, isis_metric=0,
    )
    paths = k_shortest_feasible(g, "A", "B", k=1, demand_gbps=5.0)
    assert len(paths) == 1
    # Aggregated capacity at this hop must be 10 G (data-plane only), not 10010.
    assert paths[0].segments[0].capacity_gbps == 10.0


# ────────────────────────────── #2 latency-bounded enforces capacity ───────────


def test_latency_bounded_respects_min_capacity() -> None:
    """A path under the latency bound but below the capacity bound must NOT
    be returned. Without this, CP-SAT could call feasibility on legs that
    can't carry the demand.
    """
    g: nx.MultiGraph = nx.MultiGraph()
    for n in ("A", "B", "C", "D"):
        g.add_node(n)
    # Cheap-latency path with insufficient capacity.
    g.add_edge("A", "B", link_id="AB", **_common(latency_ms=2.0, capacity_gbps=1.0))
    g.add_edge("B", "D", link_id="BD", **_common(latency_ms=2.0, capacity_gbps=1.0))
    # Higher-latency path with enough capacity.
    g.add_edge("A", "C", link_id="AC", **_common(latency_ms=10.0, capacity_gbps=100.0))
    g.add_edge("C", "D", link_id="CD", **_common(latency_ms=10.0, capacity_gbps=100.0))
    paths = latency_bounded_k_shortest(
        g, "A", "D", k=5, max_latency_ms=30.0, min_capacity_gbps=10.0,
    )
    # The 1G path must be excluded; only the 100G path should pass.
    assert len(paths) == 1
    assert paths[0].nodes == ("A", "C", "D")


# ────────────────────────────── #3 already covered in test_audit_fixes ─────────
# (See test_require_primary_and_backup_shared_link_feasible_under_1to1.)


# ────────────────────────────── #4 cross-tenant ceiling ────────────────────────


def test_global_ceiling_is_cross_tenant() -> None:
    """Tenant A booking 70 G on a 100 G link must reduce headroom for tenant B."""
    book = CapacityBook()
    book.declare_link("L1", 100.0)
    ok = book.commit("L1", "standard", 70.0, tenant_id="alice")
    assert ok is True
    # Standard class budget is 95 G; minus 70 G booked by alice = 25 G left.
    # But the GLOBAL ceiling is also 95 G — same calc here.
    remaining_for_bob = book.remaining_for_class(
        "L1", "standard", tenant_id="bob"
    )
    # Bob hasn't booked anything in his own class, but global ceiling has been
    # eaten by alice. Bob has at most 25 G left.
    assert remaining_for_bob == pytest.approx(25.0, abs=0.01)


# ────────────────────────────── #5 commit budget-checked ───────────────────────


def test_commit_rejects_over_budget() -> None:
    book = CapacityBook()
    book.declare_link("L1", 100.0)
    # Real-time class budget = 20 G.
    assert book.commit("L1", "real_time", 18.0) is True
    # 5 more would put us at 23 G > 20 G budget → reject.
    assert book.commit("L1", "real_time", 5.0) is False
    # Book unchanged at 18 G.
    assert book.committed("L1", "real_time") == 18.0


def test_release_returns_actual_released() -> None:
    book = CapacityBook()
    book.declare_link("L1", 100.0)
    book.commit("L1", "standard", 10.0)
    # Try to release more than committed — only 10 actually released.
    released = book.release("L1", "standard", 50.0)
    assert released == 10.0
    assert book.committed("L1", "standard") == 0.0


# ────────────────────────────── #6 cascade denominator ─────────────────────────


def test_cascade_excludes_zero_capacity_peers_from_denominator() -> None:
    """Peers with zero capacity can't absorb traffic; they must not dilute
    the cascade probability."""
    g: nx.MultiGraph = nx.MultiGraph()
    for n in ("A", "B", "C", "D"):
        g.add_node(n)
    # The failing link.
    g.add_edge("A", "B", link_id="L1", **_common(capacity_gbps=100.0))
    # Two peers: one with capacity, one with zero.
    g.add_edge("A", "C", link_id="L2", **_common(capacity_gbps=50.0))
    g.add_edge("A", "D", link_id="L3", **_common(capacity_gbps=0.0))
    cascade, why = cascade_probability(
        g, "L1", utilisation_fn=lambda _lid: 60.0,
    )
    # Only L2 is eligible; if L2 floods (adds 70G to peer-cap=50G):
    # added_pct = (100 * 0.7 / 1) / 50 * 100 = 140%; new_util = 60 + 140 = 200 ≥ 70 → fail.
    # cascade = 1/1 = 1.0, not 1/2 = 0.5.
    assert cascade == 1.0
    assert "1/1" in why


# ────────────────────────────── #7 rider loss/jitter multipliers ───────────────


def test_apply_rider_honours_loss_and_jitter() -> None:
    base = thresholds_for("real_time")
    assert base is not None
    rider = {
        "latency_ms_multiplier": 0.9,
        "loss_pct_multiplier": 0.5,
        "jitter_ms_multiplier": 0.5,
    }
    out = _apply_rider(base, rider)
    assert out.loss_warn == pytest.approx(base.loss_warn * 0.5)
    assert out.loss_breach == pytest.approx(base.loss_breach * 0.5)
    assert out.jitter_warn == pytest.approx(base.jitter_warn * 0.5)
    assert out.jitter_breach == pytest.approx(base.jitter_breach * 0.5)


# ────────────────────────────── #8 severity ladder ─────────────────────────────


def test_severity_at_breach_threshold_is_breach() -> None:
    # warn=15, breach=20 — at 20 must return BREACH.
    assert _severity_for_metric(20.0, warn=15.0, breach=20.0) == "BREACH"


def test_severity_below_breach_above_midpoint_is_high() -> None:
    # warn=10, breach=20, midpoint=15 — at 16 must be HIGH.
    assert _severity_for_metric(16.0, warn=10.0, breach=20.0) == "HIGH"


def test_severity_at_warn_is_medium() -> None:
    assert _severity_for_metric(15.0, warn=15.0, breach=20.0) == "MEDIUM"


def test_real_time_20ms_is_breach_not_high() -> None:
    """Customer at the contracted breach threshold is BREACH, not HIGH."""
    verdict = evaluate(
        service_class="real_time",
        measurement=Measurement(latency_ms=20, loss_pct=0, jitter_ms=0),
    )
    assert verdict.severity == "BREACH"


# ────────────────────────────── #9 forbidden carrier pre-filter ────────────────


def test_forbidden_carrier_pre_filter_finds_alternative() -> None:
    """If the cheapest paths use forbidden carriers, the solver must still
    find a feasible alternative — not return 'no candidate paths'."""
    g: nx.MultiGraph = nx.MultiGraph()
    for n in ("A", "B", "C", "D"):
        g.add_node(n)
    # Cheap path via orange (forbidden).
    g.add_edge("A", "B", link_id="AB", **_common(isis_metric=10, carrier_id="orange"))
    g.add_edge("B", "D", link_id="BD", **_common(isis_metric=10, carrier_id="orange"))
    # Expensive path via telia (allowed).
    g.add_edge("A", "C", link_id="AC", **_common(isis_metric=50, carrier_id="telia"))
    g.add_edge("C", "D", link_id="CD", **_common(isis_metric=50, carrier_id="telia"))
    req = FeasibilityRequest(
        src="A", dst="D",
        demand_gbps=5.0, service_class="standard",
        forbidden_carriers=frozenset({"orange"}),
        k_candidates=4,
    )
    book = CapacityBook()
    res = solve_feasibility(g, req, cap_book=book)
    assert res.feasible is True
    chosen = res.chosen_paths[0]
    assert chosen.nodes == ("A", "C", "D")


# ────────────────────────────── #10 country_in filter ──────────────────────────


def test_subgraph_filter_country_in_keeps_only_eu() -> None:
    g: nx.MultiGraph = nx.MultiGraph()
    g.add_node("PAR-R-1", site_id="PAR", vendor="cisco")
    g.add_node("NYC-R-1", site_id="NYC", vendor="cisco")
    g.add_node("LON-R-1", site_id="LON", vendor="cisco")
    # Edges between them (irrelevant for the node filter).
    g.add_edge("PAR-R-1", "LON-R-1", link_id="PL", **_common())
    g.add_edge("LON-R-1", "NYC-R-1", link_id="LN", **_common())
    h = subgraph_filter(
        g, SubgraphConstraints(country_in=frozenset({"FR", "GB"})),
    )
    assert "PAR-R-1" in h
    assert "LON-R-1" in h
    assert "NYC-R-1" not in h


# ────────────────────────────── #11 ECMP-set reroute detection ─────────────────


def test_simulate_isis_reports_partial_ecmp_reroute() -> None:
    """ECMP {B, C} pre-failure; after AB drops, the set becomes {C}. That's
    a reroute, even though C was already in the set before."""
    g: nx.MultiGraph = nx.MultiGraph()
    for n in ("A", "B", "C", "D"):
        g.add_node(n)
    g.add_edge("A", "B", link_id="AB", **_common(isis_metric=10))
    g.add_edge("A", "C", link_id="AC", **_common(isis_metric=10))
    g.add_edge("B", "D", link_id="BD", **_common(isis_metric=10))
    g.add_edge("C", "D", link_id="CD", **_common(isis_metric=10))
    # Pre-failure: A→D ECMP first-hops = {B, C}.
    fib = isis_fib(g, "A")
    first_hops_before = {p.nodes[1] for p in fib.routes["D"]}
    assert first_hops_before == {"B", "C"}
    # Fail AB; first-hops set must now be {C} — a detected reroute.
    delta = simulate_isis(g, "A", failed_link_ids=("AB",))
    reroute_dsts = {dst for _src, dst, _h in delta.services_rerouted}
    assert "D" in reroute_dsts


# ────────────────────────────── #12 TI-LFA disjoint backup ─────────────────────


def test_tilfa_prefers_disjoint_backup() -> None:
    """When ECMP siblings exist post-failure, TI-LFA must prefer one that
    is link-disjoint from the primary's onward path."""
    g: nx.MultiGraph = nx.MultiGraph()
    for n in ("A", "B", "C", "D"):
        g.add_node(n)
    # Primary A→B→D and alternate A→C→D both metric 20. No shared links.
    g.add_edge("A", "B", link_id="AB", **_common(isis_metric=10))
    g.add_edge("B", "D", link_id="BD", **_common(isis_metric=10))
    g.add_edge("A", "C", link_id="AC", **_common(isis_metric=10))
    g.add_edge("C", "D", link_id="CD", **_common(isis_metric=10))
    backup = precompute_tilfa(g, "A", "D")
    assert backup is not None
    assert backup.disjoint_from_primary is True


def test_tilfa_flags_non_disjoint_backup() -> None:
    """If only a non-disjoint backup exists, the flag is False so the agent
    can warn the operator."""
    g: nx.MultiGraph = nx.MultiGraph()
    for n in ("A", "B", "T", "D"):
        g.add_node(n)
    # Primary A→B→T→D; "backup" must reuse T-D because there's no other way to D.
    g.add_edge("A", "B", link_id="AB", **_common(isis_metric=10))
    g.add_edge("A", "T", link_id="AT", **_common(isis_metric=30))
    g.add_edge("B", "T", link_id="BT", **_common(isis_metric=10))
    g.add_edge("T", "D", link_id="TD", **_common(isis_metric=10))
    backup = precompute_tilfa(g, "A", "D")
    assert backup is not None
    assert backup.disjoint_from_primary is False


# ────────────────────────────── Regression: existing burn semantics ────────────


def test_burn_at_breach_threshold_is_breach() -> None:
    """Audit gap #8 spillover: SLA-burn already returned BREACH at ≥100%, no
    change needed there. Sanity-check."""
    now = datetime.now(UTC)
    outages = [OutageInterval(started_at=now - timedelta(minutes=45), ended_at=now)]
    report = burn_report("enterprise", outages, now=now)  # allowance ~43.2 min
    assert report.severity == "BREACH"
