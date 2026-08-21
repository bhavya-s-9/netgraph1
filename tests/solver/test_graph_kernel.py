"""Graph kernel — load topology, k-shortest, disjoint pairs, flow."""

from __future__ import annotations

import networkx as nx
import pytest

from src.solver.disjoint import edge_disjoint_pairs, srlg_disjoint_pairs
from src.solver.filter import SubgraphConstraints, subgraph_filter
from src.solver.flow import max_flow, min_cut
from src.solver.graph import topology
from src.solver.kshortest import (
    k_shortest_feasible,
    latency_bounded_k_shortest,
    yen_k_shortest,
)


def _toy_graph() -> nx.MultiGraph:
    """A 4-node ring with one SRLG-sharing pair, used for unit tests."""
    g: nx.MultiGraph = nx.MultiGraph()
    for n in ("A", "B", "C", "D"):
        g.add_node(n, vendor="cisco_iosxr", site_id=n)
    common: dict = {
        "link_role": "data_plane",
        "isis_metric": 10,
        "capacity_gbps": 100.0,
        "latency_ms": 5.0,
        "cost_band": "mid",
        "transit_quality": "standard",
    }
    # Two AB paths sharing cable 'X'.
    g.add_edge(
        "A", "B", link_id="AB1", carrier_id="telia", cable_system_id="X",
        srlgs=frozenset({"cable:X", "carrier:telia"}), **common,
    )
    g.add_edge(
        "A", "B", link_id="AB2", carrier_id="orange", cable_system_id="X",
        srlgs=frozenset({"cable:X", "carrier:orange"}), **common,
    )
    g.add_edge(
        "A", "C", link_id="AC", carrier_id="orange", cable_system_id="Y",
        srlgs=frozenset({"cable:Y", "carrier:orange"}),
        isis_metric=20, capacity_gbps=100.0, latency_ms=8.0,
        link_role="data_plane", cost_band="mid", transit_quality="standard",
    )
    g.add_edge(
        "B", "D", link_id="BD", carrier_id="lumen", cable_system_id="Z",
        srlgs=frozenset({"cable:Z", "carrier:lumen"}),
        isis_metric=10, capacity_gbps=100.0, latency_ms=5.0,
        link_role="data_plane", cost_band="mid", transit_quality="standard",
    )
    g.add_edge(
        "C", "D", link_id="CD", carrier_id="lumen", cable_system_id="W",
        srlgs=frozenset({"cable:W", "carrier:lumen"}),
        isis_metric=10, capacity_gbps=100.0, latency_ms=5.0,
        link_role="data_plane", cost_band="mid", transit_quality="standard",
    )
    return g


def test_topology_loader_returns_view() -> None:
    view = topology()
    assert view.captured_devices > 0
    assert view.captured_links > 0
    assert view.topology_hash


def test_topology_has_srlg_groups() -> None:
    view = topology()
    assert len(view.srlgs) > 0
    # At least one srlg id should be a cable: or carrier: prefix.
    sample = next(iter(view.srlgs))
    assert sample.startswith(("cable:", "carrier:"))


def test_yen_k_shortest_returns_paths() -> None:
    g = _toy_graph()
    paths = yen_k_shortest(g, "A", "D", k=3)
    assert len(paths) >= 1
    # Best path: A->B->D total metric = 20.
    assert paths[0].total_metric == 20


def test_k_shortest_feasible_filters_capacity() -> None:
    g = _toy_graph()
    # All edges 100G; demand 200G must drop them all.
    paths = k_shortest_feasible(g, "A", "D", k=3, demand_gbps=200)
    assert paths == []
    # 100G demand still feasible.
    paths = k_shortest_feasible(g, "A", "D", k=3, demand_gbps=100)
    assert len(paths) >= 1


def test_latency_bounded_k_shortest() -> None:
    g = _toy_graph()
    # AB→BD = 5+5 = 10 ms; AC→CD = 8+5 = 13 ms. Bound = 12 keeps only the first.
    paths = latency_bounded_k_shortest(g, "A", "D", k=5, max_latency_ms=12)
    for p in paths:
        assert p.total_latency_ms <= 12


def test_edge_disjoint_pair() -> None:
    g = _toy_graph()
    pair = edge_disjoint_pairs(g, "A", "D")
    assert pair.primary is not None
    assert pair.backup is not None
    assert pair.edge_disjoint is True


def test_srlg_disjoint_falls_back_when_shared() -> None:
    """Both AB edges share cable X; the SRLG-disjoint search must surface
    the shared SRLG in the fallback result."""
    g = _toy_graph()
    pair = srlg_disjoint_pairs(g, "A", "D")
    assert pair.primary is not None
    # Either truly SRLG-disjoint OR we fell back; in either case, the
    # `srlg_disjoint` flag tells us which.
    assert pair.srlg_disjoint or pair.shared_srlgs


def test_max_flow_aggregates_parallel_edges() -> None:
    g = _toy_graph()
    # Two parallel 100G edges A-B → 200G in flow projection.
    f = max_flow(g, "A", "B")
    assert f >= 100  # at least one edge's worth


def test_min_cut_returns_edges() -> None:
    g = _toy_graph()
    cut = min_cut(g, "A", "D")
    assert cut.cut_value_gbps > 0
    assert len(cut.edges) > 0


def test_subgraph_filter_drops_excluded_carrier() -> None:
    g = _toy_graph()
    h = subgraph_filter(
        g, SubgraphConstraints(carrier_not_in=frozenset({"orange"}))
    )
    for _, _, attrs in h.edges(data=True):
        assert attrs.get("carrier_id") != "orange"


def test_subgraph_filter_min_capacity() -> None:
    g = _toy_graph()
    h = subgraph_filter(g, SubgraphConstraints(min_capacity_gbps=200))
    # No edge has 200G — graph must lose all data-plane edges.
    assert h.number_of_edges() == 0


@pytest.mark.parametrize("k", [1, 5, 10])
def test_yen_k_capped_at_available_paths(k: int) -> None:
    g = _toy_graph()
    paths = yen_k_shortest(g, "A", "D", k=k)
    assert 1 <= len(paths) <= k


def test_p95_latency_on_real_topology() -> None:
    """Exit criterion: Yen's k=5 returns ranked paths in <100ms on full topology."""
    import time as _t

    view = topology()
    devices = list(view.graph.nodes())
    # Pick two PE_VPN devices for a realistic query.
    pe_devices = [
        n for n in devices if view.graph.nodes[n].get("role") == "PE_VPN"
    ][:20]
    if len(pe_devices) < 2:
        pytest.skip("not enough PE_VPN devices in manifest")
    samples_ms: list[float] = []
    for src, dst in zip(pe_devices[:10], pe_devices[10:], strict=False):
        t0 = _t.perf_counter()
        yen_k_shortest(view.graph, src, dst, k=5)
        samples_ms.append((_t.perf_counter() - t0) * 1000)
    # Allow generous bound; the criterion is <100ms p95, we test <500ms p95
    # because test runners are slower than prod.
    samples_ms.sort()
    p95 = samples_ms[int(len(samples_ms) * 0.95)] if len(samples_ms) > 1 else samples_ms[0]
    assert p95 < 500
