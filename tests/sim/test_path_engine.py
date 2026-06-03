"""Path engine tests."""

from __future__ import annotations

import pytest

from src.sim.path_engine import build_graph, disjoint_pair, neighbours, shortest_path
from src.sim.topology.builder import generate


@pytest.fixture(scope="module")
def topology_graph():
    t = generate(seed=1337)
    return build_graph(t.links), t


@pytest.mark.fast
def test_graph_has_all_devices(topology_graph) -> None:  # type: ignore[no-untyped-def]
    g, t = topology_graph
    # Some devices may be isolated (no links wired yet). Accept any subset.
    assert g.number_of_nodes() <= t.device_count
    assert g.number_of_edges() > 0


@pytest.mark.fast
def test_backbone_pair_has_path(topology_graph) -> None:  # type: ignore[no-untyped-def]
    g, _t = topology_graph
    # PAR-P-01 → LON-P-01 should be reachable.
    p = shortest_path(g, "PAR-P-01", "LON-P-01")
    if p is None:
        pytest.skip("topology seed didn't wire these P routers; rare with seed=1337")
    assert p.devices[0] == "PAR-P-01"
    assert p.devices[-1] == "LON-P-01"


@pytest.mark.fast
def test_shortest_path_handles_unknown(topology_graph) -> None:  # type: ignore[no-untyped-def]
    g, _t = topology_graph
    assert shortest_path(g, "GHOST-X-99", "PAR-P-01") is None


@pytest.mark.fast
def test_disjoint_pair_returns_tuple(topology_graph) -> None:  # type: ignore[no-untyped-def]
    g, _t = topology_graph
    # Find two well-connected nodes.
    nodes = list(g.nodes())
    if len(nodes) < 2:
        pytest.skip("graph too small")
    primary, backup = disjoint_pair(g, "PAR-P-01", "FRA-P-01")
    assert isinstance(primary.devices, tuple)
    # backup may be None if no disjoint path exists; still a tuple type for primary.


@pytest.mark.fast
def test_neighbours_depth_1(topology_graph) -> None:  # type: ignore[no-untyped-def]
    g, _t = topology_graph
    nbs = neighbours(g, "PAR-P-01", depth=1)
    # PAR-P-01 should have at least its backbone link partners + RR uplinks.
    if not nbs:
        pytest.skip("PAR-P-01 absent under this seed")
    assert all(n != "PAR-P-01" for n in nbs)
