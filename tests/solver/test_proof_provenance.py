"""Every solver call must stamp topology_hash + capacity_snapshot_hash +
traffic_state_hash + active_faults into its Proof.

Pre-audit: `Proof.topology_hash` had a schema slot but nobody wrote to it.
Callers had no way to prove which network state a given answer was
computed against.
"""

from __future__ import annotations

import networkx as nx
import pytest

from src.solver.bootstrap import ensure_bootstrapped, reset_for_tests
from src.solver.capacity_book import CapacityBook
from src.solver.cpsat import FeasibilityRequest, solve_feasibility, solve_sellable_bw
from src.solver.graph import TopologyStats, TopologyView


def _tiny_view() -> tuple[TopologyView, CapacityBook]:
    g: nx.MultiGraph = nx.MultiGraph()
    g.add_node("A", role="P")
    g.add_node("B", role="P")
    g.add_edge("A", "B", link_id="L1", capacity_gbps=100.0, latency_ms=1.0,
               jitter_ms=0.1, isis_metric=10, srlgs=frozenset(),
               carrier_id=None, cost_band="mid", link_role="data_plane")
    view = TopologyView(
        graph=g, edge_index={"L1": ("A", "B", 0)}, srlgs={},
        topology_hash="test-hash-abc", captured_devices=2, captured_links=1,
        stats=TopologyStats(2, 1, 0, 0, 0, 0, 0, 0),
    )
    b = CapacityBook()
    b.declare_link("L1", 100.0)
    return view, b


def test_sellable_bw_proof_carries_provenance():
    view, b = _tiny_view()
    res = solve_sellable_bw(
        view.graph, src="A", dst="B", service_class="real_time",
        cap_book=b, redundancy="none", topology_view=view,
    )
    p = res.proof
    assert p.topology_hash == "test-hash-abc"
    assert p.capacity_snapshot_hash is not None
    assert len(p.capacity_snapshot_hash) == 64  # sha256 hex
    # traffic_state_hash may be None if the traffic layer wasn't
    # initialised in this test — the field being present in the Proof
    # dict is what matters, not that it's non-null.
    assert "traffic_state_hash" in p.to_dict()
    assert "active_faults" in p.to_dict()
    # Faults list may be empty; the field must exist.
    assert isinstance(p.active_faults, tuple)


def test_feasibility_proof_carries_provenance():
    view, b = _tiny_view()
    req = FeasibilityRequest(
        src="A", dst="B", demand_gbps=1.0, service_class="standard",
    )
    res = solve_feasibility(view.graph, req, cap_book=b, topology_view=view)
    p = res.proof
    assert p.topology_hash == "test-hash-abc"
    assert p.capacity_snapshot_hash is not None
    assert isinstance(p.active_faults, tuple)


def test_proof_hash_covers_new_provenance_fields():
    """Changing capacity_snapshot_hash changes the proof_hash."""
    from src.solver.proof import Proof
    p1 = Proof(function="test", topology_hash="tp", capacity_snapshot_hash="c1")
    p2 = Proof(function="test", topology_hash="tp", capacity_snapshot_hash="c2")
    # Explicit id/gen_at difference — normalise proof_id for comparison
    p2.proof_id = p1.proof_id
    p2.generated_at = p1.generated_at
    assert p1.compute_hash() != p2.compute_hash()


def test_proof_hash_covers_active_faults():
    from src.solver.proof import Proof
    p1 = Proof(function="test", active_faults=())
    p2 = Proof(function="test", active_faults=("L1",))
    p2.proof_id = p1.proof_id
    p2.generated_at = p1.generated_at
    assert p1.compute_hash() != p2.compute_hash()


def test_bootstrapped_solver_stamps_traffic_state_hash():
    """Full-manifest bootstrap → solver output carries a non-null
    traffic_state_hash."""
    reset_for_tests()
    ensure_bootstrapped()
    from src.solver.graph import topology
    view = topology()
    from src.solver.capacity_book import book
    res = solve_sellable_bw(
        view.graph, src="A", dst="B", service_class="standard",
        cap_book=book(), redundancy="none", topology_view=view,
    )
    # Traffic init happened in the bootstrap → hash should be non-null.
    assert res.proof.traffic_state_hash is not None
    assert len(res.proof.traffic_state_hash) == 64
