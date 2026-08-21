"""Price-vs-budget evaluator.

Round-5: "feasible AND within budget" vs "feasible BUT requires bundle to
fit budget" is the real pre-sales answer. v2 uses a simple per-Gbps tariff
table; v3 swap is the BSS pricing engine.
"""

from __future__ import annotations

from dataclasses import dataclass

# Per-Gbps monthly recurring charge by service class (EUR), v2 placeholder.
PER_GBPS_MRC_EUR: dict[str, float] = {
    "real_time": 1500.0,
    "business_talk_voice": 1500.0,
    "critical_data": 1200.0,
    "cloud_connect_premium": 1100.0,
    "regulatory_sovereign": 1300.0,
    "business_data": 900.0,
    "iot_telemetry": 200.0,
    "standard": 600.0,
    "best_effort": 300.0,
}


@dataclass(frozen=True, slots=True)
class PriceVerdict:
    estimated_mrc_eur: float
    customer_monthly_budget_eur: float
    fits: bool
    discount_required_pct: float
    bundle_eligible: bool


def evaluate(
    *,
    service_class: str,
    demand_gbps: float,
    customer_monthly_budget_eur: float,
    bundle_eligible: bool = False,
) -> PriceVerdict:
    rate = PER_GBPS_MRC_EUR.get(service_class, 600.0)
    mrc = round(rate * demand_gbps, 2)
    fits = mrc <= customer_monthly_budget_eur
    if fits or customer_monthly_budget_eur <= 0:
        discount = 0.0
    else:
        discount = round(
            100 * (mrc - customer_monthly_budget_eur) / mrc, 2
        )
    return PriceVerdict(
        estimated_mrc_eur=mrc,
        customer_monthly_budget_eur=customer_monthly_budget_eur,
        fits=fits,
        discount_required_pct=discount,
        bundle_eligible=bundle_eligible,
    )
