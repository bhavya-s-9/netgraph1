"""Iter 10 path / capacity / impact algorithms.

This package is the contract surface Iter 11 (REST wrappers) and Iter 12
(agent tools) consume. Side D wires these functions into endpoints and
specialist agents; main chat owns the implementations.

Public surface:

  yens_k_shortest                — B1 Yen's k-shortest with metric rollup
  sellable_bandwidth             — B2 sellable-bandwidth solver
  overlap_graph                  — B3 edge-overlap across paths
  reliability_projection         — B8 worst-case + mean availability
  upgrade_roadmap                — B10 prioritised upgrade list
  reroute_feasibility            — B7 can-this-service-survive
  sla_breach_check               — B9 SLA breach evaluation
  expected_failover_seconds      — A8 failover-time estimator
  impact_for / all_impact_rules  — B6 per-service-class impact rules

Dataclass contract (do not change shape without coordinating with
Iter 11+12 chats): see `src/twin/algorithms/types.py`.
"""

from __future__ import annotations

from src.twin.algorithms.failover import (
    FAILOVER_BGP_PIC_SEC,
    FAILOVER_BGP_PLAIN_SEC,
    FAILOVER_IGP_LFA_SEC,
    FAILOVER_SR_TE_TILFA_SEC,
    expected_failover_seconds,
    expected_failover_seconds_for_paths,
)
from src.twin.algorithms.graph_loader import (
    edge_to_segment,
    filter_graph_for_routing_mode,
    load_graph,
    reset_cache,
)
from src.twin.algorithms.k_shortest import yens_k_shortest
from src.twin.algorithms.overlap import overlap_graph
from src.twin.algorithms.reliability import reliability_projection
from src.twin.algorithms.reroute import reroute_feasibility, sla_breach_check
from src.twin.algorithms.sellable_bw import sellable_bandwidth
from src.twin.algorithms.service_class_rules import all_impact_rules, impact_for
from src.twin.algorithms.types import (
    OverlapReport,
    Path,
    ReliabilityReport,
    RerouteFeasibility,
    RoadmapEntry,
    RoutingMode,
    Segment,
    SellableBwVerdict,
    ServiceClassImpact,
    SlaBreachReport,
)
from src.twin.algorithms.upgrade_roadmap import upgrade_roadmap

__all__ = [
    # Types
    "OverlapReport",
    "Path",
    "ReliabilityReport",
    "RerouteFeasibility",
    "RoadmapEntry",
    "RoutingMode",
    "Segment",
    "SellableBwVerdict",
    "ServiceClassImpact",
    "SlaBreachReport",
    # Algorithm functions
    "all_impact_rules",
    "expected_failover_seconds",
    "expected_failover_seconds_for_paths",
    "impact_for",
    "overlap_graph",
    "reliability_projection",
    "reroute_feasibility",
    "sellable_bandwidth",
    "sla_breach_check",
    "upgrade_roadmap",
    "yens_k_shortest",
    # Internals consumers may need
    "edge_to_segment",
    "filter_graph_for_routing_mode",
    "load_graph",
    "reset_cache",
    # Failover constants
    "FAILOVER_BGP_PIC_SEC",
    "FAILOVER_BGP_PLAIN_SEC",
    "FAILOVER_IGP_LFA_SEC",
    "FAILOVER_SR_TE_TILFA_SEC",
]
