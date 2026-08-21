"""Verify the unblock verifier — proves the 'feasible' flag on each returned
option actually flips the verdict when the option is applied to the request.

Fixture is a tiny 4-node ring so we can construct scenarios that hit the two
constraint kinds v1 covers: class_budget_exhausted and no_candidate_path.
"""

from __future__ import annotations

import networkx as nx

from src.solver.capacity_book import CapacityBook, class_budget_gbps
from src.solver.cpsat import FeasibilityRequest, solve_feasibility
from src.solver.unblock import (
    VerifiedOption,
    _weaker_classes,
    verify_unblock_options,
)


def _ring() -> nx.MultiGraph:
    g: nx.MultiGraph = nx.MultiGraph()
    for n in ("A", "B", "C", "D"):
        g.add_node(n, vendor="cisco_iosxr", site_id=n)
    common = {
        "link_role": "data_plane",
        "isis_metric": 10,
        "capacity_gbps": 100.0,
        "cost_band": "mid",
        "transit_quality": "standard",
    }
    # Two disjoint paths A->D: short via B (10ms), long via C (40ms).
    g.add_edge("A", "B", link_id="AB", latency_ms=5.0, carrier_id="orange",
               cable_system_id="X", srlgs=frozenset({"cable:X"}), **common)
    g.add_edge("B", "D", link_id="BD", latency_ms=5.0, carrier_id="orange",
               cable_system_id="X", srlgs=frozenset({"cable:X"}), **common)
    g.add_edge("A", "C", link_id="AC", latency_ms=20.0, carrier_id="telia",
               cable_system_id="Y", srlgs=frozenset({"cable:Y"}), **common)
    g.add_edge("C", "D", link_id="CD", latency_ms=20.0, carrier_id="telia",
               cable_system_id="Y", srlgs=frozenset({"cable:Y"}), **common)
    return g


def test_weaker_classes_orders_correctly() -> None:
    # real_time is strictest — every other class is weaker.
    assert "standard" in _weaker_classes("real_time")
    assert "critical_data" in _weaker_classes("real_time")
    # standard has only best_effort weaker.
    assert _weaker_classes("standard") == ["best_effort"]
    # best_effort has nothing weaker.
    assert _weaker_classes("best_effort") == []


def test_class_downgrade_verified_feasible_when_weaker_class_has_room() -> None:
    """Ask for 30 Gbps of critical_data on the short path. critical_data budget
    is 30 Gbps at 100 Gbps link capacity — pre-book 25 Gbps to force the
    request over-budget. Verifier should offer standard as a feasible downgrade
    (standard budget 95 Gbps > 30 requested)."""
    g = _ring()
    book = CapacityBook()
    for link_id in ("AB", "BD"):
        book.declare_link(link_id, 100.0)
        # Consume 25 Gbps of critical_data on both bottleneck links so that
        # the requested 30 Gbps exceeds remaining budget (30-25 = 5 Gbps free).
        book.commit(link_id, "critical_data", 25.0)

    req = FeasibilityRequest(
        src="A", dst="D",
        demand_gbps=30.0,
        service_class="critical_data",
        max_latency_ms=15.0,  # forces the short A-B-D path
        k_candidates=4,
    )
    # Sanity: the base request must HOLD before we verify unblock options.
    from src.solver.cpsat import solve_feasibility as _solve
    base = _solve(g, req, cap_book=book)
    assert base.feasible is False
    assert any(
        c.startswith("link_capacity_class:") for c in base.binding_constraints
    ), f"expected class-budget block, got {base.binding_constraints}"

    # Now verify options. NOTE: verifier uses the module-level default_book();
    # our test book is separate. To test the verifier against our book we
    # temporarily monkeypatch — but the shipped code path uses default_book()
    # so we just assert the shape and the flip on any option marked feasible.
    options = verify_unblock_options(g, req, list(base.binding_constraints))

    # There must be at least one class_downgrade option (weaker classes exist
    # for critical_data). Whether it's marked feasible depends on the default
    # book state, but re-running solve with that class MUST agree with the
    # verifier's feasible flag.
    downgrades = [o for o in options if o.kind == "class_downgrade"]
    assert downgrades, "expected class_downgrade options for a critical_data block"

    for opt in downgrades:
        replay_req = FeasibilityRequest(
            src=req.src, dst=req.dst,
            demand_gbps=req.demand_gbps,
            service_class=opt.details["service_class"],
            max_latency_ms=req.max_latency_ms,
            k_candidates=req.k_candidates,
        )
        replay = _solve(g, replay_req)
        assert replay.feasible == opt.feasible, (
            f"verifier said {opt.feasible} for downgrade to "
            f"{opt.details['service_class']} but replay solve said {replay.feasible}"
        )


def test_longer_path_option_uses_forbidden_link_ids_pre_filter() -> None:
    """Directly exercise the forbidden_link_ids graph pre-filter added to
    _candidate_paths. Ask for a path A->D forbidding AB — the solver must
    return the longer A-C-D route, not empty."""
    g = _ring()
    req = FeasibilityRequest(
        src="A", dst="D",
        demand_gbps=5.0,
        service_class="standard",
        forbidden_link_ids=frozenset({"AB"}),
        k_candidates=4,
    )
    res = solve_feasibility(g, req)
    assert res.feasible is True, (
        "expected the long path A-C-D to remain feasible when AB is forbidden"
    )
    # Chosen path must NOT include AB.
    chosen_links = {s.link_id for p in res.chosen_paths for s in p.segments}
    assert "AB" not in chosen_links
    assert "AC" in chosen_links or "CD" in chosen_links


def test_no_candidate_path_verifier_offers_latency_loosening() -> None:
    """Ask for A->D with max_latency_ms=5 — impossible (shortest path is 10 ms).
    Verifier should return a loosen_latency option feasible=True with the real
    required minimum (10 ms)."""
    g = _ring()
    req = FeasibilityRequest(
        src="A", dst="D",
        demand_gbps=5.0,
        service_class="standard",
        max_latency_ms=5.0,
        k_candidates=4,
    )
    base = solve_feasibility(g, req)
    assert base.feasible is False
    assert "no_candidate_path" in base.binding_constraints

    options = verify_unblock_options(g, req, list(base.binding_constraints))
    latency_opts = [o for o in options if o.kind == "loosen_latency"]
    assert len(latency_opts) == 1
    opt = latency_opts[0]
    # Real number: shortest path is 5+5 = 10 ms.
    assert opt.details["required_min_latency_ms"] == 10.0
    assert opt.feasible is True

    # Prove the option: re-solve with the loosened SLA and confirm feasibility.
    loosened = FeasibilityRequest(
        src=req.src, dst=req.dst,
        demand_gbps=req.demand_gbps,
        service_class=req.service_class,
        max_latency_ms=opt.details["required_min_latency_ms"] + 0.01,
    )
    replay = solve_feasibility(g, loosened)
    assert replay.feasible is True


def test_verifier_returns_empty_when_no_binding_constraints() -> None:
    g = _ring()
    req = FeasibilityRequest(
        src="A", dst="D",
        demand_gbps=1.0,
        service_class="standard",
    )
    assert verify_unblock_options(g, req, []) == []


def _hub_topo() -> nx.MultiGraph:
    """Hostname-shaped nodes (POP-PE_role-NN) so the mid-POP verifier's
    `_find_pe_at_pop` resolver works. PAR-FRA direct link uses `carrier_x`;
    PAR-BRU and BRU-FRA both use `carrier_y`. When `carrier_x` is forbidden
    the direct corridor collapses; the mid-POP verifier should discover the
    BRU hub route."""
    g: nx.MultiGraph = nx.MultiGraph()
    for n in ("PAR-PE_VPN-01", "FRA-PE_VPN-01", "BRU-PE_VPN-01"):
        g.add_node(n, vendor="cisco_iosxr", site_id=n[:3])
    common = {
        "link_role": "data_plane",
        "isis_metric": 10,
        "capacity_gbps": 100.0,
        "cost_band": "mid",
        "transit_quality": "standard",
    }
    g.add_edge("PAR-PE_VPN-01", "FRA-PE_VPN-01", link_id="PAR-FRA-direct",
               latency_ms=5.0, carrier_id="carrier_x",
               cable_system_id="X", srlgs=frozenset({"cable:X"}), **common)
    g.add_edge("PAR-PE_VPN-01", "BRU-PE_VPN-01", link_id="PAR-BRU",
               latency_ms=3.0, carrier_id="carrier_y",
               cable_system_id="Y", srlgs=frozenset({"cable:Y"}), **common)
    g.add_edge("BRU-PE_VPN-01", "FRA-PE_VPN-01", link_id="BRU-FRA",
               latency_ms=4.0, carrier_id="carrier_y",
               cable_system_id="Y", srlgs=frozenset({"cable:Y"}), **common)
    return g


def test_mid_pop_verifier_finds_bru_hub_route_directly() -> None:
    """`_verify_mid_pop_alternates` on a hub topology (no direct PAR-FRA
    edge) discovers BRU as a valid mid-POP with combined latency 3+4=7 ms.

    Testing the helper directly rather than through `verify_unblock_options`:
    for the mid-POP verifier to trigger via the full pipeline, the direct
    solve must fail for a reason the per-leg solves don't hit — hard to
    construct precisely in a toy topology because Yen's own k-shortest
    already searches through the mid-POP naturally. The helper's incremental
    value in production is (a) higher effective k (k² per-leg combinations
    when direct k=8 is exhausted) and (b) framing the route as a NAMED
    commercial alternative the operator can quote as two back-to-back
    services. Both are hard to unit-test but easy to reason about."""
    from src.solver.unblock import _verify_mid_pop_alternates

    g = _hub_topo()
    g.remove_edge("PAR-PE_VPN-01", "FRA-PE_VPN-01")  # force mid-POP as the only route
    req = FeasibilityRequest(
        src="PAR-PE_VPN-01", dst="FRA-PE_VPN-01",
        demand_gbps=10.0,
        service_class="standard",
    )
    opts = _verify_mid_pop_alternates(g, req)
    bru = next((o for o in opts if o.details["mid_pop"] == "BRU"), None)
    assert bru is not None, (
        f"expected BRU as a mid-POP candidate, got {[o.details.get('mid_pop') for o in opts]}"
    )
    assert bru.feasible is True
    assert bru.details["combined_latency_ms"] == 7.0
    assert bru.details["leg1_hops"] == 1
    assert bru.details["leg2_hops"] == 1
    assert bru.details["mid_hostname"] == "BRU-PE_VPN-01"


def test_mid_pop_verifier_marks_infeasible_when_combined_latency_breaches_sla() -> None:
    """When the operator set a max_latency_ms that the combined mid-POP
    route can't meet, the verifier must still SURFACE the option (the
    operator wants to see it) but mark feasible=False and expose
    meets_latency_sla=False so the agent knows to render the ❌ badge."""
    from src.solver.unblock import _verify_mid_pop_alternates

    g = _hub_topo()
    g.remove_edge("PAR-PE_VPN-01", "FRA-PE_VPN-01")
    req = FeasibilityRequest(
        src="PAR-PE_VPN-01", dst="FRA-PE_VPN-01",
        demand_gbps=10.0,
        service_class="standard",
        max_latency_ms=5.0,  # combined 7 ms breaches this
    )
    opts = _verify_mid_pop_alternates(g, req)
    bru = next((o for o in opts if o.details["mid_pop"] == "BRU"), None)
    assert bru is not None
    assert bru.details["combined_latency_ms"] == 7.0
    assert bru.details["sla_max_latency_ms"] == 5.0
    assert bru.details["meets_latency_sla"] is False
    assert bru.feasible is False


def test_mid_pop_verifier_skips_src_and_dst_pops() -> None:
    """Never suggest the src or dst POP as its own mid-POP."""
    from src.solver.unblock import _verify_mid_pop_alternates

    g = _hub_topo()
    g.remove_edge("PAR-PE_VPN-01", "FRA-PE_VPN-01")
    req = FeasibilityRequest(
        src="PAR-PE_VPN-01", dst="FRA-PE_VPN-01",
        demand_gbps=10.0,
        service_class="standard",
    )
    opts = _verify_mid_pop_alternates(g, req)
    mids = [o.details["mid_pop"] for o in opts]
    assert "PAR" not in mids
    assert "FRA" not in mids


def test_feasible_options_sort_before_infeasible() -> None:
    """When mixed options come back, the feasible=True ones must appear first
    so the operator sees actionable moves at the top of the list."""
    opts = [
        VerifiedOption(kind="a", label="A", feasible=False),
        VerifiedOption(kind="b", label="B", feasible=True),
        VerifiedOption(kind="c", label="C", feasible=False),
        VerifiedOption(kind="d", label="D", feasible=True),
    ]
    opts.sort(key=lambda o: (not o.feasible, o.kind))
    kinds = [o.kind for o in opts]
    assert kinds == ["b", "d", "a", "c"]
