"""BSS generator — 50 anchor customers + ~1750 background + their services.

Determinism: seeded PRNG. Reproducible across runs.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from src.sim.bss.models import (
    CarrierConstraint,
    ContractedSLA,
    Currency,
    Customer,
    CustomerTier,
    PathSegment,
    Region,
    Service,
)
from src.sim.bss.service_classes import all_base_classes, all_overlays, base_class
from src.sim.topology.builder import CARRIER_REGION_WEIGHTS, _region_pair_key
from src.sim.topology.prng import PRNG
from src.sim.topology.sites import ALL_SITES, by_id as site_by_id
from src.twin.store.catalog import Carrier, all_carriers, all_products
from src.twin.store.local_incumbents import dominant_provider, for_country

_ANCHORS_YAML = Path(__file__).resolve().parents[3] / "data" / "customers_anchor_v2.yaml"
_SLA_YAML = Path(__file__).resolve().parents[3] / "data" / "sla_tariffs_v2.yaml"

INDUSTRY_PREFERRED_CLASSES: dict[str, list[str]] = {
    "banking":            ["critical_data", "real_time"],
    "insurance":          ["critical_data", "standard"],
    "financial_services": ["critical_data", "real_time"],
    "pharma":             ["critical_data", "standard"],
    "healthcare":         ["critical_data", "standard"],
    "retail":             ["standard", "best_effort", "critical_data"],
    "manufacturing":      ["standard", "critical_data"],
    "logistics":          ["standard", "best_effort"],
    "tech":               ["standard", "critical_data"],
    "media":              ["standard", "best_effort"],
    "public_sector":      ["critical_data", "standard"],
    "hospitality":        ["standard", "real_time"],
    "legal":              ["critical_data", "real_time"],
    "telecom_peer":       ["real_time", "critical_data"],
}


@lru_cache(maxsize=1)
def _load_anchors_raw() -> dict[str, Any]:
    return yaml.safe_load(_ANCHORS_YAML.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _carrier_constraints_lookup() -> dict[str, CarrierConstraint]:
    raw = _load_anchors_raw().get("carrier_constraints", {}) or {}
    return {
        cust_id: CarrierConstraint(
            must_use=tuple(spec.get("must_use") or ()),
            must_avoid=tuple(spec.get("must_avoid") or ()),
            require_diversity=bool(spec.get("require_diversity", False)),
        )
        for cust_id, spec in raw.items()
    }


@lru_cache(maxsize=1)
def _load_sla_raw() -> dict[str, Any]:
    return yaml.safe_load(_SLA_YAML.read_text(encoding="utf-8"))


def _tier_sla(tier: CustomerTier) -> dict[str, Any]:
    sla = _load_sla_raw()
    target = "premium" if tier == "premium" else ("business" if tier == "business" else "standard")
    for t in sla["tiers"]:
        if t["id"] == target:
            return t
    raise KeyError(target)


def _build_sla(tier: CustomerTier, rng: random.Random, is_anchor: bool) -> ContractedSLA:
    raw = _tier_sla(tier)
    # Anchors get richer rider variations.
    custom_mult = 1.0
    excluded: tuple[str, ...] = tuple(_load_sla_raw()["standard_exclusions"])
    dispute_days = _load_sla_raw()["default_dispute_window_days"]
    change_notify = False
    if is_anchor:
        # ~20% of anchors have a 2x credit multiplier rider.
        if rng.random() < 0.2:
            custom_mult = rng.choice([2.0, 3.0])
        # ~30% of premium anchors require change notification.
        if tier == "premium" and rng.random() < 0.3:
            change_notify = True
        # ~10% have extended dispute window.
        if rng.random() < 0.1:
            dispute_days = 60
    return ContractedSLA(
        availability_pct_monthly=raw["availability_pct_monthly"],
        mttr_business_hours=raw["mttr_business_hours"],
        latency_ms_p95_intracontinental=raw["latency_ms_p95_intracontinental"],
        latency_ms_p95_intercontinental=raw["latency_ms_p95_intercontinental"],
        packet_loss_pct_monthly_max=raw["packet_loss_pct_monthly_max"],
        jitter_ms_max=raw["jitter_ms_max"],
        delivery_credit_pct_per_breach=raw["delivery_credit_pct_per_breach"],
        service_credit_cap_pct_monthly=raw["service_credit_cap_pct_monthly"],
        service_credit_cap_pct_annual=raw["service_credit_cap_pct_annual"],
        first_hour_rate_multiplier=raw["first_hour_rate_multiplier"],
        subsequent_hour_rate_multiplier=raw["subsequent_hour_rate_multiplier"],
        customer_credit_multiplier=custom_mult,
        dispute_window_days=dispute_days,
        excluded_event_types=excluded,
        change_notification_required=change_notify,
    )


def _pick_service_class(industry: str, rng: random.Random) -> str:
    options = INDUSTRY_PREFERRED_CLASSES.get(industry, ["standard", "best_effort"])
    return rng.choices(options, weights=[3, 2] if len(options) == 2 else [3, 2, 1], k=1)[0]


def _pick_overlay(product_kind: str, service_class: str, rng: random.Random) -> str | None:
    if product_kind == "cloud_connect" and service_class == "critical_data":
        return "cloud_connect_premium" if rng.random() < 0.6 else None
    if product_kind == "managed_voice":
        return "business_talk_voice"
    return None


def _service_count_for_tier(tier: CustomerTier, rng: random.Random) -> int:
    if tier == "premium":
        return rng.randint(5, 20)
    if tier == "business":
        return rng.randint(2, 8)
    return rng.randint(1, 3)


def _generate_anchor_customers(rng: random.Random) -> list[Customer]:
    out: list[Customer] = []
    for r in _load_anchors_raw()["anchors"]:
        out.append(
            Customer(
                id=r["id"],
                name=r["name"],
                industry=r["industry"],
                tier=r["tier"],
                region=r["region"],
                currency=r["currency"],
                headquarters_pop=r["headquarters"],
                contract_years=int(r["contract_years"]),
                churn_risk=r["churn_risk"],
                nps_score=int(r["nps_score"]),
                payment_status=r["payment_status"],
                tickets_last_quarter=int(r["tickets_last_quarter"]),
                expansion_signals=r["expansion_signals"],
                is_anchor=True,
            )
        )
    return out


def _generate_background_customers(rng: random.Random) -> list[Customer]:
    dist = _load_anchors_raw()["background_distribution"]
    industries = list(dist["industry_weights"].keys())
    industry_w = list(dist["industry_weights"].values())
    tiers = list(dist["tier_weights"].keys())
    tier_w = list(dist["tier_weights"].values())
    regions = list(dist["region_weights"].keys())
    region_w = list(dist["region_weights"].values())
    n = int(dist["background_count"])

    pops_by_region: dict[str, list[str]] = {"EMEA": [], "Americas": [], "APAC": []}
    for s in ALL_SITES:
        pops_by_region[s.region].append(s.id)

    out: list[Customer] = []
    for i in range(n):
        industry = rng.choices(industries, weights=industry_w, k=1)[0]
        tier = rng.choices(tiers, weights=tier_w, k=1)[0]
        region = rng.choices(regions, weights=region_w, k=1)[0]
        hq = rng.choice(pops_by_region[region])
        currency = _currency_for_region(region, hq)
        # Background customers get 1–2 secondary POPs ~50% of the time.
        secondaries: tuple[str, ...] = ()
        if rng.random() < 0.55:
            n_sec = rng.choice([1, 2])
            same_region_pops = [p for p in pops_by_region[region] if p != hq]
            if same_region_pops:
                secondaries = tuple(rng.sample(same_region_pops, min(n_sec, len(same_region_pops))))
        out.append(
            Customer(
                id=f"cust-bg-{i+1:05d}",
                name=f"BG Customer {i+1}",
                industry=industry,
                tier=tier,
                region=region,
                currency=currency,
                headquarters_pop=hq,
                contract_years=rng.choice([1, 3, 5]),
                churn_risk=rng.choices(["Low", "Medium", "High"], weights=[7, 2, 1], k=1)[0],
                nps_score=rng.randint(30, 75),
                payment_status=rng.choices(
                    ["current", "30d_overdue", "60d_overdue", "dispute"],
                    weights=[85, 8, 5, 2], k=1
                )[0],
                tickets_last_quarter=rng.randint(0, 25),
                expansion_signals=rng.choice(["low", "medium", "high"]),
                is_anchor=False,
                secondary_pops=secondaries,
            )
        )
    return out


def _currency_for_region(region: Region, hq_pop: str) -> Currency:
    if region == "Americas":
        if hq_pop in {"SAO"}:
            return "USD"
        return "USD"
    if region == "APAC":
        if hq_pop in {"TYO", "OSA"}:
            return "JPY"
        if hq_pop in {"SIN"}:
            return "SGD"
        if hq_pop in {"MEL"}:
            return "AUD"
        return "USD"
    # EMEA
    if hq_pop in {"LON", "MAN", "DUB"}:
        if hq_pop == "DUB":
            return "EUR"
        return "GBP"
    if hq_pop == "ZUR":
        return "CHF"
    return "EUR"


def _pick_product(industry: str, customer_tier: CustomerTier, rng: random.Random) -> str:
    products = all_products()
    if industry in {"telecom_peer"}:
        return "transport_bandwidth"
    sellable_kinds = {
        "mpls_l3vpn", "cloud_connect", "sd_wan",
        "dedicated_internet_access", "carrier_ethernet",
    }
    if industry in {"banking", "insurance", "pharma", "healthcare", "legal"}:
        candidates = [p for p in products if p.kind in sellable_kinds]
    else:
        candidates = [p for p in products if p.kind in sellable_kinds]
    if customer_tier == "premium":
        prem = [p for p in candidates
                if "Premium" in p.family or p.kind in {"mpls_l3vpn", "carrier_ethernet"}]
        if prem:
            candidates = prem
    return rng.choice(candidates).id


def _generate_services_for_customer(
    customer: Customer,
    rng: random.Random,
    service_counter_start: int,
) -> tuple[list[Service], int]:
    services: list[Service] = []
    n = _service_count_for_tier(customer.tier, rng)
    counter = service_counter_start
    constraints = _carrier_constraints_lookup().get(customer.id, CarrierConstraint())
    for _ in range(n):
        product_id = _pick_product(customer.industry, customer.tier, rng)
        product = next(p for p in all_products() if p.id == product_id)
        capacity = rng.choice(list(product.capacity_grid))
        endpoint_a = customer.headquarters_pop
        # Endpoint B picked from product's POP eligibility minus HQ.
        eligible_b = [pop for pop in product.pop_eligibility if pop != endpoint_a]
        endpoint_b = rng.choice(eligible_b) if eligible_b else endpoint_a
        # Schrems II: EU customers can't land services in blocked US cloud zones.
        endpoint_b = _apply_schrems_ii(customer, endpoint_b, eligible_b, rng)
        service_class = _pick_service_class(customer.industry, rng)
        overlay = _pick_overlay(product.kind, service_class, rng)
        activation = date(2022, 1, 1) + timedelta(days=rng.randint(0, 1400))
        end = activation + timedelta(days=customer.contract_years * 365)
        bw_gbps = _parse_tier_to_gbps(capacity.tier)
        sla = _build_sla(customer.tier, rng, customer.is_anchor)
        path_segments = _generate_path_segments(endpoint_a, endpoint_b, bw_gbps, constraints, rng)
        # Stamp DSCP from service class.
        try:
            base = base_class(service_class)  # type: ignore[arg-type]
            dscp_mark = base.dscp_mark
            dscp_value = base.dscp_value
        except KeyError:
            dscp_mark, dscp_value = "DF", 0
        # Stamp overlay DSCP if applicable.
        overlay_dscp_mark, overlay_dscp_value = _overlay_dscp(overlay)
        # Synthesize VRF + RD for L3VPN services.
        vrf_id, rd = _synthesize_vrf_rd(customer.id, product.kind, counter)
        services.append(
            Service(
                id=f"svc-{counter:06d}",
                customer_id=customer.id,
                product_id=product_id,
                service_class=service_class,
                overlay_class=overlay,
                commercial_tier=customer.tier,
                bandwidth_gbps=bw_gbps,
                endpoint_a_pop=endpoint_a,
                endpoint_b_pop=endpoint_b,
                monthly_recurring_charge_eur=capacity.price_eur_month,
                currency=customer.currency,
                activation_date=activation,
                contract_end_date=end,
                contracted_sla=sla,
                dscp_mark=dscp_mark,
                dscp_value=dscp_value,
                overlay_dscp_mark=overlay_dscp_mark,
                overlay_dscp_value=overlay_dscp_value,
                vrf_id=vrf_id,
                route_distinguisher=rd,
                path_segments=path_segments,
                carrier_constraints=constraints,
            )
        )
        counter += 1
    return services, counter


# ── Schrems II + overlay DSCP + VRF/RD helpers ──

_SCHREMS_BLOCKED_POPS = {"NYC", "SFO", "LAX", "CHI", "MIA", "ATL"}
_EU_COUNTRIES = {
    "AT", "BE", "BG", "CY", "CZ", "DE", "DK", "EE", "ES", "FI", "FR",
    "GR", "HR", "HU", "IE", "IT", "LT", "LU", "LV", "MT", "NL", "PL",
    "PT", "RO", "SE", "SI", "SK", "IS", "LI", "NO",
}


def _apply_schrems_ii(customer: Customer, endpoint_b: str,
                      eligible_b: list[str], rng: random.Random) -> str:
    """If customer's HQ country is EU/EEA, prefer non-US endpoint_b."""
    from src.sim.topology.sites import by_id
    try:
        hq = by_id(customer.headquarters_pop)
    except KeyError:
        return endpoint_b
    if hq.country not in _EU_COUNTRIES:
        return endpoint_b
    if endpoint_b not in _SCHREMS_BLOCKED_POPS:
        return endpoint_b
    # Replace with a non-blocked alternative.
    alternates = [p for p in eligible_b if p not in _SCHREMS_BLOCKED_POPS]
    return rng.choice(alternates) if alternates else endpoint_b


_OVERLAY_DSCP: dict[str, tuple[str, int]] = {
    "cloud_connect_premium": ("AF31", 26),
    "business_talk_voice":   ("EF", 46),
    "iot_telemetry":         ("AF11", 10),
    "regulatory_sovereign":  ("AF31", 26),
}


def _overlay_dscp(overlay: str | None) -> tuple[str, int]:
    if overlay and overlay in _OVERLAY_DSCP:
        return _OVERLAY_DSCP[overlay]
    return ("", 0)


def _synthesize_vrf_rd(customer_id: str, product_kind: str, svc_counter: int
                        ) -> tuple[str, str]:
    """Synthesize per-customer VRF id + route distinguisher.

    Real OBS AS5511 RDs follow <ASN>:<unique-id> format.
    Only L3VPN-ish products get VRFs; others get empty strings.
    """
    if product_kind not in {"mpls_l3vpn", "carrier_ethernet"}:
        return ("", "")
    cust_short = customer_id.replace("cust-", "")
    vrf_id = f"VRF-{cust_short}"
    rd = f"5511:{svc_counter:06d}"
    return (vrf_id, rd)


def _pick_backbone_carrier(
    region_a: str, region_b: str, rng: random.Random,
    must_use: tuple[str, ...], must_avoid: tuple[str, ...],
) -> str:
    """Pick a wholesale carrier respecting customer constraints + regional shares."""
    weights = CARRIER_REGION_WEIGHTS.get(_region_pair_key(region_a, region_b)) or {}
    if not weights:
        return "orange"
    filtered: dict[str, int] = {}
    for c, w in weights.items():
        if must_avoid and c in must_avoid:
            continue
        if must_use and c not in must_use:
            continue
        filtered[c] = w
    if not filtered:
        # Constraints conflict with regional reality — fall back to any allowed wholesale.
        if must_use:
            return rng.choice(list(must_use))
        return rng.choice(list(weights.keys()))
    return rng.choices(list(filtered.keys()), weights=list(filtered.values()), k=1)[0]


def _generate_path_segments(
    endpoint_a: str,
    endpoint_b: str,
    bandwidth_gbps: float,
    constraints: CarrierConstraint,
    rng: random.Random,
) -> tuple[PathSegment, ...]:
    """Multi-carrier service path: local_loop_a → metro/backbone → local_loop_b.

    Real reality — e.g. Mumbai to Singapore:
        [jio last-mile → tata international → singtel last-mile]
    """
    site_a = site_by_id(endpoint_a)
    site_b = site_by_id(endpoint_b)
    segments: list[PathSegment] = []

    # Last-mile A — uses the dominant local incumbent of country A
    inc_a = for_country(site_a.country)
    if inc_a:
        # 70% dominant, 30% one of the others (Orange Business sometimes shops around)
        if rng.random() < 0.7:
            local_a = inc_a.dominant
        else:
            others = [p for p in inc_a.providers if p != inc_a.dominant]
            local_a = rng.choice(others) if others else inc_a.dominant
        segments.append(
            PathSegment(
                kind="local_loop_a",
                carrier=local_a,
                from_pop=None,
                to_pop=endpoint_a,
                capacity_gbps=bandwidth_gbps,
                estimated_latency_ms=1.5,  # last-mile typical
            )
        )

    # Middle — backbone or in-country metro
    if endpoint_a == endpoint_b:
        # Single POP — no middle segment (rare for inter-site services).
        pass
    elif site_a.country == site_b.country:
        # In-country metro — Orange or local incumbent in that country
        if inc_a and rng.random() < 0.4:
            mid_carrier = inc_a.dominant
        else:
            mid_carrier = "orange"
        segments.append(
            PathSegment(
                kind="in_country_metro",
                carrier=mid_carrier,
                from_pop=endpoint_a,
                to_pop=endpoint_b,
                capacity_gbps=bandwidth_gbps,
                estimated_latency_ms=4.0,
            )
        )
    else:
        # International backbone — wholesale carrier picked respecting constraints
        bb_carrier = _pick_backbone_carrier(
            site_a.region, site_b.region, rng,
            constraints.must_use, constraints.must_avoid,
        )
        # Rough latency by region pair.
        if site_a.region == site_b.region:
            est_lat = 15.0
        elif {site_a.region, site_b.region} == {"EMEA", "Americas"}:
            est_lat = 85.0
        else:
            est_lat = 180.0
        segments.append(
            PathSegment(
                kind="backbone",
                carrier=bb_carrier,
                from_pop=endpoint_a,
                to_pop=endpoint_b,
                capacity_gbps=bandwidth_gbps,
                estimated_latency_ms=est_lat,
            )
        )

    # Last-mile B
    inc_b = for_country(site_b.country)
    if inc_b and endpoint_a != endpoint_b:
        if rng.random() < 0.7:
            local_b = inc_b.dominant
        else:
            others = [p for p in inc_b.providers if p != inc_b.dominant]
            local_b = rng.choice(others) if others else inc_b.dominant
        segments.append(
            PathSegment(
                kind="local_loop_b",
                carrier=local_b,
                from_pop=endpoint_b,
                to_pop=None,
                capacity_gbps=bandwidth_gbps,
                estimated_latency_ms=1.5,
            )
        )

    return tuple(segments)


def _parse_tier_to_gbps(tier: str) -> float:
    t = tier.lower()
    if "10gbps" in t:
        return 10.0
    if "100gbps" in t:
        return 100.0
    if "200gbps" in t:
        return 200.0
    if "400gbps" in t:
        return 400.0
    if "1gbps" in t:
        return 1.0
    if "100mbps" in t:
        return 0.1
    if "10mbps" in t:
        return 0.01
    # firewall + voice tiers ('standard', 'premium', 'small', etc.) have no bandwidth.
    return 0.0


def generate(seed: int = 42) -> tuple[list[Customer], list[Service]]:
    rng_master = PRNG(seed)
    rng_anchors = rng_master.stream("bss.anchors")
    rng_bg = rng_master.stream("bss.background")
    rng_services = rng_master.stream("bss.services")

    customers = _generate_anchor_customers(rng_anchors)
    customers.extend(_generate_background_customers(rng_bg))

    all_services: list[Service] = []
    counter = 0
    for c in customers:
        svcs, counter = _generate_services_for_customer(c, rng_services, counter)
        all_services.extend(svcs)
    return customers, all_services


__all__ = [
    "INDUSTRY_PREFERRED_CLASSES",
    "generate",
]
