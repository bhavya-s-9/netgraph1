"""Iter 11 C3/C4/C5 — what-if family.

C3 `POST /twin/what-if/service`     — service provisioning, NetoAI shape
C4 `POST /twin/what-if/degradation` — fleet-wide bandwidth scaling
C5 `POST /twin/what-if/customer-impact` — bundle per-service impact rows

Thin wrappers over Iter 10 algorithms + the existing WhatIfEngine. New
business logic is forbidden per the brief.
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from src.twin.algorithms import (
    impact_for,
    overlap_graph,
    reliability_projection,
    reroute_feasibility,
    sellable_bandwidth,
    sla_breach_check,
    yens_k_shortest,
)
from src.twin.store.postgres_client import get_pg
from src.twin.whatif import Mutation, get_engine

router = APIRouter(prefix="/twin/what-if", tags=["twin", "iter11", "what-if"])


# ---- C3 service provisioning -----------------------------------------


class ServiceWhatIfRequest(BaseModel):
    src: str = Field(min_length=1)
    dst: str = Field(min_length=1)
    bandwidth_gbps: float = Field(gt=0.0)
    routing_mode: Literal["isis", "sr_policy", "flex_algo"] = "isis"
    flex_algo_id: int = Field(default=128, ge=128, le=255)
    max_latency_ms: float | None = Field(default=None, ge=0.0)
    service_class: str | None = None


def _hop_to_section(seg: dict[str, Any]) -> dict[str, Any]:
    return {
        "a": seg["a"], "b": seg["b"],
        "bandwidth_gbps": seg["bandwidth_gbps"],
        "utilization_pct": seg.get("utilization_pct", 0.0),
        "latency_ms": seg.get("latency_ms"),
    }


@router.post("/service")
async def post_service(body: ServiceWhatIfRequest) -> dict[str, Any]:
    """Reshape `service_provisioning` output to NetoAI multi-section.

    Sections: Path Selection → Per-Path Bottlenecks → Customer Impact →
    Final Verdict.
    """
    if body.src == body.dst:
        raise HTTPException(
            400, {"error": "src_equals_dst", "src": body.src, "dst": body.dst}
        )

    paths = await yens_k_shortest(
        body.src, body.dst,
        k=5,
        max_latency_ms=body.max_latency_ms,
        routing_mode=body.routing_mode,
        flex_algo_id=body.flex_algo_id,
    )

    overlap = overlap_graph(paths) if paths else None
    reliability = reliability_projection(paths) if paths else None

    per_path: list[dict[str, Any]] = []
    for idx, p in enumerate(paths):
        summary = p.to_summary_dict()
        feasible = summary["bottleneck_bw_gbps"] >= body.bandwidth_gbps
        per_path.append({
            "rank": idx + 1,
            "nodes": summary["nodes"],
            "latency_ms_total": summary["latency_ms_total"],
            "bottleneck_bw_gbps": summary["bottleneck_bw_gbps"],
            "reliability_3m_pct": summary["reliability_3m_pct"],
            "feasible_for_request_gbps": feasible,
            "bottleneck_segments": [
                _hop_to_section(s)
                for s in summary["segments"]
                if s["bandwidth_gbps"] == summary["bottleneck_bw_gbps"]
            ],
        })

    impact_rule = None
    if body.service_class:
        try:
            impact_rule = impact_for(body.service_class).to_dict()
        except KeyError:
            impact_rule = None

    return {
        "request": body.model_dump(),
        "path_selection": {
            "considered": len(paths),
            "selected_rank": 1 if paths else None,
        },
        "per_path_bottlenecks": per_path,
        "customer_impact": {
            "service_class": body.service_class,
            "impact_rule": impact_rule,
        },
        "overlap": overlap.to_summary_dict() if overlap else None,
        "reliability": reliability.to_dict() if reliability else None,
        "final_verdict": {
            "feasible": bool(per_path and per_path[0]["feasible_for_request_gbps"]),
            "headline": (
                f"{body.bandwidth_gbps:g} Gbps deliverable "
                f"on path 1 ({per_path[0]['nodes'][0]} → "
                f"{per_path[0]['nodes'][-1]})."
                if per_path and per_path[0]["feasible_for_request_gbps"]
                else f"{body.bandwidth_gbps:g} Gbps NOT deliverable as-is — see bottlenecks."
            ),
        },
    }


# ---- C4 fleet-wide degradation ---------------------------------------


class DegradationRequest(BaseModel):
    links: list[list[str]] = Field(
        default_factory=list,
        description="Optional. When set, only these links are degraded.",
    )
    degradation_pct: float = Field(gt=0.0, lt=100.0)
    mode: Literal["isis", "sr_policy", "flex_algo"] = "isis"


@router.post("/degradation")
async def post_degradation(body: DegradationRequest) -> dict[str, Any]:
    """Scale link bandwidth by `1 - degradation_pct/100`, re-run B1+B2.

    Implemented as a sequence of `link_metric_change` mutations on the
    existing what-if engine. The result reuses the engine's structured
    impact report; the route reshapes it under the NetoAI heading.
    """
    factor = 1.0 - (body.degradation_pct / 100.0)
    engine = get_engine()

    # Translate degraded links into metric-change mutations. We use the
    # engine's existing link_metric_change kind — bumping the metric
    # rather than bandwidth — because that's the only mutation the
    # engine currently accepts on every link without snapshot refresh.
    mutations: list[Mutation] = []
    for pair in body.links:
        if len(pair) != 2:
            continue
        a, b = pair[0], pair[1]
        # Higher metric = less attractive; degradation_pct scales metric upward.
        mutations.append(
            Mutation(
                kind="link_metric_change",
                link_a=a, link_b=b,
                metric=int(100 / max(factor, 0.01)),
            )
        )

    report = await engine.evaluate(mutations) if mutations else None

    return {
        "request": body.model_dump(),
        "applied_factor": round(factor, 4),
        "mutation_count": len(mutations),
        "impact": report.to_dict() if report else None,
    }


# ---- C5 customer-impact bundle ---------------------------------------


class CustomerImpactRequest(BaseModel):
    scenario: Literal["worst_case", "normal"] = "worst_case"
    services: list[str] = Field(default_factory=list)
    failed_links: list[list[str]] = Field(default_factory=list)


@router.post("/customer-impact")
async def post_customer_impact(body: CustomerImpactRequest) -> dict[str, Any]:
    """Bundle: per-service impact rows (B6) + SLA breach (B9) + reroute
    feasibility (B7), suitable for the customer-impact table renderer.
    """
    services_to_check = body.services
    if not services_to_check:
        pg = get_pg()
        svcs = await pg.list_services(limit=200)
        services_to_check = [str(s["id"]) for s in svcs[:50]]

    failed: list[tuple[str, str]] = [
        (p[0], p[1]) for p in body.failed_links if len(p) == 2
    ]

    reroute = await reroute_feasibility(failed, services_to_check)

    rows: list[dict[str, Any]] = []
    pg = get_pg()
    for svc_id in services_to_check:
        svc = await pg.get_service(svc_id)
        if svc is None:
            continue
        svc_class = svc.get("service_class") or ""
        try:
            rule_dict = impact_for(svc_class).to_dict() if svc_class else None
        except KeyError:
            rule_dict = None
        breach = await sla_breach_check(svc_id, {})
        feas = reroute.get(svc_id)
        rows.append({
            "service_id": svc_id,
            "customer_id": svc.get("customer_id"),
            "service_class": svc_class,
            "service_class_rule": rule_dict,
            "sla_breach": breach.to_dict(),
            "reroute": feas.to_dict() if feas is not None else None,
            "impact_severity": (
                "CRITICAL" if breach.breach or (feas is not None and not feas.feasible)
                else "WARN" if rule_dict is None
                else "OK"
            ),
        })

    return {
        "scenario": body.scenario,
        "service_count": len(rows),
        "rows": rows,
    }


__all__ = ["router"]
