"""Pre-Sales Quote -- rich JSON preview.

Runs every deterministic tool the Feasibility Agent would call, in one
shot, and returns a structured payload the UI can render directly.
Separate from the LLM narration: the agent still writes prose downstream,
but the UI does not have to wait for or trust the LLM to surface numbers.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from src.agents.feasibility.customer_history import store as credit_store
from src.agents.feasibility.price_budget import evaluate as price_evaluate
from src.solver.capacity_book import book as capacity_book
from src.solver.cpsat import (
    FeasibilityRequest,
    solve_feasibility,
    solve_sellable_bw,
)
from src.solver.disjoint import srlg_disjoint_pairs
from src.solver.graph import topology
from src.solver.kshortest import yen_k_shortest
from src.twin.store.jurisdictions import (
    implicit_jurisdictions_for_eu_customer,
    schrems_ii_blocks_destination,
)
from src.twin.store.postgres_client import client as pg_client

router = APIRouter(prefix="/twin/quote", tags=["twin", "quote"])


# Per-POP -> ISO country mapping (subset; covers the seeded demo POPs).
_POP_COUNTRY: dict[str, str] = {
    "PAR": "FR", "MAR": "FR", "LYO": "FR",
    "FRA": "DE", "MUN": "DE", "HAM": "DE", "BER": "DE", "DUS": "DE",
    "LON": "GB", "MAN": "GB",
    "AMS": "NL", "BRU": "BE", "VIE": "AT", "ZUR": "CH", "GVA": "CH",
    "MAD": "ES", "BCN": "ES", "LIS": "PT",
    "MIL": "IT", "ROM": "IT",
    "WAW": "PL", "PRG": "CZ", "STO": "SE", "OSL": "NO", "CPH": "DK",
    "HEL": "FI", "DUB": "IE", "ATH": "GR",
    "NYC": "US", "BOS": "US", "DCA": "US", "MIA": "US", "ORD": "US",
    "DFW": "US", "LAX": "US", "SEA": "US", "SFO": "US", "DEN": "US",
    "ATL": "US", "TOR": "CA", "MEX": "MX", "SAO": "BR", "RIO": "BR",
    "BUE": "AR", "SCL": "CL", "BOG": "CO", "LIM": "PE",
    "SIN": "SG", "HKG": "HK", "TYO": "JP", "OSA": "JP", "ICN": "KR",
    "TPE": "TW", "BKK": "TH", "KUL": "MY", "JKT": "ID", "MNL": "PH",
    "MUM": "IN", "DEL": "IN", "BLR": "IN", "MAD": "ES",
    "SYD": "AU", "MEL": "AU", "AKL": "NZ",
    "JNB": "ZA", "CAI": "EG", "DXB": "AE", "RUH": "SA",
    "IST": "TR", "TLV": "IL",
}


# Cloud-zone -> ISO country mapping (best-effort; only common zones).
_CLOUD_ZONE_COUNTRY: dict[str, str] = {
    "aws_eu_central_1": "DE", "aws_eu_central_2": "CH",
    "aws_eu_west_1": "IE", "aws_eu_west_2": "GB", "aws_eu_west_3": "FR",
    "aws_eu_north_1": "SE", "aws_eu_south_1": "IT", "aws_eu_south_2": "ES",
    "aws_us_east_1": "US", "aws_us_east_2": "US", "aws_us_west_1": "US",
    "aws_us_west_2": "US",
    "aws_ap_southeast_1": "SG", "aws_ap_southeast_2": "AU",
    "aws_ap_northeast_1": "JP", "aws_ap_south_1": "IN",
    "azure_germanywestcentral": "DE",
    "azure_francecentral": "FR", "azure_westeurope": "NL",
    "azure_uksouth": "GB",
    "gcp_europe_west1": "BE", "gcp_europe_west3": "DE",
    "gcp_europe_west4": "NL", "gcp_europe_west9": "FR",
}


class QuoteRequest(BaseModel):
    src: str
    dst: str
    bandwidth_gbps: float
    service_class: str = "standard"
    max_latency_ms: float | None = None
    customer_id: str | None = None
    cloud_zone_id: str | None = None
    forbidden_carriers: list[str] = []
    required_carriers: list[str] = []
    srlg_disjoint_backup: bool = False
    eu_only: bool = True
    bundle_eligible: bool = False
    monthly_budget_eur: float | None = None
    term_months: int = 36


@router.post("/preview")
def quote_preview(req: QuoteRequest) -> dict[str, Any]:
    view = topology()
    g = view.graph
    src_resolved = _resolve_pop(g, req.src)
    dst_resolved = _resolve_pop(g, req.dst)

    # ── 1. Top-5 candidate paths (Yen k-shortest) ──
    paths = yen_k_shortest(g, src_resolved, dst_resolved, k=5)
    forbidden = {c.lower() for c in req.forbidden_carriers}
    required = {c.lower() for c in req.required_carriers}
    path_rows: list[dict[str, Any]] = []
    for i, p in enumerate(paths):
        carriers = sorted({s.carrier_id for s in p.segments if s.carrier_id})
        has_forbidden = bool(forbidden & {c.lower() for c in carriers})
        meets_required = (
            not required
            or required <= {c.lower() for c in carriers}
        )
        bottleneck_seg = min(p.segments, key=lambda s: s.capacity_gbps) if p.segments else None
        path_rows.append({
            "rank": i + 1,
            "nodes": list(p.nodes),
            "hop_count": max(0, len(p.nodes) - 1),
            "total_latency_ms": round(p.total_latency_ms, 2),
            "bottleneck_gbps": p.bottleneck_gbps,
            "bottleneck_link_id": (
                bottleneck_seg.link_id if bottleneck_seg else None
            ),
            "total_metric": p.total_metric,
            "carriers": carriers,
            "srlgs": sorted(p.srlg_union),
            "passes_demand": p.bottleneck_gbps >= req.bandwidth_gbps,
            "violates_carrier_filter": has_forbidden,
            "meets_required_carriers": meets_required,
            "violates_latency_bound": (
                req.max_latency_ms is not None
                and p.total_latency_ms > req.max_latency_ms
            ),
        })

    # ── 2. CP-SAT feasibility (chosen primary/backup) ──
    feas = solve_feasibility(
        g,
        FeasibilityRequest(
            src=src_resolved,
            dst=dst_resolved,
            demand_gbps=req.bandwidth_gbps,
            service_class=req.service_class,
            max_latency_ms=req.max_latency_ms,
            srlg_diverse=req.srlg_disjoint_backup,
            require_primary_and_backup=req.srlg_disjoint_backup,
            forbidden_carriers=frozenset(req.forbidden_carriers),
            tenant_id=req.customer_id or "default",
        ),
        cap_book=capacity_book(),
    )

    # ── 3. Sellable bandwidth (max + redundancy) ──
    redundancy = "srlg_disjoint" if req.srlg_disjoint_backup else "none"
    sell = solve_sellable_bw(
        g,
        src=src_resolved, dst=dst_resolved,
        service_class=req.service_class,
        redundancy=redundancy,  # type: ignore[arg-type]
    )

    # ── 4. SRLG-disjoint pair (when backup requested) ──
    diverse_info: dict[str, Any] | None = None
    if req.srlg_disjoint_backup:
        pair = srlg_disjoint_pairs(g, src_resolved, dst_resolved)
        diverse_info = {
            "srlg_disjoint": pair.srlg_disjoint,
            "edge_disjoint": pair.edge_disjoint,
            "shared_srlgs": list(pair.shared_srlgs),
            "primary_bottleneck_gbps": pair.primary.bottleneck_gbps if pair.primary else 0,
            "primary_latency_ms": (
                round(pair.primary.total_latency_ms, 2) if pair.primary else None
            ),
            "primary_nodes": list(pair.primary.nodes) if pair.primary else [],
            "backup_bottleneck_gbps": pair.backup.bottleneck_gbps if pair.backup else 0,
            "backup_latency_ms": (
                round(pair.backup.total_latency_ms, 2) if pair.backup else None
            ),
            "backup_nodes": list(pair.backup.nodes) if pair.backup else [],
        }

    # ── 5. Services on this corridor (impact context) ──
    services_on_path = _services_on_corridor(g, req.src, req.dst)

    # ── 6. Schrems II compliance ──
    customer_country: str | None = None
    customer_meta: dict[str, Any] | None = None
    if req.customer_id:
        cust = pg_client().get_customer(req.customer_id)
        if cust is not None:
            customer_meta = {
                "id": cust.id, "name": cust.name, "tier": cust.tier,
                "industry": cust.industry, "region": cust.region,
                "is_anchor": cust.is_anchor,
                "headquarters_pop": cust.headquarters_pop,
                "contract_years": cust.contract_years,
                "churn_risk": cust.churn_risk,
                "expansion_signals": cust.expansion_signals,
            }
            customer_country = _POP_COUNTRY.get(cust.headquarters_pop)
    if customer_country is None:
        customer_country = _POP_COUNTRY.get(req.src.upper())  # prospect fallback

    cloud_zone_country = (
        _CLOUD_ZONE_COUNTRY.get(req.cloud_zone_id or "") if req.cloud_zone_id else None
    )
    schrems = _schrems_eval(customer_country, req.cloud_zone_id, cloud_zone_country, req.eu_only)

    # ── 7. Customer history ──
    corridor = f"{req.src.upper()}-{req.dst.upper()}"
    history_rec = (
        credit_store().lookup(req.customer_id, corridor) if req.customer_id else None
    )
    history = {
        "customer_id": req.customer_id,
        "corridor": corridor,
        "credits_eur": history_rec.credits_eur if history_rec else 0.0,
        "incident_count": history_rec.incident_count if history_rec else 0,
        "recommend_srlg_disjoint": bool(
            req.customer_id and credit_store().recommend_srlg_disjoint(req.customer_id, corridor)
        ),
    }

    # ── 8. Price vs budget ──
    price = price_evaluate(
        service_class=req.service_class,
        demand_gbps=req.bandwidth_gbps,
        customer_monthly_budget_eur=float(req.monthly_budget_eur or 0),
        bundle_eligible=req.bundle_eligible,
    )

    # ── 9. Risk flags + verdict ──
    risks = _compute_risks(
        feas_feasible=feas.feasible,
        schrems_blocks=schrems["blocks"],
        price_fits=price.fits or (req.monthly_budget_eur is None),
        srlg_requested=req.srlg_disjoint_backup,
        diverse=diverse_info,
        path_rows=path_rows,
        services_on_path_count=services_on_path["n_services"],
        customer_is_anchor=bool(customer_meta and customer_meta.get("is_anchor")),
    )
    verdict = _final_verdict(
        feas.feasible,
        schrems["blocks"],
        price.fits or (req.monthly_budget_eur is None),
        diverse_info,
        req.srlg_disjoint_backup,
    )

    return {
        "request": req.model_dump(),
        "src_resolved": src_resolved,
        "dst_resolved": dst_resolved,
        "corridor": corridor,
        "customer": customer_meta,
        "paths": path_rows,
        "feasibility": {
            "feasible": feas.feasible,
            "binding_constraints": list(feas.binding_constraints),
            "relaxation_suggestions": list(feas.relaxation_suggestions),
            "n_chosen_paths": len(feas.chosen_paths),
            "chosen_bottleneck_gbps": [p.bottleneck_gbps for p in feas.chosen_paths],
        },
        "sellable_bandwidth": {
            "redundancy_mode": redundancy,
            "status": sell.status.value,
            "max_gbps": sell.sellable_gbps,
            "committed_headroom_gbps": sell.committed_headroom_gbps,
            "operational_headroom_gbps": sell.operational_headroom_gbps,
            "limiting_link_id": sell.limiting_link_id,
            "limiting_reason": sell.limiting_reason,
            "per_class": sell.per_class_sellable,
            "per_class_status": sell.per_class_status,
        },
        "diversity": diverse_info,
        "services_on_corridor": services_on_path,
        "schrems": schrems,
        "history": history,
        "price": {
            "per_gbps_rate_eur": (
                round(price.estimated_mrc_eur / req.bandwidth_gbps, 2)
                if req.bandwidth_gbps else 0.0
            ),
            "estimated_mrc_eur": price.estimated_mrc_eur,
            "budget_eur": price.customer_monthly_budget_eur,
            "fits": price.fits,
            "discount_required_pct": price.discount_required_pct,
            "bundle_eligible": price.bundle_eligible,
            "term_months": req.term_months,
            "tcv_eur": round(price.estimated_mrc_eur * req.term_months, 2),
        },
        "risks": risks,
        "verdict": verdict,
    }


def _resolve_pop(g: Any, name: str) -> str:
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
    return name


def _services_on_corridor(g: Any, src: str, dst: str) -> dict[str, Any]:
    src_u, dst_u = src.upper(), dst.upper()

    def _pop(host: str) -> str:
        return host.split("-", 1)[0].upper() if host else ""

    hits: list[dict[str, Any]] = []
    customers = {c.id: c for c in pg_client().list_customers(limit=100_000)}
    for s in pg_client()._services.values():  # noqa: SLF001
        pops_on_path: set[str] = set()
        for hop in s.service_path:
            host = hop[0] if isinstance(hop, (list, tuple)) else hop
            pops_on_path.add(_pop(host))
        if src_u in pops_on_path and dst_u in pops_on_path:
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
            })
    hits.sort(key=lambda r: (-(1 if r["is_anchor"] else 0), -r["bandwidth_gbps"]))
    return {
        "n_services": len(hits),
        "anchor_count": sum(1 for h in hits if h["is_anchor"]),
        "customer_count": len({h["customer_id"] for h in hits}),
        "total_committed_gbps": sum(h["bandwidth_gbps"] for h in hits),
        "total_monthly_eur": round(sum(h["monthly_recurring_charge_eur"] for h in hits), 2),
        "services": hits[:30],  # cap for UI
    }


def _schrems_eval(
    customer_country: str | None,
    cloud_zone_id: str | None,
    cloud_zone_country: str | None,
    eu_only_strict: bool,
) -> dict[str, Any]:
    if not customer_country or not cloud_zone_id:
        return {
            "evaluated": False,
            "customer_country": customer_country,
            "cloud_zone_id": cloud_zone_id,
            "cloud_zone_country": cloud_zone_country,
            "is_eu_customer": False,
            "blocks": False,
            "reason": "missing customer_country or cloud_zone_id",
        }
    implicit = implicit_jurisdictions_for_eu_customer(customer_country)
    eu_customer = len(implicit) > 0
    blocks = (eu_customer or eu_only_strict) and schrems_ii_blocks_destination(cloud_zone_id)
    return {
        "evaluated": True,
        "customer_country": customer_country,
        "cloud_zone_id": cloud_zone_id,
        "cloud_zone_country": cloud_zone_country,
        "is_eu_customer": eu_customer,
        "blocks": blocks,
        "implicit_jurisdictions": [j.id for j in implicit],
        "reason": (
            "EU customer + non-adequate destination zone -- Schrems II blocks"
            if blocks
            else "no Schrems II block"
        ),
    }


def _compute_risks(*,
    feas_feasible: bool, schrems_blocks: bool, price_fits: bool,
    srlg_requested: bool, diverse: dict[str, Any] | None,
    path_rows: list[dict[str, Any]],
    services_on_path_count: int,
    customer_is_anchor: bool,
) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    if not feas_feasible:
        out.append({"sev": "critical", "msg": "Solver returned INFEASIBLE under the current constraints."})
    if schrems_blocks:
        out.append({"sev": "critical", "msg": "Schrems II would block this transfer; pick an EU cloud zone."})
    if not price_fits:
        out.append({"sev": "warn", "msg": "Estimated MRC exceeds the stated budget."})
    if srlg_requested and diverse and not diverse.get("srlg_disjoint"):
        shared = diverse.get("shared_srlgs") or []
        out.append({
            "sev": "warn",
            "msg": f"Backup not SRLG-disjoint (shared SRLGs: {', '.join(map(str, shared)) or 'overlap'}).",
        })
    if not srlg_requested:
        out.append({
            "sev": "info",
            "msg": "Single path -- no backup requested. Consider SRLG-disjoint for anchor / premium customers.",
        })
    healthy_paths = [p for p in path_rows if p["passes_demand"] and not p["violates_carrier_filter"]]
    if len(healthy_paths) <= 1:
        out.append({
            "sev": "warn",
            "msg": f"Only {len(healthy_paths)} path passes demand + carrier filter -- thin diversity.",
        })
    if services_on_path_count >= 30:
        out.append({
            "sev": "info",
            "msg": f"{services_on_path_count} services already on this corridor -- blast-radius worth reviewing.",
        })
    if customer_is_anchor:
        out.append({
            "sev": "info",
            "msg": "Anchor customer -- pricing flex + SLA-tight backup expected.",
        })
    return out


def _final_verdict(
    feasible: bool, schrems_blocks: bool, price_fits: bool,
    diverse: dict[str, Any] | None, srlg_requested: bool,
) -> dict[str, str]:
    if schrems_blocks:
        return {"label": "BLOCK", "sev": "critical",
                "rationale": "Schrems II blocks the destination zone for this customer."}
    if not feasible:
        return {"label": "HOLD", "sev": "critical",
                "rationale": "Solver returned no feasible path under the requested constraints."}
    if srlg_requested and (not diverse or not diverse.get("srlg_disjoint")):
        return {"label": "HOLD", "sev": "warn",
                "rationale": "Backup is not SRLG-disjoint -- relax carrier filter or pick an alt destination."}
    if not price_fits:
        return {"label": "HOLD", "sev": "warn",
                "rationale": "Over budget -- bundle or discount required."}
    return {"label": "SELL", "sev": "ok",
            "rationale": "Feasible, Schrems II-clean, carrier filter respected, within budget."}
