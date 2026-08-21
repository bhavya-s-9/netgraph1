"""CP-SAT feasibility + sellable + redistribute."""

from __future__ import annotations

import networkx as nx

from src.solver.capacity_book import (
    CapacityBook,
    class_budget_gbps,
)
from src.solver.cpsat import (
    FeasibilityRequest,
    RedistributeRequest,
    solve_feasibility,
    solve_redistribute,
    solve_sellable_bw,
)


def _toy() -> nx.MultiGraph:
    g: nx.MultiGraph = nx.MultiGraph()
    for n in ("A", "B", "C", "D"):
        g.add_node(n, vendor="cisco_iosxr", site_id=n)
    common = {
        "link_role": "data_plane",
        "isis_metric": 10,
        "capacity_gbps": 100.0,
        "latency_ms": 5.0,
        "cost_band": "mid",
        "transit_quality": "standard",
    }
    g.add_edge(
        "A", "B", link_id="AB",
        carrier_id="orange", cable_system_id="X",
        srlgs=frozenset({"cable:X", "carrier:orange"}),
        **common,
    )
    g.add_edge(
        "A", "C", link_id="AC",
        carrier_id="telia", cable_system_id="Y",
        srlgs=frozenset({"cable:Y", "carrier:telia"}),
        **common,
    )
    g.add_edge(
        "B", "D", link_id="BD",
        carrier_id="orange", cable_system_id="X",
        srlgs=frozenset({"cable:X", "carrier:orange"}),
        **common,
    )
    g.add_edge(
        "C", "D", link_id="CD",
        carrier_id="telia", cable_system_id="Y",
        srlgs=frozenset({"cable:Y", "carrier:telia"}),
        **common,
    )
    return g


def test_class_budget_caps_real_time_at_20pct() -> None:
    assert class_budget_gbps("real_time", 100.0) == 20.0
    assert class_budget_gbps("critical_data", 100.0) == 30.0
    assert class_budget_gbps("standard", 100.0) == 95.0


def test_feasibility_simple_pass() -> None:
    g = _toy()
    book = CapacityBook()
    req = FeasibilityRequest(
        src="A", dst="D",
        demand_gbps=10.0,
        service_class="standard",
        k_candidates=4,
    )
    res = solve_feasibility(g, req, cap_book=book)
    assert res.feasible is True
    assert len(res.chosen_paths) == 1


def test_feasibility_fails_above_class_budget() -> None:
    g = _toy()
    book = CapacityBook()
    req = FeasibilityRequest(
        src="A", dst="D",
        demand_gbps=25.0,            # > 20 Gbps RT budget on a 100 Gbps link
        service_class="real_time",
        k_candidates=4,
    )
    res = solve_feasibility(g, req, cap_book=book)
    assert res.feasible is False
    assert res.binding_constraints


def test_feasibility_srlg_diverse_required() -> None:
    """With srlg_diverse=True and primary+backup required, the toy graph's two
    A→D paths share no SRLGs (A→B→D uses cable X; A→C→D uses cable Y) so it
    should succeed."""
    g = _toy()
    book = CapacityBook()
    req = FeasibilityRequest(
        src="A", dst="D",
        demand_gbps=10.0,
        service_class="standard",
        require_primary_and_backup=True,
        srlg_diverse=True,
        k_candidates=4,
    )
    res = solve_feasibility(g, req, cap_book=book)
    assert res.feasible is True
    assert len(res.chosen_paths) == 2


def test_feasibility_carrier_forbidden() -> None:
    g = _toy()
    book = CapacityBook()
    req = FeasibilityRequest(
        src="A", dst="D",
        demand_gbps=10.0,
        service_class="standard",
        forbidden_carriers=frozenset({"orange", "telia"}),
        k_candidates=4,
    )
    res = solve_feasibility(g, req, cap_book=book)
    # All carriers banned → no feasible.
    assert res.feasible is False


def test_sellable_bw_returns_limiting_link() -> None:
    g = _toy()
    res = solve_sellable_bw(
        g, src="A", dst="D", service_class="standard", redundancy="edge_disjoint",
    )
    assert res.sellable_gbps > 0
    assert res.limiting_link_id is not None
    assert "standard" in res.per_class_sellable


def test_redistribute_solver_assigns_movables() -> None:
    g = _toy()
    req = RedistributeRequest(
        fixed_demands=(),
        movable_demands=(
            ("A", "D", 10.0, "standard"),
            ("A", "D", 20.0, "standard"),
        ),
        new_demand=("A", "D", 5.0, "real_time"),
    )
    res = solve_redistribute(g, req)
    assert res.feasible is True
    assert len(res.assignments) == 3  # 2 movables + 1 new


def test_proof_includes_topology_hash() -> None:
    g = _toy()
    book = CapacityBook()
    req = FeasibilityRequest(
        src="A", dst="D", demand_gbps=10, service_class="standard",
    )
    res = solve_feasibility(g, req, cap_book=book)
    payload = res.proof.to_dict()
    assert "proof_id" in payload
    assert "latency_ms" in payload["metrics"]
    assert payload["function"] == "solve_feasibility"
