"""Protocol simulator — ISIS+ECMP, SR override, Flex-Algo, BGP, TI-LFA, microloop."""

from __future__ import annotations

import networkx as nx

from src.solver.protocol_sim import (
    BgpRoute,
    FlexAlgoSpec,
    SrPolicy,
    bgp_best_path,
    estimate_microloop,
    isis_fib,
    precompute_tilfa,
    simulate_flex_algo,
    simulate_isis,
    simulate_sr_override,
)


def _diamond() -> nx.MultiGraph:
    """A→{B, C}→D, both legs metric 10 — exposes ECMP at A→D."""
    g: nx.MultiGraph = nx.MultiGraph()
    for n in ("A", "B", "C", "D"):
        g.add_node(n)
    common = {"link_role": "data_plane", "isis_metric": 10, "capacity_gbps": 100.0}
    g.add_edge("A", "B", link_id="AB", **common)
    g.add_edge("A", "C", link_id="AC", **common)
    g.add_edge("B", "D", link_id="BD", **common)
    g.add_edge("C", "D", link_id="CD", **common)
    return g


def _asymmetric_diamond() -> nx.MultiGraph:
    """A→B→D (cheap) vs A→C→D (expensive). On AB failure the primary shifts
    to AC+CD — gives non-empty microloop affected_links."""
    g: nx.MultiGraph = nx.MultiGraph()
    for n in ("A", "B", "C", "D"):
        g.add_node(n)
    g.add_edge("A", "B", link_id="AB", link_role="data_plane",
               isis_metric=10, capacity_gbps=100.0)
    g.add_edge("B", "D", link_id="BD", link_role="data_plane",
               isis_metric=10, capacity_gbps=100.0)
    g.add_edge("A", "C", link_id="AC", link_role="data_plane",
               isis_metric=50, capacity_gbps=100.0)
    g.add_edge("C", "D", link_id="CD", link_role="data_plane",
               isis_metric=50, capacity_gbps=100.0)
    return g


def test_isis_fib_ecmp_returns_two_paths_to_d() -> None:
    g = _diamond()
    fib = isis_fib(g, "A")
    paths = fib.routes["D"]
    # Two equal-cost paths.
    assert len(paths) == 2
    node_seqs = {p.nodes for p in paths}
    assert ("A", "B", "D") in node_seqs
    assert ("A", "C", "D") in node_seqs


def test_isis_simulate_reroutes_after_link_failure() -> None:
    g = _diamond()
    delta = simulate_isis(g, "A", failed_link_ids=("AB",))
    new_paths = delta.new_fib.routes["D"]
    # Only A→C→D remains.
    assert all(p.nodes[1] == "C" for p in new_paths)


def test_sr_override_realises_explicit_hops() -> None:
    g = _diamond()
    pol = SrPolicy(name="test", src="A", dst="D", hop_list=("B",))
    res = simulate_sr_override(g, pol)
    assert res.successful is True
    assert res.realised_path == ("A", "B", "D")


def test_sr_override_fails_with_missing_link() -> None:
    g = _diamond()
    pol = SrPolicy(name="bad", src="A", dst="D", hop_list=("XYZ",))
    res = simulate_sr_override(g, pol)
    assert res.successful is False


def test_flex_algo_excludes_carrier() -> None:
    g: nx.MultiGraph = nx.MultiGraph()
    for n in ("A", "B", "C"):
        g.add_node(n)
    g.add_edge(
        "A", "B", link_id="AB", link_role="data_plane",
        isis_metric=10, carrier_id="telia",
    )
    g.add_edge(
        "A", "C", link_id="AC", link_role="data_plane",
        isis_metric=10, carrier_id="orange",
    )
    g.add_edge(
        "B", "C", link_id="BC", link_role="data_plane",
        isis_metric=10, carrier_id="telia",
    )
    fib = simulate_flex_algo(
        g, "A", FlexAlgoSpec(algo_id=128, excluded_carriers=frozenset({"telia"})),
    )
    # Telia edges gone — A→C direct, A→B unreachable via algo plane.
    assert "C" in fib.routes
    assert "B" not in fib.routes


def test_bgp_best_path_local_pref_wins() -> None:
    routes = [
        BgpRoute("10/8", "1.1.1.1", local_pref=100, as_path_length=2, med=0, igp_cost=10, router_id="2.2"),
        BgpRoute("10/8", "1.1.1.2", local_pref=200, as_path_length=3, med=0, igp_cost=10, router_id="1.1"),
    ]
    winner = bgp_best_path(routes)
    assert winner is not None
    assert winner.next_hop == "1.1.1.2"


def test_bgp_best_path_tiebreak_by_router_id() -> None:
    routes = [
        BgpRoute("10/8", "a", local_pref=100, as_path_length=2, med=0, igp_cost=10, router_id="9.9"),
        BgpRoute("10/8", "b", local_pref=100, as_path_length=2, med=0, igp_cost=10, router_id="1.1"),
    ]
    winner = bgp_best_path(routes)
    assert winner is not None
    assert winner.router_id == "1.1"


def test_tilfa_precomputes_backup() -> None:
    g = _diamond()
    backup = precompute_tilfa(g, "A", "D")
    assert backup is not None
    # If primary's first hop is B, backup should go via C (or vice versa).
    assert backup.primary_first_hop in ("B", "C")
    assert backup.backup_node_seq[0] == "A"
    assert backup.backup_node_seq[-1] == "D"


def test_microloop_window_returns_affected_links() -> None:
    g = _asymmetric_diamond()
    win = estimate_microloop(g, "A", "D", failed_link_ids=("AB",))
    assert win.loop_window_ms > 0
    # Pre-failure used only AB+BD; post-failure picks up AC+CD which are new.
    assert "AC" in win.affected_link_ids
    assert "CD" in win.affected_link_ids
