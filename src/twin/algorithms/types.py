"""Algorithm contract types for Iter 10 NetoAI parity work.

These dataclasses are the **contract** between Iter 10 (this module) and
Iter 11 (REST wrappers in `src/twin/routes/iter11_*.py`) + Iter 12
(agent orchestration in `src/agents/`). Side D (Iter 11+12) consumes
this module and must not change the shapes; main chat (Iter 10) owns
the implementations.

Field stability rules:
- Field NAMES are stable. Renames require coordinated edits across all
  three iterations and a doc note in `09-api_reference.md`.
- Field TYPES may widen (str → str | None) without coordination.
- New fields are additive — never reorder, never required-without-default.

Per `docs_netgraph/Neto Ai_Demo/netoai_parity_gaps.md` Layer B and
`netoai_analysis.md` § "Top 5 Paths" + § "Sellable bandwidth".
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

# Re-export the routing mode literal so callers don't have to depend on
# the Neo4j client module directly.
RoutingMode = Literal["isis", "sr_policy", "flex_algo"]


@dataclass(frozen=True, slots=True)
class Segment:
    """One hop along a path. Mirrors a :CONNECTED_TO edge with its full
    runtime metric set so the NetoAI "Top 5 Paths Summary" table can be
    rendered without re-querying."""

    a: str
    b: str
    link_type: str
    bandwidth_gbps: float
    isis_metric: int
    latency_ms: float | None = None
    oper_status: str = "UP"
    utilization_pct: float = 0.0
    reliability_3m_pct: float | None = None
    sr_policy_id: str | None = None
    flex_algo_id: int = 128


@dataclass(frozen=True, slots=True)
class Path:
    """One path between src and dst — node sequence + per-segment metrics
    + rolled-up totals.

    NetoAI demo shape: `Top 5 Paths Summary` table renders one row per
    Path using `nodes`, `hop_count`, `latency_ms_total`,
    `bottleneck_bw_gbps`, `isis_metric_sum`, `reliability_3m_pct`."""

    nodes: tuple[str, ...]
    segments: tuple[Segment, ...]
    routing_mode: RoutingMode = "isis"

    @property
    def hop_count(self) -> int:
        return len(self.nodes) - 1

    @property
    def isis_metric_sum(self) -> int:
        return sum(s.isis_metric for s in self.segments)

    @property
    def latency_ms_total(self) -> float | None:
        if any(s.latency_ms is None for s in self.segments):
            return None
        return round(sum(s.latency_ms or 0.0 for s in self.segments), 3)

    @property
    def bottleneck_bw_gbps(self) -> float:
        if not self.segments:
            return 0.0
        return min(s.bandwidth_gbps for s in self.segments)

    @property
    def reliability_3m_pct(self) -> float | None:
        """Worst-case path availability — product of per-link availability.

        Returns None when any segment lacks reliability data so consumers
        can render "n/a" rather than a misleading 100%."""
        if any(s.reliability_3m_pct is None for s in self.segments):
            return None
        product = 1.0
        for s in self.segments:
            product *= (s.reliability_3m_pct or 0.0) / 100.0
        return round(product * 100.0, 3)

    def to_summary_dict(self) -> dict:
        return {
            "nodes": list(self.nodes),
            "hop_count": self.hop_count,
            "isis_metric_sum": self.isis_metric_sum,
            "latency_ms_total": self.latency_ms_total,
            "bottleneck_bw_gbps": self.bottleneck_bw_gbps,
            "reliability_3m_pct": self.reliability_3m_pct,
            "routing_mode": self.routing_mode,
            "segments": [
                {
                    "a": s.a, "b": s.b, "link_type": s.link_type,
                    "bandwidth_gbps": s.bandwidth_gbps,
                    "isis_metric": s.isis_metric,
                    "latency_ms": s.latency_ms,
                    "oper_status": s.oper_status,
                    "utilization_pct": s.utilization_pct,
                    "reliability_3m_pct": s.reliability_3m_pct,
                    "sr_policy_id": s.sr_policy_id,
                    "flex_algo_id": s.flex_algo_id,
                }
                for s in self.segments
            ],
        }


@dataclass(frozen=True, slots=True)
class OverlapReport:
    """Edge-sharing report across a path set.

    `shared_edges` maps each shared edge to the list of path indices
    using it. `max_overlap` is the max number of paths sharing any
    single edge — when it's > 1 across a bottleneck link, the famous
    "10 Gbps because legs share bottleneck" verdict triggers."""

    paths: tuple[Path, ...]
    shared_edges: dict[tuple[str, str], tuple[int, ...]]
    max_overlap: int
    bottleneck_overlapping: bool

    def to_summary_dict(self) -> dict:
        return {
            "path_count": len(self.paths),
            "shared_edge_count": len(self.shared_edges),
            "max_overlap": self.max_overlap,
            "bottleneck_overlapping": self.bottleneck_overlapping,
            "shared_edges": [
                {"a": a, "b": b, "path_indices": list(idx)}
                for (a, b), idx in self.shared_edges.items()
            ],
        }


@dataclass(frozen=True, slots=True)
class SellableBwVerdict:
    """Output of the sellable-bandwidth solver.

    `sellable_gbps` is the **honest** capacity the operator can sell on
    the (src, dst) pair given the requested redundancy. When N paths
    share a single bottleneck link, the verdict is `bottleneck_bw / 1`
    not `bottleneck_bw × N` — NetoAI demo's signature correctness."""

    src: str
    dst: str
    sellable_gbps: float
    redundancy: str
    paths: tuple[Path, ...]
    bottleneck_link: tuple[str, str] | None
    overlap_warning: str | None
    explanation: str
    min_reliability_pct: float | None = None

    def to_dict(self) -> dict:
        return {
            "src": self.src,
            "dst": self.dst,
            "sellable_gbps": self.sellable_gbps,
            "redundancy": self.redundancy,
            "paths": [p.to_summary_dict() for p in self.paths],
            "bottleneck_link": (
                {"a": self.bottleneck_link[0], "b": self.bottleneck_link[1]}
                if self.bottleneck_link else None
            ),
            "overlap_warning": self.overlap_warning,
            "explanation": self.explanation,
            "min_reliability_pct": self.min_reliability_pct,
        }


@dataclass(frozen=True, slots=True)
class ReliabilityReport:
    """Worst-case + mean availability projection over a path set."""

    worst_case_pct: float
    mean_pct: float
    per_path_pct: tuple[float, ...]
    assumption: str

    def to_dict(self) -> dict:
        return {
            "worst_case_pct": self.worst_case_pct,
            "mean_pct": self.mean_pct,
            "per_path_pct": list(self.per_path_pct),
            "assumption": self.assumption,
        }


@dataclass(frozen=True, slots=True)
class RoadmapEntry:
    """One link the operator should upgrade, ranked by priority.

    `priority` is 1-indexed (1 = most urgent). `reason` is one of:
    "bottleneck" | "low_reliability" | "high_utilization" | "single_path"."""

    a: str
    b: str
    reason: str
    priority: int
    current_bandwidth_gbps: float
    target_bandwidth_gbps: float
    utilization_pct: float
    reliability_3m_pct: float | None
    region: str | None = None
    estimated_cost_eur: float | None = None

    def to_dict(self) -> dict:
        return {
            "a": self.a, "b": self.b,
            "reason": self.reason,
            "priority": self.priority,
            "current_bandwidth_gbps": self.current_bandwidth_gbps,
            "target_bandwidth_gbps": self.target_bandwidth_gbps,
            "utilization_pct": self.utilization_pct,
            "reliability_3m_pct": self.reliability_3m_pct,
            "region": self.region,
            "estimated_cost_eur": self.estimated_cost_eur,
        }


@dataclass(frozen=True, slots=True)
class RerouteFeasibility:
    """Can a service survive a fault by rerouting? Structured output for
    the Customer Ops + Planning agents."""

    feasible: bool
    alt_paths: tuple[Path, ...]
    capacity_ok: bool
    latency_ok: bool
    reliability_ok: bool
    reasons: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict:
        return {
            "feasible": self.feasible,
            "alt_paths": [p.to_summary_dict() for p in self.alt_paths],
            "capacity_ok": self.capacity_ok,
            "latency_ok": self.latency_ok,
            "reliability_ok": self.reliability_ok,
            "reasons": list(self.reasons),
        }


@dataclass(frozen=True, slots=True)
class SlaBreachReport:
    """Does a proposed mutation breach a service's SLA?"""

    service_id: str
    breach: bool
    target_avail_pct: float
    projected_avail_pct: float
    target_latency_ms: float | None
    projected_latency_ms: float | None
    breached_dimensions: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict:
        return {
            "service_id": self.service_id,
            "breach": self.breach,
            "target_avail_pct": self.target_avail_pct,
            "projected_avail_pct": self.projected_avail_pct,
            "target_latency_ms": self.target_latency_ms,
            "projected_latency_ms": self.projected_latency_ms,
            "breached_dimensions": list(self.breached_dimensions),
        }


@dataclass(frozen=True, slots=True)
class ServiceClassImpact:
    """Per-service-class impact rule outcome (Iter 10 B6)."""

    service_class: str
    breach_threshold_latency_ms: float | None
    breach_threshold_loss_pct: float | None
    tolerates_failover: bool
    failover_budget_seconds: float
    rationale: str  # cited to RFC / 3GPP / ITU-T per data/service_classes.yaml

    def to_dict(self) -> dict:
        return {
            "service_class": self.service_class,
            "breach_threshold_latency_ms": self.breach_threshold_latency_ms,
            "breach_threshold_loss_pct": self.breach_threshold_loss_pct,
            "tolerates_failover": self.tolerates_failover,
            "failover_budget_seconds": self.failover_budget_seconds,
            "rationale": self.rationale,
        }


__all__ = [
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
]
