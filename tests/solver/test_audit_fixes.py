"""Tests for the post-Phase-2 audit fixes (the 5 real ones)."""

from __future__ import annotations

import networkx as nx

from src.common import tracing
from src.solver.capacity_book import CapacityBook
from src.solver.cpsat import (
    FeasibilityRequest,
    _paths_share_any_link,
    solve_feasibility,
)
from src.solver.kshortest import yen_k_shortest
from src.solver.proof import Proof
from src.solver.proof import new as new_proof

# ────────────────────────────── #2 parallel-edge bottleneck ─────────────────────


def _two_parallel_edges() -> nx.MultiGraph:
    """A-B with two 10G parallel fibres; B-C single 5G."""
    g: nx.MultiGraph = nx.MultiGraph()
    g.add_node("A")
    g.add_node("B")
    g.add_node("C")
    common = {"link_role": "data_plane", "isis_metric": 10, "latency_ms": 5.0}
    g.add_edge(
        "A", "B", link_id="AB1", capacity_gbps=10.0,
        carrier_id="orange", cable_system_id="X",
        srlgs=frozenset({"cable:X", "carrier:orange"}),
        **common,
    )
    g.add_edge(
        "A", "B", link_id="AB2", capacity_gbps=10.0,
        carrier_id="telia", cable_system_id="Y",
        srlgs=frozenset({"cable:Y", "carrier:telia"}),
        **common,
    )
    g.add_edge(
        "B", "C", link_id="BC", capacity_gbps=5.0,
        carrier_id="lumen", cable_system_id="Z",
        srlgs=frozenset({"cable:Z", "carrier:lumen"}),
        **common,
    )
    return g


def test_parallel_edges_aggregate_capacity_into_hop() -> None:
    """Two 10G parallels between A and B → hop capacity 20G, not 10G."""
    g = _two_parallel_edges()
    paths = yen_k_shortest(g, "A", "C", k=1)
    assert len(paths) == 1
    p = paths[0]
    # Segment A→B should carry aggregated 20G; B→C is 5G.
    ab_seg = p.segments[0]
    bc_seg = p.segments[1]
    assert ab_seg.capacity_gbps == 20.0
    assert bc_seg.capacity_gbps == 5.0
    # Bottleneck is min(20, 5) = 5.
    assert p.bottleneck_gbps == 5.0


def test_parallel_link_ids_listed_on_hop() -> None:
    g = _two_parallel_edges()
    paths = yen_k_shortest(g, "A", "C", k=1)
    ab_seg = paths[0].segments[0]
    assert set(ab_seg.parallel_link_ids) == {"AB1", "AB2"}


def test_parallel_edges_srlgs_unioned_per_hop() -> None:
    """Cutting EITHER parallel cable can affect the hop, so hop's SRLG set
    must be the UNION across parallel edges."""
    g = _two_parallel_edges()
    paths = yen_k_shortest(g, "A", "C", k=1)
    ab_seg = paths[0].segments[0]
    assert "cable:X" in ab_seg.srlgs
    assert "cable:Y" in ab_seg.srlgs


# ────────────────────────────── #5 backup auto-disjoint ─────────────────────────


def _diamond_with_shared_link() -> nx.MultiGraph:
    """A→B→D via BD, A→C→D via CD, both paths must transit a shared T link
    (T-D) — without auto-disjointness, the solver would happily pick both
    A→B→T→D and A→C→T→D as "primary + backup" but T-D is a single point of
    failure that kills both.
    """
    g: nx.MultiGraph = nx.MultiGraph()
    for n in ("A", "B", "C", "T", "D"):
        g.add_node(n)
    common = {"link_role": "data_plane", "isis_metric": 10,
              "capacity_gbps": 100.0, "latency_ms": 5.0}
    # A → B → T → D
    g.add_edge("A", "B", link_id="AB", **common)
    g.add_edge("B", "T", link_id="BT", **common)
    # A → C → T → D
    g.add_edge("A", "C", link_id="AC", **common)
    g.add_edge("C", "T", link_id="CT", **common)
    # Shared bottleneck T → D.
    g.add_edge("T", "D", link_id="TD", **common)
    return g


def test_require_primary_and_backup_shared_link_feasible_under_1to1() -> None:
    """Bug #3 (round 3): primary + backup sharing T-D is FEASIBLE under 1:1
    protection accounting — only one path carries traffic at a time, so the
    shared link's reservation is 1× demand, not 2×.

    Operators wanting SPOF protection should add `srlg_diverse=True`.
    """
    g = _diamond_with_shared_link()
    book = CapacityBook()
    req = FeasibilityRequest(
        src="A", dst="D",
        demand_gbps=5.0,
        service_class="standard",
        require_primary_and_backup=True,
        k_candidates=6,
    )
    res = solve_feasibility(g, req, cap_book=book)
    assert res.feasible is True
    assert len(res.chosen_paths) == 2


def test_require_primary_and_backup_works_when_disjoint_exists() -> None:
    """When two genuinely disjoint paths exist, the solver returns them."""
    g: nx.MultiGraph = nx.MultiGraph()
    for n in ("A", "B", "C", "D"):
        g.add_node(n)
    common = {"link_role": "data_plane", "isis_metric": 10,
              "capacity_gbps": 100.0, "latency_ms": 5.0}
    g.add_edge("A", "B", link_id="AB", **common)
    g.add_edge("B", "D", link_id="BD", **common)
    g.add_edge("A", "C", link_id="AC", **common)
    g.add_edge("C", "D", link_id="CD", **common)
    book = CapacityBook()
    req = FeasibilityRequest(
        src="A", dst="D",
        demand_gbps=5.0,
        service_class="standard",
        require_primary_and_backup=True,
        k_candidates=6,
    )
    res = solve_feasibility(g, req, cap_book=book)
    assert res.feasible is True
    assert len(res.chosen_paths) == 2
    # Verify the chosen pair is actually edge-disjoint.
    p1, p2 = res.chosen_paths
    assert not _paths_share_any_link(p1, p2)


# ────────────────────────────── #36 proof hash chain ────────────────────────────


def test_proof_seal_is_deterministic() -> None:
    p = Proof(function="t", inputs={"a": 1})
    p.result = {"x": 42}
    h1 = p.seal()
    h2 = p.seal()
    assert h1 == h2


def test_proof_hash_changes_on_result_tamper() -> None:
    p = Proof(function="t", inputs={"a": 1})
    p.result = {"x": 42}
    h1 = p.seal()
    p.result["x"] = 99
    h2 = p.compute_hash()
    assert h1 != h2
    assert p.verify() is False


def test_proof_chain_links() -> None:
    p1 = Proof(function="step1", inputs={"i": 1})
    p1.result = {"o": 1}
    p1.seal()
    p2 = Proof(function="step2", inputs={"i": 2}, previous_proof_hash=p1.proof_hash)
    p2.result = {"o": 2}
    p2.seal()
    assert p2.previous_proof_hash == p1.proof_hash
    # Chain verifies if you re-walk: each proof verifies its own hash + matches
    # the link from previous.
    assert p1.verify()
    assert p2.verify()


def test_proof_verify_true_after_seal() -> None:
    p = Proof(function="t", inputs={"a": 1})
    p.seal()
    assert p.verify() is True


# ────────────────────────────── #37 prediction_id ───────────────────────────────


def test_proof_carries_prediction_id() -> None:
    with new_proof("sellable", {"src": "A"}, prediction_id="pred-001") as proof:
        proof.result = {"sellable_gbps": 10}
    assert proof.prediction_id == "pred-001"
    payload = proof.to_dict()
    assert payload["prediction_id"] == "pred-001"


def test_with_prediction_id_setter() -> None:
    with new_proof("t") as proof:
        proof.with_prediction_id("pred-X")
    assert proof.prediction_id == "pred-X"


# ────────────────────────────── #40 trace_id on Proof ───────────────────────────


def test_proof_stamps_trace_id_from_context() -> None:
    with tracing.use("trace-abc"), new_proof("t") as proof:
        proof.result = {"ok": True}
    assert proof.trace_id == "trace-abc"
    assert proof.to_dict()["trace_id"] == "trace-abc"


def test_proof_trace_id_none_when_no_context() -> None:
    with new_proof("t") as proof:
        proof.result = {"ok": True}
    assert proof.trace_id is None


# ────────────────────────────── Integration: full Proof shape ───────────────────


def test_seal_idempotent_after_to_dict() -> None:
    """to_dict() auto-seals if not yet sealed; a second to_dict() must yield
    the same hash (not re-seal with a different stamp)."""
    with new_proof("t", {"a": 1}) as proof:
        proof.result = {"y": 2}
    d1 = proof.to_dict()
    d2 = proof.to_dict()
    assert d1["proof_hash"] == d2["proof_hash"]
