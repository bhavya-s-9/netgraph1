"""MILP upgrade ranker — optimal upgrade subset under a capex budget.

Round-5 Phase 2 acceptance:
  * Capex lead-time bands — cable-station 18-24mo, optical card 3-6mo,
    IP LC swap 4-8wk. Without bands, the "optimal roadmap" is unimplementable.
  * Revenue-protected vs spent ratio — MRC-by-link × churn-risk weighting.

Model: maximize Σ benefit_i × x_i subject to Σ capex_i × x_i ≤ budget,
where benefit_i = revenue_protected_i × churn_risk_i / lead_time_weight_i.

Lead-time bands shift benefit downward — a 24mo cable station gets less
weight than a 4wk LC swap for the same revenue protected, because the
opex bleed during lead-time matters.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from ortools.sat.python import cp_model

LeadTimeBand = Literal["weeks_4_8", "months_3_6", "months_18_24"]


@dataclass(frozen=True, slots=True)
class UpgradeCandidate:
    upgrade_id: str
    link_id: str
    description: str
    capex_eur: float
    revenue_protected_mrc_eur: float    # monthly recurring charge protected
    churn_risk_score: float             # 0..1, customer churn likelihood if unprotected
    lead_time_band: LeadTimeBand
    reliability_uplift: float = 0.0     # change in 1-year failure prob, 0..1


LEAD_TIME_WEIGHT: dict[LeadTimeBand, float] = {
    "weeks_4_8": 1.0,
    "months_3_6": 0.8,
    "months_18_24": 0.4,
}


@dataclass(frozen=True, slots=True)
class UpgradeRoadmap:
    chosen_upgrades: tuple[UpgradeCandidate, ...]
    total_capex_eur: float
    total_revenue_protected_eur: float
    total_benefit_score: float
    budget_eur: float
    rejected_upgrades: tuple[UpgradeCandidate, ...]


def _benefit_score(c: UpgradeCandidate) -> float:
    lt = LEAD_TIME_WEIGHT.get(c.lead_time_band, 0.5)
    return c.revenue_protected_mrc_eur * c.churn_risk_score * lt * 12.0


def solve_upgrade_roadmap(
    candidates: list[UpgradeCandidate],
    *,
    budget_eur: float,
) -> UpgradeRoadmap:
    """0/1 knapsack: maximize Σ benefit × x subject to Σ capex × x ≤ budget."""
    if not candidates:
        return UpgradeRoadmap((), 0.0, 0.0, 0.0, budget_eur, ())
    model = cp_model.CpModel()
    n = len(candidates)
    x = [model.NewBoolVar(f"x_{i}") for i in range(n)]
    # Integer-ise capex to euro cents.
    capex_cents = [int(round(c.capex_eur * 100)) for c in candidates]
    budget_cents = int(round(budget_eur * 100))
    model.Add(sum(capex_cents[i] * x[i] for i in range(n)) <= budget_cents)
    # Scale benefit to int (1 unit = 0.01 EUR/y).
    benefit_int = [int(round(_benefit_score(c) * 100)) for c in candidates]
    model.Maximize(sum(benefit_int[i] * x[i] for i in range(n)))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 5.0
    status = solver.Solve(model)

    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return UpgradeRoadmap((), 0.0, 0.0, 0.0, budget_eur, tuple(candidates))

    chosen = tuple(candidates[i] for i in range(n) if solver.Value(x[i]) == 1)
    rejected = tuple(candidates[i] for i in range(n) if solver.Value(x[i]) == 0)
    return UpgradeRoadmap(
        chosen_upgrades=chosen,
        total_capex_eur=round(sum(c.capex_eur for c in chosen), 2),
        total_revenue_protected_eur=round(
            sum(c.revenue_protected_mrc_eur * 12 for c in chosen), 2
        ),
        total_benefit_score=round(sum(_benefit_score(c) for c in chosen), 2),
        budget_eur=budget_eur,
        rejected_upgrades=rejected,
    )
