"""Solver service — port 8005.

Read-only callable surface that Phase-3 agents use. Every route returns
`{ result: {...}, proof: {...} }`. No LLM here — pure math.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from fastapi import FastAPI, HTTPException

from src.solver.cpsat import (
    FeasibilityRequest,
    RedistributeRequest,
    solve_feasibility,
    solve_redistribute,
    solve_sellable_bw,
)
from src.solver.disjoint import edge_disjoint_pairs, srlg_disjoint_pairs
from src.solver.filter import constraints_from_dict, subgraph_filter
from src.solver.flow import max_flow, min_cut
from src.solver.graph import topology
from src.solver.impact_rules import (
    Measurement,
    OutageInterval,
    burn_report,
    evaluate,
)
from src.solver.kshortest import (
    Path,
    k_shortest_feasible,
    latency_bounded_k_shortest,
    yen_k_shortest,
)
from src.solver.proof import new as new_proof
from src.solver.protocol_sim import (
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
from src.solver.reliability import project_reliability
from src.solver.upgrade import UpgradeCandidate, solve_upgrade_roadmap

app = FastAPI(title="Netgraph Solver", version="0.1.0")


def _path_to_dict(p: Path) -> dict[str, Any]:
    return {
        "nodes": list(p.nodes),
        "link_ids": [s.link_id for s in p.segments],
        "total_latency_ms": p.total_latency_ms,
        "total_metric": p.total_metric,
        "bottleneck_gbps": p.bottleneck_gbps,
        "srlgs": sorted(p.srlg_union),
        "carriers": sorted({s.carrier_id for s in p.segments if s.carrier_id}),
    }


# ───────────────────────────── 2.1 Graph kernel ────────────────────────────────


@app.get("/solver/paths")
def http_paths(
    src: str,
    dst: str,
    k: int = 5,
    demand_gbps: float = 0.0,
    max_latency_ms: float | None = None,
) -> dict[str, Any]:
    view = topology()
    g = view.graph
    if src not in g or dst not in g:
        raise HTTPException(404, detail="src or dst not in topology")

    with new_proof(
        "solve_paths",
        {
            "src": src, "dst": dst, "k": k,
            "demand_gbps": demand_gbps, "max_latency_ms": max_latency_ms,
        },
    ) as proof:
        proof.topology_hash = view.topology_hash
        if max_latency_ms is not None:
            paths = latency_bounded_k_shortest(
                g, src, dst, k=k, max_latency_ms=max_latency_ms,
            )
            proof.add_explanation(f"latency-bounded k-shortest ≤ {max_latency_ms} ms")
        elif demand_gbps > 0:
            paths = k_shortest_feasible(g, src, dst, k=k, demand_gbps=demand_gbps)
            proof.add_explanation(
                f"k-shortest with min bottleneck ≥ {demand_gbps} Gbps"
            )
        else:
            paths = yen_k_shortest(g, src, dst, k=k)
            proof.add_explanation("plain Yen k-shortest")

        proof.result = {
            "n_paths": len(paths),
            "paths": [_path_to_dict(p) for p in paths],
        }
    return {"result": proof.result, "proof": proof.to_dict()}


@app.get("/solver/diverse-pairs")
def http_diverse_pairs(src: str, dst: str, mode: str = "srlg") -> dict[str, Any]:
    view = topology()
    g = view.graph
    with new_proof(
        "solve_disjoint_pairs", {"src": src, "dst": dst, "mode": mode}
    ) as proof:
        proof.topology_hash = view.topology_hash
        pair = (
            srlg_disjoint_pairs(g, src, dst)
            if mode == "srlg"
            else edge_disjoint_pairs(g, src, dst)
        )
        proof.result = {
            "edge_disjoint": pair.edge_disjoint,
            "srlg_disjoint": pair.srlg_disjoint,
            "shared_srlgs": list(pair.shared_srlgs),
            "primary": _path_to_dict(pair.primary) if pair.primary else None,
            "backup": _path_to_dict(pair.backup) if pair.backup else None,
        }
        if pair.shared_srlgs:
            proof.add_explanation(
                f"path pair shares SRLGs: {', '.join(pair.shared_srlgs)} — "
                "one cable cut or carrier outage takes both"
            )
        elif pair.srlg_disjoint:
            proof.add_explanation("primary and backup share no SRLG")
    return {"result": proof.result, "proof": proof.to_dict()}


@app.get("/solver/flow")
def http_flow(src: str, dst: str) -> dict[str, Any]:
    view = topology()
    g = view.graph
    with new_proof("max_flow", {"src": src, "dst": dst}) as proof:
        proof.topology_hash = view.topology_hash
        value = max_flow(g, src, dst)
        cut = min_cut(g, src, dst)
        proof.result = {
            "max_flow_gbps": value,
            "min_cut_value_gbps": cut.cut_value_gbps,
            "min_cut_edges": [
                {"u": e.u, "v": e.v, "capacity_gbps": e.capacity_gbps}
                for e in cut.edges
            ],
        }
    return {"result": proof.result, "proof": proof.to_dict()}


@app.post("/solver/subgraph-stats")
def http_subgraph(constraints: dict[str, Any]) -> dict[str, Any]:
    view = topology()
    c = constraints_from_dict(constraints)
    h = subgraph_filter(view.graph, c)
    return {
        "nodes": h.number_of_nodes(),
        "edges": h.number_of_edges(),
        "topology_hash": view.topology_hash,
    }


# ───────────────────────────── 2.2 CP-SAT ──────────────────────────────────────


@app.post("/solver/feasibility")
def http_feasibility(payload: dict[str, Any]) -> dict[str, Any]:
    view = topology()
    g = view.graph
    req = FeasibilityRequest(
        src=str(payload["src"]),
        dst=str(payload["dst"]),
        demand_gbps=float(payload["demand_gbps"]),
        service_class=str(payload.get("service_class", "standard")),
        max_latency_ms=payload.get("max_latency_ms"),
        carrier_diverse=bool(payload.get("carrier_diverse", False)),
        srlg_diverse=bool(payload.get("srlg_diverse", False)),
        require_primary_and_backup=bool(payload.get("require_primary_and_backup", False)),
        forbidden_carriers=frozenset(payload.get("forbidden_carriers") or ()),
        tenant_id=str(payload.get("tenant_id", "default")),
    )
    res = solve_feasibility(g, req)
    res.proof.topology_hash = view.topology_hash
    return {
        "result": {
            "feasible": res.feasible,
            "chosen_paths": [_path_to_dict(p) for p in res.chosen_paths],
            "binding_constraints": list(res.binding_constraints),
            "relaxation_suggestions": list(res.relaxation_suggestions),
        },
        "proof": res.proof.to_dict(),
    }


@app.post("/solver/sellable-bw")
def http_sellable_bw(payload: dict[str, Any]) -> dict[str, Any]:
    view = topology()
    g = view.graph
    res = solve_sellable_bw(
        g,
        src=str(payload["src"]),
        dst=str(payload["dst"]),
        service_class=str(payload.get("service_class", "standard")),
        redundancy=str(payload.get("redundancy", "edge_disjoint")),  # type: ignore[arg-type]
        tenant_id=str(payload.get("tenant_id", "default")),
        topology_view=view,
    )
    # Provenance is already stamped inside solve_sellable_bw via
    # _stamp_solver_provenance; no need to re-set topology_hash here.
    return {
        "result": {
            "status": res.status.value,
            "sellable_gbps": res.sellable_gbps,
            "committed_headroom_gbps": res.committed_headroom_gbps,
            "operational_headroom_gbps": res.operational_headroom_gbps,
            "limiting_link_id": res.limiting_link_id,
            "limiting_reason": res.limiting_reason,
            "per_class_sellable": res.per_class_sellable,
            "per_class_status": res.per_class_status,
        },
        "proof": res.proof.to_dict(),
    }


@app.post("/solver/redistribute")
def http_redistribute(payload: dict[str, Any]) -> dict[str, Any]:
    view = topology()
    g = view.graph
    req = RedistributeRequest(
        fixed_demands=tuple(
            (
                str(d["src"]), str(d["dst"]),
                float(d["gbps"]), str(d["service_class"]),
            )
            for d in payload.get("fixed_demands", [])
        ),
        movable_demands=tuple(
            (
                str(d["src"]), str(d["dst"]),
                float(d["gbps"]), str(d["service_class"]),
            )
            for d in payload.get("movable_demands", [])
        ),
        new_demand=(
            (
                str(payload["new_demand"]["src"]),
                str(payload["new_demand"]["dst"]),
                float(payload["new_demand"]["gbps"]),
                str(payload["new_demand"]["service_class"]),
            )
            if payload.get("new_demand")
            else None
        ),
    )
    res = solve_redistribute(g, req)
    res.proof.topology_hash = view.topology_hash
    return {
        "result": {
            "feasible": res.feasible,
            "assignments": [
                {
                    "src": a[0], "dst": a[1], "gbps": a[2],
                    "service_class": a[3], "link_ids": list(a[4]),
                }
                for a in res.assignments
            ],
        },
        "proof": res.proof.to_dict(),
    }


# ───────────────────────────── 2.3 Protocol sim ────────────────────────────────


@app.get("/solver/isis-fib/{source}")
def http_isis_fib(source: str) -> dict[str, Any]:
    view = topology()
    fib = isis_fib(view.graph, source)
    return {
        "source": fib.source,
        "topology_hash": view.topology_hash,
        "n_destinations": len(fib.routes),
        "routes": {
            dst: [
                {
                    "nodes": list(p.nodes),
                    "metric": p.metric,
                    "link_ids": list(p.link_ids),
                }
                for p in paths
            ]
            for dst, paths in list(fib.routes.items())[:200]
        },
    }


@app.post("/solver/isis-simulate")
def http_isis_simulate(payload: dict[str, Any]) -> dict[str, Any]:
    view = topology()
    delta = simulate_isis(
        view.graph,
        str(payload["source"]),
        failed_link_ids=tuple(str(x) for x in payload.get("failed_link_ids", [])),
    )
    return {
        "failed_link_ids": list(delta.failed_link_ids),
        "n_services_rerouted": len(delta.services_rerouted),
        "services_rerouted_sample": [
            {"src": s[0], "dst": s[1], "new_first_hop": s[2]}
            for s in delta.services_rerouted[:50]
        ],
    }


@app.post("/solver/sr-override")
def http_sr_override(payload: dict[str, Any]) -> dict[str, Any]:
    view = topology()
    policy = SrPolicy(
        name=str(payload["name"]),
        src=str(payload["src"]),
        dst=str(payload["dst"]),
        hop_list=tuple(str(h) for h in payload.get("hop_list", [])),
    )
    res = simulate_sr_override(view.graph, policy)
    return asdict(res)


@app.post("/solver/flex-algo")
def http_flex_algo(payload: dict[str, Any]) -> dict[str, Any]:
    view = topology()
    spec = FlexAlgoSpec(
        algo_id=int(payload["algo_id"]),
        metric_attr=str(payload.get("metric_attr", "isis_metric")),  # type: ignore[arg-type]
        excluded_carriers=frozenset(payload.get("excluded_carriers") or ()),
        excluded_cable_systems=frozenset(payload.get("excluded_cable_systems") or ()),
    )
    fib = simulate_flex_algo(view.graph, str(payload["source"]), spec)
    return {
        "algo_id": fib.algo_id,
        "n_destinations": len(fib.routes),
    }


@app.post("/solver/bgp-best-path")
def http_bgp_best_path(payload: dict[str, Any]) -> dict[str, Any]:
    from src.solver.protocol_sim import BgpRoute

    routes = [
        BgpRoute(
            prefix=str(r["prefix"]),
            next_hop=str(r["next_hop"]),
            local_pref=int(r.get("local_pref", 100)),
            as_path_length=int(r.get("as_path_length", 1)),
            med=int(r.get("med", 0)),
            igp_cost=int(r.get("igp_cost", 0)),
            router_id=str(r.get("router_id", "0.0.0.0")),
        )
        for r in payload.get("routes", [])
    ]
    winner = bgp_best_path(routes)
    return {"winner": asdict(winner) if winner else None}


@app.post("/solver/tilfa")
def http_tilfa(payload: dict[str, Any]) -> dict[str, Any]:
    view = topology()
    backup = precompute_tilfa(view.graph, str(payload["source"]), str(payload["dst"]))
    return {"backup": asdict(backup) if backup else None}


@app.post("/solver/microloop")
def http_microloop(payload: dict[str, Any]) -> dict[str, Any]:
    view = topology()
    win = estimate_microloop(
        view.graph,
        str(payload["src"]),
        str(payload["dst"]),
        failed_link_ids=tuple(str(x) for x in payload.get("failed_link_ids", [])),
    )
    return asdict(win)


# ───────────────────────────── 2.4 Rule engine ─────────────────────────────────


@app.post("/solver/impact")
def http_impact(payload: dict[str, Any]) -> dict[str, Any]:
    measurement = Measurement(
        latency_ms=float(payload["latency_ms"]),
        loss_pct=float(payload.get("loss_pct", 0)),
        jitter_ms=float(payload.get("jitter_ms", 0)),
    )
    verdict = evaluate(
        service_class=str(payload["service_class"]),
        measurement=measurement,
        customer_id=payload.get("customer_id"),
    )
    return {
        "severity": verdict.severity,
        "triggering_metrics": list(verdict.triggering_metrics),
        "rider_applied": verdict.rider_applied,
        "explanation": verdict.explanation,
        "thresholds_applied": asdict(verdict.thresholds_applied),
    }


@app.post("/solver/sla-burn")
def http_sla_burn(payload: dict[str, Any]) -> dict[str, Any]:
    from datetime import datetime as _dt

    outages = [
        OutageInterval(
            started_at=_dt.fromisoformat(o["started_at"]),
            ended_at=_dt.fromisoformat(o["ended_at"]) if o.get("ended_at") else None,
        )
        for o in payload.get("outages_this_month", [])
    ]
    report = burn_report(
        str(payload.get("tier", "enterprise")),
        outages,
        avg_outage_per_day_minutes=payload.get("avg_outage_per_day_minutes"),
    )
    return {
        "tier": report.tier,
        "monthly_allowance_minutes": report.monthly_allowance_minutes,
        "consumed_minutes": report.consumed_minutes,
        "remaining_minutes": report.remaining_minutes,
        "consumed_pct": report.consumed_pct,
        "severity": report.severity,
        "forecast_breach_at": (
            report.forecast_breach_at.isoformat() if report.forecast_breach_at else None
        ),
    }


# ───────────────────────────── 2.5 Reliability + upgrade ──────────────────────


@app.get("/solver/reliability/{link_id}")
def http_reliability(link_id: str, horizon_days: int = 90) -> dict[str, Any]:
    view = topology()
    rel = project_reliability(view.graph, link_id, horizon_days=horizon_days)
    if rel is None:
        raise HTTPException(404, detail="link_id not found")
    return asdict(rel)


@app.post("/solver/upgrade-roadmap")
def http_upgrade_roadmap(payload: dict[str, Any]) -> dict[str, Any]:
    candidates = [
        UpgradeCandidate(
            upgrade_id=str(c["upgrade_id"]),
            link_id=str(c["link_id"]),
            description=str(c.get("description", "")),
            capex_eur=float(c["capex_eur"]),
            revenue_protected_mrc_eur=float(c["revenue_protected_mrc_eur"]),
            churn_risk_score=float(c["churn_risk_score"]),
            lead_time_band=str(c.get("lead_time_band", "months_3_6")),  # type: ignore[arg-type]
            reliability_uplift=float(c.get("reliability_uplift", 0.0)),
        )
        for c in payload.get("candidates", [])
    ]
    roadmap = solve_upgrade_roadmap(
        candidates, budget_eur=float(payload["budget_eur"])
    )
    return {
        "chosen_upgrades": [asdict(u) for u in roadmap.chosen_upgrades],
        "rejected_upgrades": [asdict(u) for u in roadmap.rejected_upgrades],
        "total_capex_eur": roadmap.total_capex_eur,
        "total_revenue_protected_eur": roadmap.total_revenue_protected_eur,
        "total_benefit_score": roadmap.total_benefit_score,
        "budget_eur": roadmap.budget_eur,
    }


# ───────────────────────────── stats + health ──────────────────────────────────


@app.get("/solver/stats")
def http_stats() -> dict[str, Any]:
    view = topology()
    return {
        "topology_hash": view.topology_hash,
        "devices": view.captured_devices,
        "links": view.captured_links,
        "srlg_groups": len(view.srlgs),
    }


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "solver"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("src.solver.main:app", host="127.0.0.1", port=8005, reload=False)
