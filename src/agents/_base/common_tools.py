"""Shared tool builders — wrap solver + twin store calls in `Tool` adapters.

Every specialist agent registers a subset of these. In v2 these call Python
in-process; in v3 the handlers become httpx calls to the solver/twin
services and the Tool schema (what the LLM sees) is unchanged.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from src.agents._base.tools import Tool


def _resolve_endpoint_for_paths(g: Any, name: str) -> str:
    """Translate POP codes (`PAR`, `FRA`) to real graph node hostnames
    (`PAR-PE_VPN-01`). The graph carries hostnames; the LLM speaks in
    POP codes. Without this every solver.paths / solver.feasibility call
    bottoms out as `no_candidate_path`."""
    if g.has_node(name):
        return name
    prefix = f"{name}-PE_"
    for n in g.nodes():
        if str(n).startswith(prefix):
            return str(n)
    prefix = f"{name}-"
    for n in g.nodes():
        if str(n).startswith(prefix):
            return str(n)
    return name  # let downstream surface the unknown-node error


# ───────────────────────────── solver tools ────────────────────────────────────


def solver_paths_tool() -> Tool:
    """Audit #12: emit a Proof alongside the result so the agent's proof_chain
    captures the path-finding step."""
    from src.solver.graph import topology
    from src.solver.kshortest import (
        k_shortest_feasible,
        latency_bounded_k_shortest,
        yen_k_shortest,
    )
    from src.solver.proof import new as new_proof

    def handler(args: dict[str, Any]) -> dict[str, Any]:
        view = topology()
        g = view.graph
        src = _resolve_endpoint_for_paths(g, str(args["src"]))
        dst = _resolve_endpoint_for_paths(g, str(args["dst"]))
        k = int(args.get("k", 5))
        demand = float(args.get("demand_gbps", 0))
        max_lat = args.get("max_latency_ms")
        with new_proof(
            "solver.paths",
            {"src": src, "dst": dst, "k": k,
             "demand_gbps": demand, "max_latency_ms": max_lat},
        ) as proof:
            proof.topology_hash = view.topology_hash
            if max_lat is not None:
                paths = latency_bounded_k_shortest(
                    g, src, dst, k=k,
                    max_latency_ms=float(max_lat),
                    min_capacity_gbps=demand,
                )
                proof.add_explanation(
                    f"latency-bounded k-shortest <= {max_lat} ms, "
                    f"min capacity {demand} Gbps"
                )
            elif demand > 0:
                paths = k_shortest_feasible(g, src, dst, k=k, demand_gbps=demand)
                proof.add_explanation(f"k-shortest with min bottleneck >= {demand} Gbps")
            else:
                paths = yen_k_shortest(g, src, dst, k=k)
                proof.add_explanation("plain Yen k-shortest")
            # 2026-08-10: drop commercially-implausible paths. Yen's algorithm
            # dutifully returns the k-shortest by ISIS metric, including
            # "PAR → LYS → MAR → JNB → MAD" (Paris to Madrid via Johannesburg)
            # or "MAR → LYS → MAR → SIN" (loops back through the source POP).
            # Two filters:
            #   (a) drop paths that revisit any POP already on the path
            #       — a real production route never doubles back.
            #   (b) drop paths whose latency is >2x the shortest — nonsense
            #       "backup via another continent" candidates.
            def _pop_of(host: str) -> str:
                return str(host).split("-", 1)[0].upper() if host else ""
            realistic: list[Any] = []
            for p in paths:
                pops = [_pop_of(n) for n in p.nodes if n]
                if len(pops) != len(set(pops)):
                    continue  # loops back through a POP — drop
                realistic.append(p)
            if realistic:
                shortest_lat = min(p.total_latency_ms for p in realistic)
                if shortest_lat > 0:
                    realistic = [
                        p for p in realistic
                        if p.total_latency_ms <= max(shortest_lat * 2.0, shortest_lat + 5.0)
                    ]
            n_filtered = len(paths) - len(realistic)
            if n_filtered:
                proof.add_explanation(
                    f"dropped {n_filtered} pathological path(s) "
                    "(POP loop-back or >2x shortest latency)"
                )
            paths = realistic
            proof.result = {"n_paths": len(paths)}
        return {
            "src": src, "dst": dst, "k_requested": k,
            "n_paths": len(paths),
            "paths": [
                {
                    "nodes": list(p.nodes),
                    "link_ids": [s.link_id for s in p.segments],
                    "total_latency_ms": p.total_latency_ms,
                    "bottleneck_gbps": p.bottleneck_gbps,
                    "total_metric": p.total_metric,
                    "carriers": sorted(
                        {s.carrier_id for s in p.segments if s.carrier_id}
                    ),
                    "srlgs": sorted(p.srlg_union),
                }
                for p in paths
            ],
            "topology_hash": view.topology_hash,
            "proof": proof.to_dict(),
        }

    return Tool(
        name="solver.paths",
        description=(
            "k-shortest paths between two POPs/devices with optional "
            "demand_gbps and max_latency_ms bounds. Returns ranked paths."
        ),
        parameters_schema={
            "type": "object",
            "properties": {
                "src": {"type": "string"},
                "dst": {"type": "string"},
                "k": {"type": "integer", "default": 5},
                "demand_gbps": {"type": "number", "default": 0},
                "max_latency_ms": {"type": ["number", "null"]},
            },
            "required": ["src", "dst"],
        },
        handler=handler,
    )


def solver_diverse_pairs_tool() -> Tool:
    from src.solver.disjoint import edge_disjoint_pairs, srlg_disjoint_pairs
    from src.solver.graph import topology

    def handler(args: dict[str, Any]) -> dict[str, Any]:
        view = topology()
        mode = str(args.get("mode", "srlg"))
        if mode == "edge":
            pair = edge_disjoint_pairs(view.graph, str(args["src"]), str(args["dst"]))
        else:
            pair = srlg_disjoint_pairs(view.graph, str(args["src"]), str(args["dst"]))
        return {
            "mode": mode,
            "edge_disjoint": pair.edge_disjoint,
            "srlg_disjoint": pair.srlg_disjoint,
            "shared_srlgs": list(pair.shared_srlgs),
            "primary_node_count": (len(pair.primary.nodes) if pair.primary else 0),
            "backup_node_count": (len(pair.backup.nodes) if pair.backup else 0),
            "primary_bottleneck_gbps": (
                pair.primary.bottleneck_gbps if pair.primary else 0
            ),
            "backup_bottleneck_gbps": (
                pair.backup.bottleneck_gbps if pair.backup else 0
            ),
        }

    return Tool(
        name="solver.diverse_pairs",
        description="Find a primary+backup path pair (edge-disjoint or SRLG-disjoint).",
        parameters_schema={
            "type": "object",
            "properties": {
                "src": {"type": "string"},
                "dst": {"type": "string"},
                "mode": {"type": "string", "enum": ["edge", "srlg"], "default": "srlg"},
            },
            "required": ["src", "dst"],
        },
        handler=handler,
    )


def solver_feasibility_tool() -> Tool:
    """Audit #2 + #3 + #16: feasibility uses the SAME global CapacityBook as
    sellable-bw, so previously-sold demand is visible and the tenant_id on
    the request is keyed against persistent state.

    POP-to-PE resolution: the graph has hostnames (PAR-PE_VPN-01), not
    POP codes (PAR). When the LLM passes a POP code we resolve it to a
    representative PE device at that POP before handing to the solver --
    otherwise CP-SAT returns `no_candidate_path` because the names don't
    exist as graph nodes.
    """
    from src.solver.capacity_book import book as default_book
    from src.solver.cpsat import FeasibilityRequest, solve_feasibility
    from src.solver.graph import topology

    def handler(args: dict[str, Any]) -> dict[str, Any]:
        view = topology()
        g = view.graph
        src_resolved = _resolve_endpoint_for_paths(g, str(args["src"]))
        dst_resolved = _resolve_endpoint_for_paths(g, str(args["dst"]))
        req = FeasibilityRequest(
            src=src_resolved,
            dst=dst_resolved,
            demand_gbps=float(args["demand_gbps"]),
            service_class=str(args.get("service_class", "standard")),
            max_latency_ms=args.get("max_latency_ms"),
            carrier_diverse=bool(args.get("carrier_diverse", False)),
            srlg_diverse=bool(args.get("srlg_diverse", False)),
            require_primary_and_backup=bool(args.get("require_primary_and_backup", False)),
            forbidden_carriers=frozenset(args.get("forbidden_carriers") or ()),
            tenant_id=str(args.get("tenant_id", "default")),
        )
        res = solve_feasibility(g, req, cap_book=default_book())
        # 2026-08-10: attach human-readable explanations for the raw
        # binding_constraints so the Feasibility agent can render a
        # "What can unblock this" section instead of dumping
        # `link_capacity_class:BOM-CE-03--...--02569:standard` at the operator.
        from src.solver.explain import explain_all
        explanations = explain_all(
            list(res.binding_constraints),
            service_class_hint=req.service_class,
        )
        # 2026-08-21: for HOLD verdicts, run targeted re-solves to VERIFY which
        # unblock options actually flip feasibility on this specific corridor.
        # The generic explainer text is preserved; the verified list carries
        # real numbers (Gbps freed, latency added, path chosen). See
        # src/solver/unblock.py for the option catalogue.
        verified_options: list[dict[str, Any]] = []
        if not res.feasible and res.binding_constraints:
            from src.solver.unblock import verify_unblock_options
            verified = verify_unblock_options(g, req, list(res.binding_constraints))
            verified_options = [o.to_dict() for o in verified]
        return {
            "feasible": res.feasible,
            "src_resolved": src_resolved,
            "dst_resolved": dst_resolved,
            "n_chosen_paths": len(res.chosen_paths),
            "chosen_link_ids": [
                [s.link_id for s in p.segments] for p in res.chosen_paths
            ],
            "chosen_bottleneck_gbps": [
                p.bottleneck_gbps for p in res.chosen_paths
            ],
            "binding_constraints": list(res.binding_constraints),
            "binding_constraints_explained": [e.to_dict() for e in explanations],
            "unblock_options_verified": verified_options,
            "relaxation_suggestions": list(res.relaxation_suggestions),
            "proof": res.proof.to_dict(),
        }

    return Tool(
        name="solver.feasibility",
        description=(
            "CP-SAT feasibility check: can `demand_gbps` be carried on the "
            "given service_class with optional latency / diversity constraints?"
        ),
        parameters_schema={
            "type": "object",
            "properties": {
                "src": {"type": "string"},
                "dst": {"type": "string"},
                "demand_gbps": {"type": "number"},
                "service_class": {"type": "string", "default": "standard"},
                "max_latency_ms": {"type": ["number", "null"]},
                "carrier_diverse": {"type": "boolean", "default": False},
                "srlg_diverse": {"type": "boolean", "default": False},
                "require_primary_and_backup": {"type": "boolean", "default": False},
                "forbidden_carriers": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["src", "dst", "demand_gbps"],
        },
        handler=handler,
    )


def solver_sellable_bw_tool() -> Tool:
    from src.solver.cpsat import solve_sellable_bw
    from src.solver.graph import topology

    def handler(args: dict[str, Any]) -> dict[str, Any]:
        view = topology()
        res = solve_sellable_bw(
            view.graph,
            src=str(args["src"]),
            dst=str(args["dst"]),
            service_class=str(args.get("service_class", "standard")),
            redundancy=str(args.get("redundancy", "edge_disjoint")),  # type: ignore[arg-type]
        )
        return {
            "sellable_gbps": res.sellable_gbps,
            "limiting_link_id": res.limiting_link_id,
            "per_class_sellable": res.per_class_sellable,
            "proof": res.proof.to_dict(),
        }

    return Tool(
        name="solver.sellable_bw",
        description=(
            "Max sellable bandwidth between two POPs with redundancy mode "
            "(none / edge_disjoint / srlg_disjoint). Returns per-class headroom."
        ),
        parameters_schema={
            "type": "object",
            "properties": {
                "src": {"type": "string"},
                "dst": {"type": "string"},
                "service_class": {"type": "string", "default": "standard"},
                "redundancy": {
                    "type": "string",
                    "enum": ["none", "edge_disjoint", "srlg_disjoint"],
                },
            },
            "required": ["src", "dst"],
        },
        handler=handler,
    )


def solver_impact_tool() -> Tool:
    from src.solver.impact_rules import Measurement, evaluate

    def handler(args: dict[str, Any]) -> dict[str, Any]:
        verdict = evaluate(
            service_class=str(args["service_class"]),
            measurement=Measurement(
                latency_ms=float(args.get("latency_ms", 0)),
                loss_pct=float(args.get("loss_pct", 0)),
                jitter_ms=float(args.get("jitter_ms", 0)),
            ),
            customer_id=args.get("customer_id"),
        )
        return {
            "severity": verdict.severity,
            "triggering_metrics": list(verdict.triggering_metrics),
            "rider_applied": verdict.rider_applied,
            "explanation": verdict.explanation,
            "thresholds_applied": asdict(verdict.thresholds_applied),
        }

    return Tool(
        name="solver.impact",
        description=(
            "Per-service-class impact severity (OK..BREACH) from raw "
            "latency/loss/jitter. Applies customer-specific SLA riders if "
            "customer_id provided."
        ),
        parameters_schema={
            "type": "object",
            "properties": {
                "service_class": {"type": "string"},
                "latency_ms": {"type": "number"},
                "loss_pct": {"type": "number"},
                "jitter_ms": {"type": "number"},
                "customer_id": {"type": ["string", "null"]},
            },
            "required": ["service_class", "latency_ms"],
        },
        handler=handler,
    )


def solver_isis_simulate_tool() -> Tool:
    from src.solver.graph import topology
    from src.solver.protocol_sim import simulate_isis

    def handler(args: dict[str, Any]) -> dict[str, Any]:
        view = topology()
        delta = simulate_isis(
            view.graph,
            str(args["source"]),
            failed_link_ids=tuple(str(x) for x in args.get("failed_link_ids", [])),
        )
        return {
            "failed_link_ids": list(delta.failed_link_ids),
            "n_services_rerouted": len(delta.services_rerouted),
            "rerouted_sample": [
                {"src": s, "dst": d, "new_first_hop": h}
                for s, d, h in delta.services_rerouted[:50]
            ],
        }

    return Tool(
        name="solver.isis_simulate",
        description="Simulate ISIS reroute after one or more links fail.",
        parameters_schema={
            "type": "object",
            "properties": {
                "source": {"type": "string"},
                "failed_link_ids": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["source"],
        },
        handler=handler,
    )


def solver_upgrade_roadmap_tool() -> Tool:
    from src.solver.upgrade import UpgradeCandidate, solve_upgrade_roadmap

    def handler(args: dict[str, Any]) -> dict[str, Any]:
        candidates = [
            UpgradeCandidate(
                upgrade_id=str(c["upgrade_id"]),
                link_id=str(c["link_id"]),
                description=str(c.get("description", "")),
                capex_eur=float(c["capex_eur"]),
                revenue_protected_mrc_eur=float(c["revenue_protected_mrc_eur"]),
                churn_risk_score=float(c.get("churn_risk_score", 0.5)),
                lead_time_band=str(c.get("lead_time_band", "months_3_6")),  # type: ignore[arg-type]
            )
            for c in args.get("candidates", [])
        ]
        roadmap = solve_upgrade_roadmap(
            candidates, budget_eur=float(args["budget_eur"])
        )
        return {
            "chosen_count": len(roadmap.chosen_upgrades),
            "chosen_ids": [u.upgrade_id for u in roadmap.chosen_upgrades],
            "rejected_ids": [u.upgrade_id for u in roadmap.rejected_upgrades],
            "total_capex_eur": roadmap.total_capex_eur,
            "total_revenue_protected_eur": roadmap.total_revenue_protected_eur,
            "total_benefit_score": roadmap.total_benefit_score,
            "budget_eur": roadmap.budget_eur,
        }

    return Tool(
        name="solver.upgrade_roadmap",
        description=(
            "MILP knapsack — pick the optimal upgrade subset under a capex "
            "budget. Maximises revenue-protected × churn-risk × lead-time weight."
        ),
        parameters_schema={
            "type": "object",
            "properties": {
                "candidates": {"type": "array"},
                "budget_eur": {"type": "number"},
            },
            "required": ["candidates", "budget_eur"],
        },
        handler=handler,
    )


def solver_reliability_tool() -> Tool:
    from src.solver.graph import topology
    from src.solver.reliability import project_reliability

    def handler(args: dict[str, Any]) -> dict[str, Any]:
        view = topology()
        rel = project_reliability(
            view.graph,
            str(args["link_id"]),
            horizon_days=int(args.get("horizon_days", 90)),
        )
        if rel is None:
            return {"found": False}
        return {
            "found": True,
            "link_id": rel.link_id,
            "cable_type": rel.cable_type,
            "horizon_days": rel.horizon_days,
            "failure_prob": rel.failure_prob,
            "projected_annual_downtime_hours": rel.projected_annual_downtime_hours,
            "cascade_prob": rel.cascade_prob,
            "cascade_explanation": rel.cascade_explanation,
        }

    return Tool(
        name="solver.reliability",
        description=(
            "Projected failure probability + cascade probability for a link "
            "over `horizon_days` (Weibull/exponential per asset class)."
        ),
        parameters_schema={
            "type": "object",
            "properties": {
                "link_id": {"type": "string"},
                "horizon_days": {"type": "integer", "default": 90},
            },
            "required": ["link_id"],
        },
        handler=handler,
    )


# ───────────────────────────── twin tools ──────────────────────────────────────


def twin_catalog_get_product_tool() -> Tool:
    # Audit #6 — agents go through the EP adapter client, not direct
    # internal-catalog file reads. The client wraps the adapter shapes,
    # so v3 swap to an HTTP client is one-file.
    from src.ep.client import get_product

    def handler(args: dict[str, Any]) -> dict[str, Any]:
        pid = str(args["product_id"])
        p = get_product(pid)
        if p is None:
            return {"found": False}
        return {
            "found": True,
            "product_id": p["id"],
            "kind": p["kind"],
            "family": p["family"],
            "pop_eligibility": p["pop_eligibility"],
        }

    return Tool(
        name="twin.catalog.product",
        description="Look up a product via the EP catalog adapter.",
        parameters_schema={
            "type": "object",
            "properties": {"product_id": {"type": "string"}},
            "required": ["product_id"],
        },
        handler=handler,
    )


def twin_schrems_check_tool() -> Tool:
    """Audit #6: refuse to evaluate without real inputs. Combined with the
    audit-#5 fix in BaseAgent, an errored call no longer discharges the
    mandatory gate."""
    from src.twin.store.jurisdictions import (
        implicit_jurisdictions_for_eu_customer,
        schrems_ii_blocks_destination,
    )

    def handler(args: dict[str, Any]) -> dict[str, Any]:
        customer_country = str(args.get("customer_country") or "").strip().upper()
        cloud_zone = str(args.get("cloud_zone_id") or "").strip()
        if not customer_country or not cloud_zone:
            return {
                "error": "missing_inputs",
                "customer_country": customer_country,
                "cloud_zone_id": cloud_zone,
                "schrems_ii_blocks": None,
                "reason": (
                    "cannot evaluate Schrems II without both customer_country "
                    "and cloud_zone_id; call twin.customer_lookup and "
                    "twin.product_cloud_zone first"
                ),
            }
        implicit = implicit_jurisdictions_for_eu_customer(customer_country)
        eu_customer = len(implicit) > 0
        blocks = eu_customer and schrems_ii_blocks_destination(cloud_zone)
        return {
            "customer_country": customer_country,
            "cloud_zone_id": cloud_zone,
            "is_eu_customer": eu_customer,
            "schrems_ii_blocks": blocks,
            "implicit_jurisdictions": [j.id for j in implicit],
            "reason": (
                "EU customer + non-adequate destination zone — Schrems II blocks"
                if blocks
                else "no Schrems II block"
            ),
        }

    return Tool(
        name="twin.schrems_check",
        description=(
            "Schrems II compliance check -- REQUIRED before any final "
            "feasibility verdict. Inputs MUST come from real tools "
            "(twin.customer_lookup for customer_country, "
            "twin.product_cloud_zone for cloud_zone_id) -- never invent "
            "them. If you don't have both inputs yet, call those tools "
            "first; if the user hasn't named a customer or cloud zone, "
            "ask before answering. Returns an error on missing inputs."
        ),
        parameters_schema={
            "type": "object",
            "properties": {
                "customer_country": {"type": "string"},
                "cloud_zone_id": {"type": "string"},
            },
            "required": ["customer_country", "cloud_zone_id"],
        },
        handler=handler,
        # NOT statically mandatory -- otherwise every generic feasibility
        # question (without a named customer + cloud zone) hard-abstains
        # before the LLM can ask for clarification. The Feasibility Agent's
        # system prompt enforces the MUST-call-before-verdict contract.
        # (Future hardening: wrap customer_lookup in a feasibility-only
        # variant that arms schrems_check via `arms_mandatory` so the
        # gate cannot be skipped once the LLM has the inputs.)
    )


def twin_customer_lookup_tool() -> Tool:
    """v2 reads the customers manifest produced by Phase 0 BSS. v3 swap is the
    CRM read API. Returns country, tier, monthly_budget_eur. Accepts EITHER
    customer_id (`cust-001`) OR name (`Auralis Bank`) — case-insensitive,
    substring match. Ambiguous name matches return the top 5 candidates so
    the caller can disambiguate."""
    import json
    from pathlib import Path

    customers_path = (
        Path(__file__).resolve().parents[3] / "data" / "manifest" / "customers.json"
    )
    _idx_by_id: dict[str, dict[str, Any]] = {}
    _idx_by_name_lower: dict[str, dict[str, Any]] = {}

    def _load() -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
        if _idx_by_id:
            return _idx_by_id, _idx_by_name_lower
        if not customers_path.exists():
            return _idx_by_id, _idx_by_name_lower
        try:
            data = json.loads(customers_path.read_text(encoding="utf-8"))
        except Exception:
            return _idx_by_id, _idx_by_name_lower
        records = data if isinstance(data, list) else data.get("customers", [])
        for c in records:
            cid = c.get("id") or c.get("customer_id")
            if cid:
                _idx_by_id[str(cid)] = c
            name = c.get("name")
            if name:
                _idx_by_name_lower[str(name).lower()] = c
        return _idx_by_id, _idx_by_name_lower

    def _shape(record: dict[str, Any]) -> dict[str, Any]:
        country = record.get("country") or record.get("hq_country")
        if not country:
            from src.solver.filter import _country_for_pop
            country = _country_for_pop(record.get("headquarters_pop"))
        return {
            "customer_id": record.get("id") or record.get("customer_id"),
            "country": country,
            "headquarters_pop": record.get("headquarters_pop"),
            "region": record.get("region"),
            "tier": record.get("commercial_tier") or record.get("tier"),
            "monthly_budget_eur": record.get("monthly_budget_eur"),
            "name": record.get("name"),
            "industry": record.get("industry"),
            "currency": record.get("currency"),
        }

    def handler(args: dict[str, Any]) -> dict[str, Any]:
        # Accept EITHER `customer_id` OR `name` (the tool prompt should still
        # nudge callers to prefer id when they have it, but many prompts
        # only give a name).
        cid = str(args.get("customer_id") or "").strip()
        name_arg = str(args.get("name") or "").strip()
        # If customer_id looks like a name (has spaces, no `cust-` prefix),
        # treat it as a name too — LLMs frequently do this.
        looks_like_name = cid and (" " in cid or not cid.lower().startswith("cust"))
        if looks_like_name and not name_arg:
            name_arg, cid = cid, ""
        by_id, by_name = _load()
        # Exact id hit first.
        if cid:
            record = by_id.get(cid)
            if record is not None:
                return _shape(record)
        # Exact name hit (case-insensitive).
        if name_arg:
            record = by_name.get(name_arg.lower())
            if record is not None:
                return _shape(record)
            # Substring match — could be ambiguous.
            needle = name_arg.lower()
            hits = [rec for n, rec in by_name.items() if needle in n]
            if len(hits) == 1:
                return _shape(hits[0])
            if len(hits) > 1:
                return {
                    "error": "ambiguous_name",
                    "query": name_arg,
                    "n_matches": len(hits),
                    "candidates": [
                        {"customer_id": h.get("id"), "name": h.get("name"),
                         "tier": h.get("commercial_tier") or h.get("tier")}
                        for h in hits[:5]
                    ],
                }
        if not cid and not name_arg:
            return {"error": "missing_customer_id_or_name"}
        return {
            "error": "unknown_customer",
            "customer_id": cid or None,
            "name": name_arg or None,
        }

    return Tool(
        name="twin.customer_lookup",
        description=(
            "Look up a customer by id OR name — returns country, commercial "
            "tier, monthly budget, industry. Pass `customer_id` (like "
            "`cust-001`) if you have it, else pass `name` (like "
            "`Auralis Bank`) for case-insensitive substring match. "
            "Ambiguous name matches return `error: ambiguous_name` with the "
            "top candidates so you can ask the operator to disambiguate. "
            "Call BEFORE twin.schrems_check."
        ),
        parameters_schema={
            "type": "object",
            "properties": {
                "customer_id": {"type": "string"},
                "name": {"type": "string",
                         "description": "Customer display name; substring match"},
            },
        },
        handler=handler,
    )


def twin_product_cloud_zone_tool() -> Tool:
    """Resolve (product_id, destination_pop) → cloud_zone_id for Schrems II.

    v2 accepts EITHER:
      (a) a `destination_pop` like "FRA" -- the tool picks a real cloud
          zone reachable from that POP via the POP profile's
          `cloud_zones_reachable`. Preferred when the operator is just
          asking about a POP.
      (b) an explicit `cloud_zone_id` like "aws_eu_central_1" -- the tool
          classifies its EU-ness via a real zone -> country map. Use
          when the operator already chose the zone.
    Returns `cloud_zone_id` + `is_eu_zone` + `country` for the Schrems
    check to consume.

    v3 swap: BSS catalog's per-POP zone mapping with full provider catalog.
    """
    # Real AWS / Azure / GCP / Oracle zone -> ISO country code. The is-EU
    # flag piggy-backs on EU country membership in src/solver/filter.py's
    # _POP_COUNTRY, but zone names follow each provider's conventions so
    # an explicit table is the cleanest source.
    zone_country: dict[str, str] = {
        # AWS
        "aws_eu_west_1": "IE", "aws_eu_west_2": "GB", "aws_eu_west_3": "FR",
        "aws_eu_central_1": "DE", "aws_eu_north_1": "SE", "aws_eu_south_1": "IT",
        "aws_eu_south_2": "ES",
        "aws_us_east_1": "US", "aws_us_east_2": "US", "aws_us_west_1": "US",
        "aws_us_west_2": "US",
        "aws_ap_southeast_1": "SG", "aws_ap_northeast_1": "JP",
        # Azure
        "azure_francecentral": "FR", "azure_germanywestcentral": "DE",
        "azure_uksouth": "GB", "azure_westeurope": "NL", "azure_northeurope": "IE",
        "azure_eastus": "US", "azure_westus": "US",
        # GCP
        "gcp_europe_west2": "GB", "gcp_europe_west3": "DE",
        "gcp_europe_west4": "NL", "gcp_europe_west9": "FR",
        "gcp_us_central1": "US", "gcp_us_east1": "US",
        # Oracle
        "oracle_paris_1": "FR", "oracle_frankfurt_1": "DE",
    }
    eu_country_codes = frozenset({
        "FR", "DE", "NL", "BE", "ES", "PT", "IT", "GB", "IE", "AT", "PL",
        "SE", "DK", "FI", "CZ", "HU", "RO", "BG", "GR",
        # GB stays in the EU-residency set for v2 demos (UK GDPR adequacy).
    })

    def handler(args: dict[str, Any]) -> dict[str, Any]:
        product_id = str(args.get("product_id") or "")
        explicit_zone = str(args.get("cloud_zone_id") or "").strip().lower()
        dst_pop = str(args.get("destination_pop") or "").strip().upper()

        # Branch (b): user gave us the zone directly. Look it up.
        if explicit_zone:
            country = zone_country.get(explicit_zone)
            return {
                "product_id": product_id,
                "cloud_zone_id": explicit_zone,
                "country": country,
                "is_eu_zone": country in eu_country_codes if country else False,
                "resolved_from": "explicit_zone",
            }

        # Branch (a): user gave a POP. Pick the first matching zone the
        # POP profile says is reachable; otherwise pick by provider
        # convention (`aws_eu_central_1` for FRA, etc.).
        if not dst_pop:
            return {"error": "missing_destination_pop_or_cloud_zone_id"}
        try:
            from src.twin.store.catalog import pop_profile_by_id
            profile = pop_profile_by_id(dst_pop)
        except (ImportError, KeyError):
            profile = None
        if profile is not None and profile.cloud_zones_reachable:
            chosen = str(profile.cloud_zones_reachable[0])
            country = zone_country.get(chosen)
            return {
                "product_id": product_id,
                "destination_pop": dst_pop,
                "cloud_zone_id": chosen,
                "country": country,
                "is_eu_zone": country in eu_country_codes if country else False,
                "candidates": list(profile.cloud_zones_reachable),
                "resolved_from": "pop_profile",
            }
        # POP not in catalog -- last-resort fallback uses _POP_COUNTRY.
        from src.solver.filter import _country_for_pop
        country = _country_for_pop(dst_pop)
        return {
            "product_id": product_id,
            "destination_pop": dst_pop,
            "cloud_zone_id": f"unknown_{dst_pop.lower()}",
            "country": country,
            "is_eu_zone": country in eu_country_codes if country else False,
            "resolved_from": "pop_country_fallback",
        }

    return Tool(
        name="twin.product_cloud_zone",
        description=(
            "Resolve cloud_zone_id + country for Schrems II. Pass EITHER "
            "`cloud_zone_id` (when the operator named the zone, e.g. "
            "`aws_eu_central_1`) OR `destination_pop` (when they only "
            "named a POP). Returns `is_eu_zone` for Schrems classification."
        ),
        parameters_schema={
            "type": "object",
            "properties": {
                "product_id": {"type": "string"},
                "destination_pop": {"type": "string"},
                "cloud_zone_id": {"type": "string"},
            },
            "required": [],
        },
        handler=handler,
    )


def twin_maintenance_upcoming_tool() -> Tool:
    from datetime import datetime

    from src.twin.store.maintenance import upcoming_windows

    def handler(args: dict[str, Any]) -> dict[str, Any]:
        when = datetime.now()
        windows = upcoming_windows(when, days_ahead=int(args.get("days_ahead", 14)))
        return {
            "n_upcoming": len(windows),
            "windows": [
                {"id": w.id, "starts_at": w.starts_at.isoformat(),
                 "ends_at": w.ends_at.isoformat(),
                 "n_devices": len(w.affected_devices),
                 "n_links": len(w.affected_links)}
                for w in windows[:50]
            ],
        }

    return Tool(
        name="twin.maintenance.upcoming",
        description=(
            "List scheduled maintenance windows in the next N days."
        ),
        parameters_schema={
            "type": "object",
            "properties": {"days_ahead": {"type": "integer", "default": 14}},
        },
        handler=handler,
    )


def twin_services_health_summary_tool() -> Tool:
    from src.twin.store.service_health import store

    def handler(args: dict[str, Any]) -> dict[str, Any]:
        s = store()
        tenant = args.get("tenant_id")
        return {
            "by_status": s.count_by_status(tenant_id=tenant),
            "tracked_total": len(s.all(tenant_id=tenant)),
        }

    return Tool(
        name="twin.services_health.summary",
        description="Current count of services by health status.",
        parameters_schema={
            "type": "object",
            "properties": {"tenant_id": {"type": ["string", "null"]}},
        },
        handler=handler,
    )


# ───────────────────────────── NEW: B2, B3, B4 ─────────────────────────────


def twin_upgrade_roadmap_aggregator_tool() -> Tool:
    """B2: scan every link, rank by util x services-affected x class budget
    headroom. Returns a top-N list of upgrade candidates the operator can act on.

    Different from `solver.upgrade_roadmap` (knapsack) which picks a budget-bounded
    subset from candidates the caller supplies. This one DISCOVERS candidates.
    """
    from collections import Counter

    from src.solver.capacity_book import book as capacity_book
    from src.solver.graph import topology
    from src.twin.store.postgres_client import client as pg_client

    def handler(args: dict[str, Any]) -> dict[str, Any]:
        top_n = int(args.get("top_n", 20))
        min_util_pct = float(args.get("min_util_pct", 60.0))
        view = topology()
        g = view.graph
        book = capacity_book()

        # services-per-link (blast radius)
        svc_per_link: Counter[str] = Counter()
        for s in pg_client()._services.values():  # noqa: SLF001
            for i in range(len(s.service_path) - 1):
                a = s.service_path[i][0]
                b = s.service_path[i + 1][0]
                if g.has_edge(a, b):
                    # MultiGraph: iterate keys directly (g.edges(u, v, keys=True)
                    # returns 2-tuples on some networkx versions when both
                    # nodes are specified — g[u][v] always yields the keys).
                    for k in g[a][b]:
                        lid = g.edges[a, b, k].get("link_id")
                        if lid:
                            svc_per_link[lid] += 1
                            break

        # Traffic state is the source of truth for current-load numbers.
        # Committed comes from the book (peak reservation view). Both are
        # reported so the operator can distinguish "reserved" from "flowing".
        from src.sim.traffic_state import traffic_state
        from src.solver.status import TraceStatus
        ts = traffic_state()

        rows = []
        for u, v, k in g.edges(keys=True):
            attrs = g.edges[u, v, k]
            lid = attrs.get("link_id")
            if not lid:
                continue
            # Capacity now comes from the manifest via the loader (validated
            # on load — missing → hard failure, never silent zero).
            cap_raw = attrs.get("capacity_gbps")
            if cap_raw is None:
                # Missing capacity → UNKNOWN, not zero. Skip from ranking.
                continue
            cap = float(cap_raw)
            if cap <= 0:
                continue

            committed = book.committed_total_all_tenants(lid)
            committed_pct = round(min(100.0, 100.0 * committed / cap), 1)

            # Current traffic — from the traffic snapshot when available.
            snap = ts.snapshot_for_link(lid)
            if snap.status == TraceStatus.UNKNOWN:
                current_pct: float | None = None
                current_gbps: float | None = None
                traffic_status = TraceStatus.UNKNOWN.value
            else:
                current_pct = snap.current_utilisation_pct
                current_gbps = round(snap.current_traffic_gbps, 3)
                traffic_status = snap.status.value

            # Ranking uses CURRENT utilisation when known, else COMMITTED as
            # the safest signal — never fabricates a number just to rank.
            rank_pct = current_pct if current_pct is not None else committed_pct
            if rank_pct < min_util_pct:
                continue
            n_services = svc_per_link.get(lid, 0)
            suggested = int(cap * 2)
            priority = rank_pct * (1.0 + n_services) ** 0.5
            rows.append({
                "link_id": lid,
                "a": u, "b": v,
                "link_type": attrs.get("link_type"),
                "carrier_id": attrs.get("carrier_id"),
                "current_capacity_gbps": cap,
                "committed_gbps": round(committed, 1),
                "current_traffic_gbps": current_gbps,
                "current_utilisation_pct": current_pct,
                "committed_utilisation_pct": committed_pct,
                "traffic_status": traffic_status,
                # Back-compat: old field kept, aliased to committed% so
                # existing agent prompts don't crash on missing key. New
                # code should read current_utilisation_pct explicitly.
                "utilisation_pct": committed_pct,
                "services_affected": n_services,
                "suggested_upgrade_gbps": suggested,
                "priority_score": round(priority, 2),
            })
        rows.sort(key=lambda r: -r["priority_score"])
        rows = rows[:top_n]
        # Rank field
        for i, r in enumerate(rows):
            r["rank"] = i + 1
        return {
            "n_candidates": len(rows),
            "min_util_pct": min_util_pct,
            "top_n": top_n,
            "candidates": rows,
        }

    return Tool(
        name="twin.upgrade_roadmap_scan",
        description=(
            "Discover upgrade candidates by scanning every link. Returns a "
            "ranked top-N list with util%, services affected, suggested new "
            "capacity, and priority score. Use when the operator asks "
            "'which links need upgrade across the whole network?'."
        ),
        parameters_schema={
            "type": "object",
            "properties": {
                "top_n": {"type": "integer", "default": 20},
                "min_util_pct": {"type": "number", "default": 60.0},
            },
        },
        handler=handler,
    )


def solver_impact_degradation_tool() -> Tool:
    """B3: re-run feasibility under an assumed link-capacity degradation.

    Halves / scales every link's effective capacity by `1 - degradation_pct/100`
    and re-runs the feasibility solver. Used for worst-case planning prompts
    ('consider 10% degradation across the network, can I still deliver X?').
    """
    from src.solver.capacity_book import CapacityBook
    from src.solver.cpsat import FeasibilityRequest, solve_feasibility
    from src.solver.graph import topology

    def handler(args: dict[str, Any]) -> dict[str, Any]:
        view = topology()
        g = view.graph
        src_resolved = _resolve_endpoint_for_paths(g, str(args["src"]))
        dst_resolved = _resolve_endpoint_for_paths(g, str(args["dst"]))
        deg = float(args.get("degradation_pct", 10.0)) / 100.0
        scale = max(0.0, 1.0 - deg)

        # Build an isolated capacity-book copy with scaled capacities so the
        # global book is not mutated.
        scaled_book = CapacityBook()
        for u, v, k in g.edges(keys=True):
            attrs = g.edges[u, v, k]
            lid = attrs.get("link_id")
            cap_raw = attrs.get("capacity_gbps")
            # Loader guarantees capacity_gbps is present on every link — a
            # None here would be a topology-validation bug, not a normal
            # code path. Skip defensively.
            if lid is None or cap_raw is None:
                continue
            cap = float(cap_raw)
            if cap > 0:
                scaled_book.declare_link(lid, cap * scale)

        req = FeasibilityRequest(
            src=src_resolved,
            dst=dst_resolved,
            demand_gbps=float(args["demand_gbps"]),
            service_class=str(args.get("service_class", "standard")),
            srlg_diverse=bool(args.get("srlg_diverse", False)),
            require_primary_and_backup=bool(args.get("require_primary_and_backup", False)),
            forbidden_carriers=frozenset(args.get("forbidden_carriers") or ()),
            tenant_id=str(args.get("tenant_id", "default")),
        )
        res = solve_feasibility(g, req, cap_book=scaled_book)
        return {
            "degradation_pct": float(args.get("degradation_pct", 10.0)),
            "capacity_scale_applied": round(scale, 3),
            "feasible_under_degradation": res.feasible,
            "n_chosen_paths": len(res.chosen_paths),
            "chosen_bottleneck_gbps": [
                p.bottleneck_gbps for p in res.chosen_paths
            ],
            "binding_constraints": list(res.binding_constraints),
            "relaxation_suggestions": list(res.relaxation_suggestions),
        }

    return Tool(
        name="solver.impact_under_degradation",
        description=(
            "Worst-case feasibility under a fleet-wide link-capacity degradation. "
            "Pass degradation_pct (e.g. 10 for '10% capacity loss everywhere') "
            "and demand_gbps; returns whether the service still fits."
        ),
        parameters_schema={
            "type": "object",
            "properties": {
                "src": {"type": "string"},
                "dst": {"type": "string"},
                "demand_gbps": {"type": "number"},
                "service_class": {"type": "string", "default": "standard"},
                "degradation_pct": {"type": "number", "default": 10.0},
                "srlg_diverse": {"type": "boolean", "default": False},
                "require_primary_and_backup": {"type": "boolean", "default": False},
                "forbidden_carriers": {"type": "array", "items": {"type": "string"}},
                "tenant_id": {"type": "string", "default": "default"},
            },
            "required": ["src", "dst", "demand_gbps"],
        },
        handler=handler,
    )


def twin_events_recent_tool() -> Tool:
    """Read recent normalised events from the Splunk Adapter.

    NOTE: the event bus is an in-process singleton — the Splunk Adapter
    process holds the fill; other processes see an empty bus. Fetching
    over HTTP from `GET :8002/splunk/recent` is the only correct pattern
    here (audit fix 2026-08-06 — same class of bug as fetch_from_sim_*).
    """
    import os

    import httpx

    ADAPTER_URL = os.environ.get(
        "NETGRAPH_ADAPTER_URL", "http://127.0.0.1:8002",
    )

    def handler(args: dict[str, Any]) -> dict[str, Any]:
        limit = int(args.get("limit", 50))
        site_filter = args.get("site")   # e.g. "LON" — filter by site prefix
        device_filter = args.get("device")

        try:
            r = httpx.get(f"{ADAPTER_URL}/splunk/recent",
                          params={"n": limit}, timeout=5.0)
            r.raise_for_status()
            events = r.json()
        except Exception as e:
            return {
                "n_events": 0, "bus_size": 0,
                "error": f"adapter fetch failed: {type(e).__name__}: {e}",
                "by_device_top": {}, "by_code_top": {}, "by_category": {},
                "events": [],
            }

        # Filters
        if site_filter:
            wanted = str(site_filter).upper()
            events = [e for e in events if str(e.get("site", "")).upper() == wanted]
        if device_filter:
            wanted_d = str(device_filter).upper()
            events = [
                e for e in events
                if wanted_d in str(e.get("device", "")).upper()
            ]

        from collections import Counter
        by_device: Counter[str] = Counter()
        by_code: Counter[str] = Counter()
        by_category: Counter[str] = Counter()
        for e in events:
            if d := e.get("device"): by_device[str(d)] += 1
            if c := e.get("code"):   by_code[str(c)] += 1
            if cat := e.get("category"): by_category[str(cat)] += 1
        return {
            "n_events": len(events),
            "bus_size": len(events),
            "by_device_top": dict(by_device.most_common(10)),
            "by_code_top": dict(by_code.most_common(10)),
            "by_category": dict(by_category),
            "events": events[-30:],  # cap raw rows so the LLM doesn't choke
        }

    return Tool(
        name="twin.events.recent",
        description=(
            "Read recent normalised events from the live network (vendor "
            "syslog, SNMP traps, ITSI notables, SOAR cases, vManage "
            "alarms). Returns counts by device / code / category plus "
            "the last 30 raw events. Optional `site` (POP code, e.g. 'LON') "
            "or `device` (substring match on hostname) narrows the scope. "
            "Use to answer 'what is happening right now?', 'alarms on "
            "device X?', or 'alarms in POP X?'. For CORRIDOR questions "
            "(e.g. 'alarms on LON-FRA'), call twice with site='LON' and "
            "site='FRA' and combine."
        ),
        parameters_schema={
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "default": 50},
                "site": {"type": ["string", "null"], "description": "POP code filter"},
                "device": {"type": ["string", "null"], "description": "Hostname substring"},
            },
        },
        handler=handler,
    )


def twin_cascade_walk_tool() -> Tool:
    """Trace a fault from an alarm / device / link down to affected customers.

    Produces an ordered layer chain the agent renders as a "Why" narrative
    at the top of a mitigation or impact answer. Uses only refs already
    modelled in Twin — no new data required. Missing layers are skipped
    (e.g. an alarm without a link_id still yields alarm → device → services).
    """
    from src.agents.mitigation.cascade import walk as cascade_walk

    def handler(args: dict[str, Any]) -> dict[str, Any]:
        device = args.get("device")
        link_id = args.get("link_id")
        alarm_code = args.get("alarm_code")
        alarm_site = args.get("alarm_site")
        if not any([device, link_id, alarm_code]):
            return {
                "error": "missing_anchor",
                "reason": (
                    "cascade.walk needs at least one of: device, link_id, "
                    "alarm_code. Call twin.events.recent first if you have "
                    "an alarm but no anchor yet."
                ),
                "chain": [],
            }
        cascade = cascade_walk(
            device=str(device) if device else None,
            link_id=str(link_id) if link_id else None,
            alarm_code=str(alarm_code) if alarm_code else None,
            alarm_site=str(alarm_site) if alarm_site else None,
        )
        return cascade.to_dict()

    return Tool(
        name="twin.cascade_walk",
        description=(
            "Trace a fault down its layers: alarm → device → link → services "
            "→ customers. Pass any anchor you have (device hostname, link_id, "
            "alarm_code + alarm_site). Missing layers are skipped, not "
            "invented. Use FIRST in a mitigation/impact answer to open with "
            "a 'Why' chain, then propose the reroute."
        ),
        parameters_schema={
            "type": "object",
            "properties": {
                "device": {"type": ["string", "null"], "description": "Hostname, e.g. PAR-PE_VPN-01"},
                "link_id": {"type": ["string", "null"], "description": "Link ID from graph"},
                "alarm_code": {"type": ["string", "null"], "description": "e.g. BGP_FLAP, FIBER_CUT"},
                "alarm_site": {"type": ["string", "null"], "description": "POP code, e.g. PAR"},
            },
        },
        handler=handler,
    )


def twin_what_if_link_down_tool() -> Tool:
    """Hypothetical link outage → per-customer SLA + credit exposure."""
    from src.agents.mitigation.what_if import DEFAULT_DURATION_HOURS, what_if_link_down

    def handler(args: dict[str, Any]) -> dict[str, Any]:
        link_id = str(args.get("link_id") or "").strip()
        if not link_id:
            return {"error": "missing_link_id"}
        duration = float(args.get("duration_hours", DEFAULT_DURATION_HOURS))
        limit = int(args.get("limit", 100))
        return what_if_link_down(link_id, duration_hours=duration, limit=limit).to_dict()

    return Tool(
        name="twin.what_if_link_down",
        description=(
            "Hypothetical link OR corridor outage — real customer + SLA + credit math. "
            "Accepts EITHER a real link_id (like `PAR-P-01--LIS-PE_VPN-03--metro--00735`) "
            "OR a corridor spec (`PAR-LIS`, `PAR→LIS`, `PAR/LIS`) — the corridor form "
            "enumerates every direct link between the two POPs and treats the whole "
            "corridor as dark. Default outage `duration_hours=4` (typical premium "
            "MTTR). Returns per-service: {customer_name, tier, service_class, MRC, "
            "contracted MTTR, would_breach_sla, estimated_credit_eur (via the real "
            "SLA credit engine), contract_end_date, renewal_within_6mo}. Aggregate "
            "header: n_customers, n_breaches, total_credit_eur. Rows sorted worst-"
            "first (breach, then anchor, then $)."
        ),
        parameters_schema={
            "type": "object",
            "properties": {
                "link_id": {"type": "string"},
                "duration_hours": {"type": "number", "default": 4.0,
                                   "description": "Assumed outage duration"},
                "limit": {"type": "integer", "default": 100},
            },
            "required": ["link_id"],
        },
        handler=handler,
    )


def twin_what_if_pop_down_tool() -> Tool:
    """Hypothetical POP outage → per-customer SLA + credit exposure."""
    from src.agents.mitigation.what_if import DEFAULT_DURATION_HOURS, what_if_pop_down

    def handler(args: dict[str, Any]) -> dict[str, Any]:
        pop_id = str(args.get("pop_id") or "").strip().upper()
        if not pop_id:
            return {"error": "missing_pop_id"}
        duration = float(args.get("duration_hours", DEFAULT_DURATION_HOURS))
        limit = int(args.get("limit", 100))
        return what_if_pop_down(pop_id, duration_hours=duration, limit=limit).to_dict()

    return Tool(
        name="twin.what_if_pop_down",
        description=(
            "Hypothetical POP outage — real customer + SLA + credit math. "
            "Given a POP code (e.g. `AMS`, `PAR`) and outage `duration_hours` "
            "(default 4h), enumerates every service traversing the POP and "
            "returns the same per-service + aggregate shape as "
            "twin.what_if_link_down. Use for questions like 'what if AMS "
            "drops for 4 hours?' — the answer opens with the money table."
        ),
        parameters_schema={
            "type": "object",
            "properties": {
                "pop_id": {"type": "string", "description": "3-letter POP code"},
                "duration_hours": {"type": "number", "default": 4.0},
                "limit": {"type": "integer", "default": 100},
            },
            "required": ["pop_id"],
        },
        handler=handler,
    )


def twin_service_lookup_tool() -> Tool:
    """Look up an existing service by id → endpoints, class, bandwidth,
    current path, MRC, customer. The read-only sibling of postsales'
    service.lookup — safe to expose to Generalist and Mitigation for
    reroute analysis without exposing the change flow."""
    def handler(args: dict[str, Any]) -> dict[str, Any]:
        sid = str(args.get("service_id") or "").strip()
        if not sid:
            return {"error": "missing_service_id"}
        try:
            from src.agents.postsales.service_lookup import get_service
        except Exception as e:
            return {"error": f"service_lookup_unavailable: {e}"}
        rec = get_service(sid)
        if rec is None:
            return {"error": "unknown_service", "service_id": sid}
        return {
            "service_id": rec.id,
            "customer_id": rec.customer_id,
            "service_class": rec.service_class,
            "commercial_tier": rec.commercial_tier,
            "bandwidth_gbps": rec.bandwidth_gbps,
            "endpoint_a_pop": rec.endpoint_a_pop,
            "endpoint_b_pop": rec.endpoint_b_pop,
            "n_hops": len(rec.service_path),
            "current_path_link_ids": list(rec.path_link_ids),
            "monthly_recurring_charge_eur": rec.monthly_recurring_charge_eur,
            "contracted_sla_availability_pct": (
                rec.contracted_sla.get("availability_pct_monthly")
                if isinstance(rec.contracted_sla, dict) else None
            ),
            "contracted_sla_mttr_hours": (
                rec.contracted_sla.get("mttr_business_hours")
                if isinstance(rec.contracted_sla, dict) else None
            ),
        }

    return Tool(
        name="twin.service_lookup",
        description=(
            "Look up an existing service by id — returns endpoints "
            "(source + destination POPs), service_class, bandwidth_gbps, "
            "customer_id, current path link_ids, MRC, contracted SLA. "
            "Use before any per-service question (reroute options, "
            "impact analysis, SLA context). Read-only."
        ),
        parameters_schema={
            "type": "object",
            "properties": {"service_id": {"type": "string"}},
            "required": ["service_id"],
        },
        handler=handler,
    )


def solver_service_reroute_options_tool() -> Tool:
    """Given a service_id, compute alternate paths between its endpoints
    with the current-path links excluded (as if the current path failed).
    Answers the operator's "if this service breaks, where does it go?"
    """
    def handler(args: dict[str, Any]) -> dict[str, Any]:
        sid = str(args.get("service_id") or "").strip()
        if not sid:
            return {"error": "missing_service_id"}
        k = int(args.get("k", 3))
        try:
            from src.agents.postsales.service_lookup import get_service
            from src.solver.graph import topology
            from src.solver.kshortest import yen_k_shortest
        except Exception as e:
            return {"error": f"module_unavailable: {e}"}

        rec = get_service(sid)
        if rec is None:
            return {"error": "unknown_service", "service_id": sid}

        # Resolve endpoints — service_path is (device, interface) pairs;
        # the first + last hops are the endpoints we need to route between.
        if len(rec.service_path) < 2:
            return {
                "error": "service_has_no_path",
                "service_id": sid,
            }
        src_device = rec.service_path[0]
        dst_device = rec.service_path[-1]
        if isinstance(src_device, (list, tuple)):
            src_device = src_device[0]
        if isinstance(dst_device, (list, tuple)):
            dst_device = dst_device[0]

        view = topology()
        g = view.graph
        if not g.has_node(src_device) or not g.has_node(dst_device):
            return {
                "error": "endpoint_not_in_topology",
                "service_id": sid,
                "src_device": src_device,
                "dst_device": dst_device,
            }

        # Build a subgraph WITHOUT the current-path link_ids so alternates
        # genuinely bypass the failed path.
        current_links = frozenset(rec.path_link_ids)
        keep_edges: list[tuple[str, str, int]] = []
        for u, v, ekey in g.edges(keys=True):
            lid = g.edges[u, v, ekey].get("link_id")
            if lid in current_links:
                continue
            keep_edges.append((u, v, ekey))
        sub = g.edge_subgraph(keep_edges).copy()
        for n, attrs in g.nodes(data=True):
            if n not in sub:
                sub.add_node(n, **attrs)

        try:
            paths = yen_k_shortest(sub, src_device, dst_device, k=k)
        except Exception as e:
            return {
                "service_id": sid,
                "src_device": src_device,
                "dst_device": dst_device,
                "n_alternate_paths": 0,
                "error": f"pathfinding_failed: {e}",
            }

        alternates: list[dict[str, Any]] = []
        for i, p in enumerate(paths):
            bottleneck_ok = p.bottleneck_gbps >= rec.bandwidth_gbps
            alternates.append({
                "rank": i + 1,
                "nodes": list(p.nodes),
                "n_hops": max(0, len(p.nodes) - 1),
                "total_latency_ms": round(p.total_latency_ms, 2),
                "bottleneck_gbps": p.bottleneck_gbps,
                "can_carry_service_demand": bottleneck_ok,
                "carriers": sorted(
                    {s.carrier_id for s in p.segments if s.carrier_id}
                ),
                "link_ids": [s.link_id for s in p.segments],
            })
        return {
            "service_id": sid,
            "customer_id": rec.customer_id,
            "endpoint_a": rec.endpoint_a_pop,
            "endpoint_b": rec.endpoint_b_pop,
            "current_bandwidth_gbps": rec.bandwidth_gbps,
            "current_service_class": rec.service_class,
            "n_alternate_paths": len(alternates),
            "reroute_viable": bool(alternates)
                              and any(a["can_carry_service_demand"] for a in alternates),
            "alternates": alternates,
        }

    return Tool(
        name="solver.service_reroute_options",
        description=(
            "Given an existing service_id, compute alternate paths as if "
            "its current path failed. Excludes the current-path link_ids "
            "and runs k-shortest between the service's actual endpoint "
            "devices. Returns up to `k` alternates (default 3) with hops, "
            "latency, bottleneck bandwidth, whether the bottleneck can "
            "carry the service's current bandwidth demand, and carriers. "
            "`reroute_viable: false` means no alternate path exists OR "
            "every alternate's bottleneck is smaller than the service's "
            "demand — flag this as a critical customer risk."
        ),
        parameters_schema={
            "type": "object",
            "properties": {
                "service_id": {"type": "string"},
                "k": {"type": "integer", "default": 3},
            },
            "required": ["service_id"],
        },
        handler=handler,
    )


def twin_snow_incidents_search_tool() -> Tool:
    """Query the simulated ServiceNow store — open INCs, change tickets,
    upcoming maintenance windows. Read-only.

    Answers questions like:
      * "What incidents are open right now?"
      * "Which change tickets are awaiting approval?"
      * "Is there a maintenance window on PAR-P-01 this week?"
      * "How many engineers are on-site?"
    """
    def handler(args: dict[str, Any]) -> dict[str, Any]:
        kind = str(args.get("kind", "all")).lower().strip()
        device = args.get("device")
        link_id = args.get("link_id")
        state = args.get("state")
        limit = int(args.get("limit", 25))

        result: dict[str, Any] = {}

        # Open incidents
        if kind in ("all", "incidents", "inc"):
            try:
                from src.agents.mitigation.snow_store import store as snow
                incs = snow().list_all(state=state) if state else snow().list_open()
                if device:
                    incs = [i for i in incs if device in i.affected_device_hostnames]
                if link_id:
                    incs = [i for i in incs if link_id in i.affected_link_ids]
                from datetime import UTC as _UTC, datetime as _dt
                result["incidents"] = [
                    {
                        "inc_id": i.inc_id,
                        "state": i.state,
                        "short_description": i.short_description,
                        "affected_devices": list(i.affected_device_hostnames),
                        "affected_links": list(i.affected_link_ids),
                        "field_engineer_dispatched": i.field_engineer_dispatched,
                        "opened_at": i.opened_at.isoformat(),
                        "age_minutes": int(
                            (_dt.now(_UTC) - i.opened_at.replace(tzinfo=_UTC)).total_seconds() / 60
                        ),
                    }
                    for i in incs[:limit]
                ]
                result["n_incidents"] = len(incs)
                result["n_engineers_dispatched"] = sum(
                    1 for i in incs if i.field_engineer_dispatched
                )
            except Exception as e:
                result["incidents"] = []
                result["incidents_error"] = str(e)

        # Change tickets
        if kind in ("all", "changes", "chg", "change"):
            try:
                from src.agents.postsales.change_ticket_store import store as chg
                tickets = chg().list()
                if state:
                    tickets = [t for t in tickets if t.state == state]
                if link_id:
                    tickets = [t for t in tickets if link_id in t.affected_link_ids]
                result["change_tickets"] = [
                    {
                        "change_id": t.change_id,
                        "state": t.state,
                        "summary": t.summary,
                        "customer_id": t.customer_id,
                        "service_id": t.service_id,
                        "requires_two_person_approval": t.requires_two_person_approval,
                        "n_approvers": len(t.approvers),
                        "window_start": (
                            t.requested_window_start.isoformat()
                            if t.requested_window_start else None
                        ),
                        "window_end": (
                            t.requested_window_end.isoformat()
                            if t.requested_window_end else None
                        ),
                    }
                    for t in tickets[:limit]
                ]
                result["n_change_tickets"] = len(tickets)
            except Exception as e:
                result["change_tickets"] = []
                result["change_tickets_error"] = str(e)

        # Upcoming maintenance
        if kind in ("all", "maintenance", "maint"):
            try:
                from datetime import datetime as _dt
                from src.twin.store.maintenance import upcoming_windows
                wins = upcoming_windows(_dt.now(), days_ahead=int(args.get("days_ahead", 14)))
                if device:
                    wins = [w for w in wins if device in w.affected_devices]
                if link_id:
                    wins = [w for w in wins if link_id in w.affected_links]
                result["maintenance_windows"] = [
                    {
                        "id": w.id,
                        "starts_at": w.starts_at.isoformat(),
                        "ends_at": w.ends_at.isoformat(),
                        "n_devices": len(w.affected_devices),
                        "n_links": len(w.affected_links),
                        "affected_devices": list(w.affected_devices)[:5],
                        "affected_links": list(w.affected_links)[:5],
                    }
                    for w in wins[:limit]
                ]
                result["n_maintenance_windows"] = len(wins)
            except Exception as e:
                result["maintenance_windows"] = []
                result["maintenance_error"] = str(e)

        return result

    return Tool(
        name="twin.snow_incidents_search",
        description=(
            "Query the ServiceNow adapter — open INCs, change tickets, "
            "maintenance windows. Read-only. Optional filters: `kind` "
            "(`all|incidents|changes|maintenance`), `device` (hostname), "
            "`link_id`, `state` (`new|in_progress|scheduled|...`), "
            "`days_ahead` (for maintenance, default 14). Use for questions "
            "like 'what incidents are open', 'any change tickets awaiting "
            "approval', 'is there maintenance on device X this week'."
        ),
        parameters_schema={
            "type": "object",
            "properties": {
                "kind": {
                    "type": "string",
                    "enum": ["all", "incidents", "changes", "maintenance"],
                    "default": "all",
                },
                "device": {"type": ["string", "null"]},
                "link_id": {"type": ["string", "null"]},
                "state": {"type": ["string", "null"]},
                "days_ahead": {"type": "integer", "default": 14},
                "limit": {"type": "integer", "default": 25},
            },
        },
        handler=handler,
    )


def twin_event_history_search_tool() -> Tool:
    """Cold-store history search — "seen this before?" questions.

    Fetches from the Splunk Adapter's `/splunk/history` endpoint (same
    cross-process pattern as twin.events.recent). Every filter is optional
    but the prompt should encourage the agent to narrow scope (link_id,
    device, site, code) so the count means something.
    """
    import os

    import httpx

    ADAPTER_URL = os.environ.get(
        "NETGRAPH_ADAPTER_URL", "http://127.0.0.1:8002",
    )

    def handler(args: dict[str, Any]) -> dict[str, Any]:
        params: dict[str, Any] = {
            "since_hours": int(args.get("since_hours", 24 * 30)),
            "limit": int(args.get("limit", 50)),
        }
        for k in ("link_id", "device", "site", "code", "severity"):
            v = args.get(k)
            if v:
                params[k] = str(v)
        try:
            r = httpx.get(f"{ADAPTER_URL}/splunk/history", params=params, timeout=5.0)
            r.raise_for_status()
            return r.json()
        except Exception as e:
            return {
                "error": f"history fetch failed: {type(e).__name__}: {e}",
                "n_matches": 0,
                "matches": [],
                "filters": params,
            }

    return Tool(
        name="twin.event_history_search",
        description=(
            "Search past events (cold store, JSONL) to answer 'seen this "
            "before?' — repeat-offender links, flapping devices, recurring "
            "alarm codes. Pass any subset of {link_id, device, site, code, "
            "severity} plus optional since_hours (default 30d). Returns "
            "n_matches + newest-first match list + oldest/newest timestamps. "
            "Use to add historical context to a mitigation or impact answer "
            "('seen 3x in last 7 days, last at 14:03')."
        ),
        parameters_schema={
            "type": "object",
            "properties": {
                "since_hours": {"type": "integer", "default": 720,
                                "description": "Lookback window in hours"},
                "link_id": {"type": ["string", "null"]},
                "device": {"type": ["string", "null"],
                           "description": "Hostname substring"},
                "site": {"type": ["string", "null"],
                         "description": "POP code"},
                "code": {"type": ["string", "null"],
                         "description": "Event code, e.g. BGP_FLAP"},
                "severity": {"type": ["string", "null"]},
                "limit": {"type": "integer", "default": 50},
            },
        },
        handler=handler,
    )


def rag_search_tool() -> Tool:
    """Doc-corpus search over runbooks / RFCs / SOPs / vendor docs / CVE advisories.

    Uses `src.rag.search.search()` under the hood — dense embeddings when
    sentence-transformers is available at runtime, BM25 lexical fallback
    otherwise. Returns hits with `source_path` + `folder` so the LLM can cite
    them as `[<folder>/<filename>]`.
    """
    from src.rag.search import search as rag_search

    _ALLOWED_FOLDERS = ("runbooks", "rfc_summaries", "sops", "vendor_docs", "cve_advisories")

    def handler(args: dict[str, Any]) -> dict[str, Any]:
        query = str(args.get("query") or "").strip()
        if not query:
            return {"error": "missing_query", "hits": []}
        top_k = int(args.get("top_k", 5))
        folder_arg = args.get("folder")
        folder = str(folder_arg).strip() if folder_arg else None
        if folder is not None and folder not in _ALLOWED_FOLDERS:
            return {
                "error": "unknown_folder",
                "folder": folder,
                "allowed": list(_ALLOWED_FOLDERS),
                "hits": [],
            }
        hits = rag_search(query, top_k=top_k, folder=folder)
        return {
            "query": query,
            "top_k": top_k,
            "folder": folder,
            "n_hits": len(hits),
            "hits": [h.to_dict() for h in hits],
        }

    return Tool(
        name="rag.search",
        description=(
            "Search the internal doc corpus (runbooks, RFCs, SOPs, vendor "
            "docs, CVE advisories). Returns top-K matching chunks with source "
            "citations. Use when the operator asks 'what's our runbook for X', "
            "'what does RFC N say', 'per SOP how do we...', or any policy / "
            "procedure question. Cite results back as [<folder>/<filename>]."
        ),
        parameters_schema={
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "top_k": {"type": "integer", "default": 5},
                "folder": {
                    "type": "string",
                    "enum": list(_ALLOWED_FOLDERS),
                    "description": (
                        "Optional filter — restrict search to one folder."
                    ),
                },
            },
            "required": ["query"],
        },
        handler=handler,
    )


def twin_services_on_path_tool() -> Tool:
    """B4: list services and customers traversing a corridor between two POPs.

    Used for prompts like 'if I deliver a new 50 Gbps service on Path 1, what is
    the impact on existing services and customers?'. Per-service shape carries
    class, bandwidth, customer tier, monthly charge -- enough for the agent to
    rank severity downstream.
    """
    from src.solver.graph import topology
    from src.twin.store.postgres_client import client as pg_client

    def _device_pop(host: str) -> str:
        return host.split("-", 1)[0] if host else ""

    def handler(args: dict[str, Any]) -> dict[str, Any]:
        view = topology()
        g = view.graph
        src = str(args["src"]).upper()
        dst = str(args["dst"]).upper()
        src_resolved = _resolve_endpoint_for_paths(g, src)
        dst_resolved = _resolve_endpoint_for_paths(g, dst)
        # Match services where the path traverses both POPs (in either order).
        hits: list[dict[str, Any]] = []
        customers = {c.id: c for c in pg_client().list_customers(limit=100_000)}
        for s in pg_client()._services.values():  # noqa: SLF001
            pops_on_path: set[str] = set()
            for hop in s.service_path:
                host = hop[0] if isinstance(hop, (list, tuple)) else hop
                pops_on_path.add(_device_pop(host))
            if src in pops_on_path and dst in pops_on_path:
                cust = customers.get(s.customer_id)
                hits.append({
                    "service_id": s.id,
                    "customer_id": s.customer_id,
                    "customer_name": cust.name if cust else s.customer_id,
                    "customer_tier": cust.tier if cust else "standard",
                    "is_anchor": cust.is_anchor if cust else False,
                    "service_class": s.service_class,
                    "bandwidth_gbps": s.bandwidth_gbps,
                    "monthly_recurring_charge_eur": s.monthly_recurring_charge_eur,
                    "endpoint_a_pop": s.endpoint_a_pop,
                    "endpoint_b_pop": s.endpoint_b_pop,
                })
        hits.sort(key=lambda r: (-(1 if r["is_anchor"] else 0), -r["bandwidth_gbps"]))
        return {
            "src": src, "dst": dst,
            "src_resolved": src_resolved, "dst_resolved": dst_resolved,
            "n_services": len(hits),
            "services": hits[:int(args.get("limit", 100))],
            "customer_count": len({h["customer_id"] for h in hits}),
            "anchor_count": sum(1 for h in hits if h["is_anchor"]),
            "total_committed_gbps": sum(h["bandwidth_gbps"] for h in hits),
            "total_monthly_eur": sum(h["monthly_recurring_charge_eur"] for h in hits),
        }

    return Tool(
        name="twin.services_on_path",
        description=(
            "Services and customers traversing the corridor between two POPs. "
            "Sorted anchor-first, then highest-bandwidth-first. Use when asked "
            "'who else is on this path?' or 'what is the impact on existing "
            "customers?'."
        ),
        parameters_schema={
            "type": "object",
            "properties": {
                "src": {"type": "string"},
                "dst": {"type": "string"},
                "limit": {"type": "integer", "default": 100},
            },
            "required": ["src", "dst"],
        },
        handler=handler,
    )
