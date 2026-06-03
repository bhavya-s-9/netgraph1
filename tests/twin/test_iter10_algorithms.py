"""Iter 10 algorithm unit tests — hand-built fixtures, no live Neo4j.

Verifies the headline NetoAI correctness rules:

  1. Sellable-bandwidth solver: when two paths share a 10 Gbps
     bottleneck link, the sellable verdict is **10 Gbps, not 20** —
     the famous demo case.
  2. Yen's k-shortest: returns paths in ascending weight order with
     a full per-segment metric rollup.
  3. Overlap detector: dedupes canonical-edge identity across path
     traversal direction.
  4. Reliability projection: worst-case = lowest path's
     product-of-link-availabilities.
  5. Upgrade roadmap: ranks bottleneck > low_reliability >
     high_utilization with 1-indexed priority.
  6. Expected failover: SR-protected < IGP LFA < BGP plain.
  7. Service-class impact rules surface RFC citations.

Each test injects a NetworkX graph directly into the graph_loader cache
so no Postgres / Neo4j fixture is needed. Fast-lane parallel-safe.
"""

from __future__ import annotations

import time

import networkx as nx
import pytest

from src.common.config import settings
from src.twin.algorithms import (
    expected_failover_seconds,
    impact_for,
    overlap_graph,
    reliability_projection,
    sellable_bandwidth,
    upgrade_roadmap,
    yens_k_shortest,
)
from src.twin.algorithms import graph_loader
from src.twin.algorithms.types import Path, Segment


@pytest.fixture(autouse=True)
def _reset_cache():
    graph_loader.reset_cache()
    yield
    graph_loader.reset_cache()


def _inject(graph: nx.Graph) -> None:
    """Stuff the graph into the per-tenant cache so algorithms see it."""
    graph_loader._CACHE[settings.default_tenant_id] = graph_loader._CacheEntry(
        graph=graph,
        expires_at=time.time() + 300.0,
        tenant_id=settings.default_tenant_id,
    )


def _add_node(g: nx.Graph, host: str, region: str = "EU", site: str = "PAR") -> None:
    g.add_node(
        host, hostname=host, role="P", site=site, region=region, oper_status="UP",
    )


def _add_edge(
    g: nx.Graph, a: str, b: str, *,
    bandwidth_gbps: float = 100.0,
    isis_metric: int = 100,
    latency_ms: float | None = 1.0,
    reliability_3m_pct: float | None = 99.99,
    utilization_pct: float = 10.0,
    link_type: str = "backbone",
    sr_policy_id: str | None = None,
    flex_algo_id: int = 128,
) -> None:
    g.add_edge(
        a, b,
        link_type=link_type,
        bandwidth_gbps=bandwidth_gbps,
        isis_metric=isis_metric,
        ospf_cost=isis_metric,
        latency_ms=latency_ms,
        oper_status="UP",
        utilization_pct=utilization_pct,
        reliability_3m_pct=reliability_3m_pct,
        sr_policy_id=sr_policy_id,
        flex_algo_id=flex_algo_id,
    )


# ===========================================================================
# B2 — sellable_bandwidth correctness: shared bottleneck caps at edge BW.
# ===========================================================================


@pytest.mark.fast
async def test_sellable_bw_overlap_caps_at_10gbps() -> None:
    """The NetoAI demo case: two paths SRC→MID→DST and SRC→ALT→MID→DST
    both traverse the MID↔DST edge at 10 Gbps. Sum-of-bottlenecks
    would say 20 Gbps; the honest answer is 10."""
    g = nx.Graph()
    _add_node(g, "SRC")
    _add_node(g, "MID")
    _add_node(g, "ALT")
    _add_node(g, "DST")
    # Two routes into MID with plenty of capacity.
    _add_edge(g, "SRC", "MID", bandwidth_gbps=100.0, isis_metric=10)
    _add_edge(g, "SRC", "ALT", bandwidth_gbps=100.0, isis_metric=10)
    _add_edge(g, "ALT", "MID", bandwidth_gbps=100.0, isis_metric=10)
    # The shared bottleneck — MID→DST at 10 Gbps.
    _add_edge(g, "MID", "DST", bandwidth_gbps=10.0, isis_metric=10)
    _inject(g)

    verdict = await sellable_bandwidth(
        "SRC", "DST", redundancy="k=2",
    )
    assert verdict.sellable_gbps == 10.0
    assert verdict.bottleneck_link is not None
    assert {verdict.bottleneck_link[0], verdict.bottleneck_link[1]} == {"MID", "DST"}
    assert "share" in (verdict.overlap_warning or "").lower()


@pytest.mark.fast
async def test_sellable_bw_disjoint_paths_sum_bottlenecks() -> None:
    """When two paths are fully disjoint, the sellable BW is the sum
    of per-path bottlenecks."""
    g = nx.Graph()
    for host in ("SRC", "A", "B", "DST"):
        _add_node(g, host)
    _add_edge(g, "SRC", "A", bandwidth_gbps=10.0)
    _add_edge(g, "A", "DST", bandwidth_gbps=10.0)
    _add_edge(g, "SRC", "B", bandwidth_gbps=40.0)
    _add_edge(g, "B", "DST", bandwidth_gbps=40.0)
    _inject(g)

    verdict = await sellable_bandwidth(
        "SRC", "DST", redundancy="k=2",
    )
    # Path 1: SRC→A→DST bottleneck 10. Path 2: SRC→B→DST bottleneck 40.
    # Disjoint sum = 50.
    assert verdict.sellable_gbps == 50.0
    assert verdict.bottleneck_link is None


@pytest.mark.fast
async def test_sellable_bw_no_path() -> None:
    g = nx.Graph()
    _add_node(g, "A")
    _add_node(g, "ISOLATED")  # disconnected
    _inject(g)
    verdict = await sellable_bandwidth("A", "ISOLATED")
    assert verdict.sellable_gbps == 0.0
    assert "No path" in verdict.explanation


@pytest.mark.fast
async def test_sellable_bw_filters_by_reliability() -> None:
    g = nx.Graph()
    for host in ("SRC", "A", "B", "DST"):
        _add_node(g, host)
    # Path 1: high reliability.
    _add_edge(g, "SRC", "A", reliability_3m_pct=99.99)
    _add_edge(g, "A", "DST", reliability_3m_pct=99.99)
    # Path 2: lower reliability.
    _add_edge(g, "SRC", "B", reliability_3m_pct=98.0)
    _add_edge(g, "B", "DST", reliability_3m_pct=98.0)
    _inject(g)

    verdict = await sellable_bandwidth(
        "SRC", "DST", redundancy="none", min_reliability_pct=99.9,
    )
    # Only the high-reliability path survives.
    assert len(verdict.paths) == 1
    assert verdict.paths[0].reliability_3m_pct is not None
    assert verdict.paths[0].reliability_3m_pct >= 99.9


# ===========================================================================
# B1 — Yen's k-shortest with per-segment metric rollup.
# ===========================================================================


@pytest.mark.fast
async def test_yens_returns_paths_in_ascending_weight_order() -> None:
    g = nx.Graph()
    for host in ("A", "B", "C", "D", "E"):
        _add_node(g, host)
    # Direct: A→B isis_metric=10
    _add_edge(g, "A", "B", isis_metric=10, latency_ms=2.0)
    # Detour 1: A→C→B isis_metric=20+15=35
    _add_edge(g, "A", "C", isis_metric=20, latency_ms=3.0)
    _add_edge(g, "C", "B", isis_metric=15, latency_ms=2.0)
    # Detour 2: A→D→E→B isis_metric=20+25+10=55
    _add_edge(g, "A", "D", isis_metric=20, latency_ms=3.0)
    _add_edge(g, "D", "E", isis_metric=25, latency_ms=4.0)
    _add_edge(g, "E", "B", isis_metric=10, latency_ms=2.0)
    _inject(g)

    paths = await yens_k_shortest("A", "B", k=3)
    assert len(paths) == 3
    assert paths[0].isis_metric_sum == 10
    assert paths[1].isis_metric_sum == 35
    assert paths[2].isis_metric_sum == 55
    # Per-segment rollup populated.
    assert paths[0].latency_ms_total == 2.0
    assert paths[1].latency_ms_total == 5.0  # 3 + 2
    assert paths[0].hop_count == 1
    assert paths[1].hop_count == 2


@pytest.mark.fast
async def test_yens_max_latency_constraint() -> None:
    """B5 — latency-bounded path queries."""
    g = nx.Graph()
    for host in ("A", "B", "C"):
        _add_node(g, host)
    _add_edge(g, "A", "B", latency_ms=2.0, isis_metric=10)
    _add_edge(g, "A", "C", latency_ms=50.0, isis_metric=10)
    _add_edge(g, "C", "B", latency_ms=50.0, isis_metric=10)
    _inject(g)

    paths = await yens_k_shortest("A", "B", k=5, max_latency_ms=10.0)
    # Only the direct A-B path satisfies; the A-C-B path is 100ms.
    assert len(paths) == 1
    assert paths[0].nodes == ("A", "B")


@pytest.mark.fast
async def test_yens_empty_on_disconnected() -> None:
    g = nx.Graph()
    _add_node(g, "A")
    _add_node(g, "B")  # no edge
    _inject(g)
    paths = await yens_k_shortest("A", "B")
    assert paths == []


# ===========================================================================
# B3 — overlap detection.
# ===========================================================================


def _seg(a: str, b: str, *, bw: float = 100.0) -> Segment:
    return Segment(
        a=a, b=b, link_type="backbone",
        bandwidth_gbps=bw, isis_metric=10, latency_ms=1.0,
    )


@pytest.mark.fast
def test_overlap_canonical_edge_dedup() -> None:
    """An edge (X,Y) traversed in opposite directions by two paths
    counts as the SAME shared edge."""
    p1 = Path(
        nodes=("A", "X", "Y", "B"),
        segments=(_seg("A", "X"), _seg("X", "Y"), _seg("Y", "B")),
    )
    p2 = Path(
        nodes=("A", "Y", "X", "B"),
        segments=(_seg("A", "Y"), _seg("Y", "X"), _seg("X", "B")),
    )
    report = overlap_graph([p1, p2])
    # (X,Y) and (Y,X) collide → single shared edge.
    assert ("X", "Y") in report.shared_edges or ("Y", "X") not in report.shared_edges
    assert report.max_overlap == 2


@pytest.mark.fast
def test_overlap_bottleneck_overlapping_flag() -> None:
    """When the lowest-BW edge is shared by 2+ paths, flag triggers."""
    bottleneck = _seg("M", "D", bw=10.0)
    p1 = Path(
        nodes=("S", "M", "D"),
        segments=(_seg("S", "M", bw=100.0), bottleneck),
    )
    p2 = Path(
        nodes=("S", "A", "M", "D"),
        segments=(_seg("S", "A", bw=100.0), _seg("A", "M", bw=100.0), bottleneck),
    )
    report = overlap_graph([p1, p2])
    assert report.bottleneck_overlapping is True


@pytest.mark.fast
def test_overlap_disjoint_paths_no_shared_edges() -> None:
    p1 = Path(nodes=("A", "B"), segments=(_seg("A", "B"),))
    p2 = Path(nodes=("C", "D"), segments=(_seg("C", "D"),))
    report = overlap_graph([p1, p2])
    assert report.shared_edges == {}
    assert report.max_overlap == 1
    assert report.bottleneck_overlapping is False


# ===========================================================================
# B8 — reliability projection.
# ===========================================================================


@pytest.mark.fast
def test_reliability_worst_case_is_lowest_path() -> None:
    p_high = Path(
        nodes=("A", "B"),
        segments=(Segment(
            a="A", b="B", link_type="backbone", bandwidth_gbps=100.0,
            isis_metric=10, latency_ms=1.0, reliability_3m_pct=99.99,
        ),),
    )
    p_low = Path(
        nodes=("A", "C"),
        segments=(Segment(
            a="A", b="C", link_type="backbone", bandwidth_gbps=100.0,
            isis_metric=10, latency_ms=1.0, reliability_3m_pct=95.0,
        ),),
    )
    report = reliability_projection([p_high, p_low])
    assert report.worst_case_pct == 95.0
    assert report.mean_pct == pytest.approx((99.99 + 95.0) / 2, rel=1e-3)
    assert "independent" in report.assumption.lower()


@pytest.mark.fast
def test_reliability_missing_data_treated_as_zero() -> None:
    p = Path(
        nodes=("A", "B"),
        segments=(Segment(
            a="A", b="B", link_type="backbone", bandwidth_gbps=100.0,
            isis_metric=10, latency_ms=1.0, reliability_3m_pct=None,
        ),),
    )
    report = reliability_projection([p])
    assert report.worst_case_pct == 0.0


# ===========================================================================
# B10 — upgrade roadmap.
# ===========================================================================


@pytest.mark.fast
async def test_upgrade_roadmap_ranks_bottleneck_first() -> None:
    g = nx.Graph()
    # Two regions so we get an inter-region backbone.
    g.add_node("PAR-P-01", hostname="PAR-P-01", role="P", site="PAR",
               region="EU-WEST", oper_status="UP")
    g.add_node("FRA-P-01", hostname="FRA-P-01", role="P", site="FRA",
               region="EU-EAST", oper_status="UP")
    g.add_node("LON-P-01", hostname="LON-P-01", role="P", site="LON",
               region="EU-WEST", oper_status="UP")
    # Bottleneck — inter-region backbone, low BW, high util.
    _add_edge(g, "PAR-P-01", "FRA-P-01",
              bandwidth_gbps=10.0, utilization_pct=80.0,
              reliability_3m_pct=99.99, link_type="backbone")
    # Healthy — intra-region, lots of headroom.
    _add_edge(g, "PAR-P-01", "LON-P-01",
              bandwidth_gbps=100.0, utilization_pct=10.0,
              reliability_3m_pct=99.999, link_type="backbone")
    _inject(g)

    entries = await upgrade_roadmap(top_n=10)
    assert entries, "expected at least one roadmap entry"
    # Bottleneck must rank above healthy.
    top = entries[0]
    assert {top.a, top.b} == {"PAR-P-01", "FRA-P-01"}
    assert top.reason == "bottleneck"
    assert top.priority == 1
    # Target bandwidth = next tier up.
    assert top.target_bandwidth_gbps > top.current_bandwidth_gbps


@pytest.mark.fast
async def test_upgrade_roadmap_filters_by_region() -> None:
    g = nx.Graph()
    g.add_node("X", hostname="X", role="P", site="X", region="EU", oper_status="UP")
    g.add_node("Y", hostname="Y", role="P", site="Y", region="US", oper_status="UP")
    _add_edge(g, "X", "Y", utilization_pct=90.0, reliability_3m_pct=99.0)
    _inject(g)

    eu_only = await upgrade_roadmap(region="EU")
    us_only = await upgrade_roadmap(region="US")
    apac_only = await upgrade_roadmap(region="APAC")
    assert len(eu_only) >= 1
    assert len(us_only) >= 1
    assert apac_only == []


# ===========================================================================
# A8 — expected_failover_seconds.
# ===========================================================================


@pytest.mark.fast
def test_failover_sr_protected_under_50ms() -> None:
    sr_seg = Segment(
        a="A", b="B", link_type="backbone", bandwidth_gbps=100.0,
        isis_metric=10, latency_ms=1.0, sr_policy_id="srp-001",
    )
    path = Path(nodes=("A", "B"), segments=(sr_seg,))
    assert expected_failover_seconds(path) <= 0.05


@pytest.mark.fast
def test_failover_igp_lfa_around_300ms() -> None:
    igp_seg = Segment(
        a="A", b="B", link_type="backbone", bandwidth_gbps=100.0,
        isis_metric=10, latency_ms=1.0,
    )
    path = Path(nodes=("A", "B"), segments=(igp_seg,))
    fo = expected_failover_seconds(path)
    assert 0.05 < fo <= 0.5


@pytest.mark.fast
def test_failover_mixed_falls_back_to_bgp() -> None:
    sdwan_seg = Segment(
        a="A", b="B", link_type="sdwan_overlay", bandwidth_gbps=1.0,
        isis_metric=100, latency_ms=20.0,
    )
    path = Path(nodes=("A", "B"), segments=(sdwan_seg,))
    fo = expected_failover_seconds(path)
    assert fo >= 1.0


# ===========================================================================
# B6 — service-class impact rules.
# ===========================================================================


@pytest.mark.fast
def test_5g_backhaul_does_not_tolerate_failover() -> None:
    rule = impact_for("5G_BACKHAUL")
    assert rule.tolerates_failover is False
    assert rule.failover_budget_seconds <= 1.0
    assert "3GPP" in rule.rationale


@pytest.mark.fast
def test_iot_telemetry_tolerates_long_failover() -> None:
    rule = impact_for("IOT_TELEMETRY")
    assert rule.tolerates_failover is True
    assert rule.failover_budget_seconds >= 30.0


@pytest.mark.fast
def test_unknown_class_raises() -> None:
    with pytest.raises(KeyError):
        impact_for("NOT_A_REAL_CLASS")


# ===========================================================================
# Path dataclass — rollup properties.
# ===========================================================================


@pytest.mark.fast
def test_path_rollups_handle_none_latency() -> None:
    seg_with_lat = Segment(
        a="A", b="B", link_type="backbone", bandwidth_gbps=10.0,
        isis_metric=10, latency_ms=1.0,
    )
    seg_no_lat = Segment(
        a="B", b="C", link_type="backbone", bandwidth_gbps=10.0,
        isis_metric=10, latency_ms=None,
    )
    path = Path(nodes=("A", "B", "C"), segments=(seg_with_lat, seg_no_lat))
    # Latency total None when any segment lacks it.
    assert path.latency_ms_total is None
    # Bottleneck still computable.
    assert path.bottleneck_bw_gbps == 10.0
    assert path.isis_metric_sum == 20
    assert path.hop_count == 2
