"""Reliability projection — Weibull for aging cables, exponential for electronics.

Round-5 Phase 2 acceptance:
  * Explicit MTBF/MTTR hazard function per asset class.
  * Per-cable-type failure-rate priors — aerial 3–5× buried; subsea rare-but-long.
  * Cascade-failure probability — one cable redistributes onto neighbours;
    if neighbours at 70% utilisation they hard-fail.

Models:
  * Buried fibre   — Weibull(β=1.4, η years)     — slow aging
  * Aerial fibre   — Weibull(β=2.0, η/3 years)   — 3-5× higher failure rate
  * Subsea cable   — exponential(λ ≈ 0.05/yr)    — rare but long MTTR
  * Optical card   — exponential(λ ≈ 0.10/yr)
  * Router LC      — exponential(λ ≈ 0.05/yr)

Cascade approximation: for each neighbour link, compute (post-redistribution
utilisation, prob of hard-fail given that utilisation). Sum into cascade
probability.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

import networkx as nx

CableType = Literal[
    "buried_fibre", "aerial_fibre", "subsea", "optical_card", "router_lc"
]

# (beta, eta_years) for Weibull, or ("exp", lambda_per_year) for exponential.
# Per-cable-type Weibull or exponential parameters.
# Aerial η=4 yields ~3-5× the annual failure rate of buried at η=20, β=1.4.
# Subsea exponential λ=0.025/yr — rare but each event lasts weeks.
PRIORS: dict[CableType, tuple[float, ...]] = {
    "buried_fibre": (1.4, 20.0),
    "aerial_fibre": (2.0, 4.0),
    "subsea": ("exp", 0.025),  # type: ignore[dict-item]
    "optical_card": ("exp", 0.10),  # type: ignore[dict-item]
    "router_lc": ("exp", 0.05),  # type: ignore[dict-item]
}

DEFAULT_MTTR_HOURS: dict[CableType, float] = {
    "buried_fibre": 12.0,
    "aerial_fibre": 6.0,
    "subsea": 21 * 24.0,        # 3 weeks
    "optical_card": 8.0,
    "router_lc": 4.0,
}


def _cable_type_for(link: dict) -> CableType:
    if link.get("cable_system_id") and "terrestrial" not in (link.get("cable_system_id") or ""):
        return "subsea"
    if link.get("link_type") == "backbone":
        return "buried_fibre"
    if link.get("link_type") in ("metro", "local_loop"):
        return "buried_fibre"
    if link.get("link_type") == "aggregation":
        return "aerial_fibre"
    return "buried_fibre"


def failure_probability_within(
    horizon_days: float,
    *,
    cable_type: CableType,
    age_years: float | None = None,
) -> float:
    """Probability of at least one failure in `horizon_days` for the asset.

    Weibull CDF: F(t) = 1 - exp(-(t/η)^β)
    Exponential: F(t) = 1 - exp(-λ t)
    """
    prior = PRIORS.get(cable_type)
    if prior is None:
        return 0.0
    horizon_years = horizon_days / 365.25
    if prior[0] == "exp":
        lam = float(prior[1])
        return 1.0 - math.exp(-lam * horizon_years)
    beta, eta = float(prior[0]), float(prior[1])
    age = age_years or 0.0
    # Conditional failure in (age, age+horizon).
    f_age = 1.0 - math.exp(-((age / eta) ** beta))
    f_age_horizon = 1.0 - math.exp(-(((age + horizon_years) / eta) ** beta))
    p = (f_age_horizon - f_age) / max(1e-9, 1.0 - f_age)
    return max(0.0, min(1.0, p))


def projected_annual_downtime_hours(cable_type: CableType) -> float:
    """E[downtime] = MTTR × annual hazard rate.

    Simplified: use the failure-prob-in-1y as hazard rate proxy.
    """
    p = failure_probability_within(365.0, cable_type=cable_type)
    return round(p * DEFAULT_MTTR_HOURS[cable_type], 3)


@dataclass(frozen=True, slots=True)
class LinkReliability:
    link_id: str
    cable_type: CableType
    horizon_days: int
    failure_prob: float
    projected_annual_downtime_hours: float
    cascade_prob: float
    cascade_explanation: str


def cascade_probability(
    g: nx.MultiGraph,
    link_id: str,
    *,
    cascade_threshold_pct: float = 70.0,
    utilisation_fn=None,
) -> tuple[float, str]:
    """Estimate cascade-failure probability.

    `utilisation_fn(link_id) -> 0..100` returns current utilisation. If absent
    we use a hash-stable proxy from `src.twin.store.link_view` so tests work
    without a historian.

    Approach: locate the failed link, find its parallel + adjacent backbone
    links (same endpoint set), and check whether their post-redistribution
    utilisation would cross the cascade threshold.
    """
    # Locate the failed link.
    a: str | None = None
    b: str | None = None
    failed_capacity: float = 0.0
    for u, v, attrs in g.edges(data=True):
        if attrs.get("link_id") == link_id:
            a, b = u, v
            failed_capacity = float(attrs.get("capacity_gbps", 0.0))
            break
    if a is None or b is None:
        return 0.0, "link not found"

    # Find peer links (a's edges and b's edges, excluding the failed one).
    peers: list[tuple[str, float]] = []
    for nbr in (a, b):
        for _u, _v, attrs in g.edges(nbr, data=True):
            lid = attrs.get("link_id")
            if lid == link_id or lid is None:
                continue
            peers.append((str(lid), float(attrs.get("capacity_gbps", 0.0))))

    if not peers:
        return 0.0, "no peer links to absorb redistributed traffic"

    if utilisation_fn is None:
        from src.twin.store.link_view import _deterministic_utilization
        utilisation_fn = lambda lid: _deterministic_utilization(lid, 0)  # noqa: E731

    # Audit gap #6: only peers with non-zero capacity actually participate in
    # the redistribution. Counting skipped (zero-cap) peers in the denominator
    # artificially lowered the cascade probability.
    eligible_peers = [(lid, cap) for lid, cap in peers if cap > 0]
    if not eligible_peers:
        return 0.0, "no eligible (non-zero-capacity) peers to absorb traffic"

    diverted_per_peer = (failed_capacity * 0.7) / len(eligible_peers)
    hard_fail_count = 0
    for lid, peer_cap in eligible_peers:
        util_now = float(utilisation_fn(lid))
        added_pct = (diverted_per_peer / peer_cap) * 100.0
        new_util = util_now + added_pct
        if new_util >= cascade_threshold_pct:
            hard_fail_count += 1
    cascade = hard_fail_count / len(eligible_peers)
    return cascade, (
        f"{hard_fail_count}/{len(eligible_peers)} eligible peer links would exceed "
        f"{cascade_threshold_pct}% utilisation post-redistribution"
    )


def project_reliability(
    g: nx.MultiGraph,
    link_id: str,
    *,
    horizon_days: int = 90,
) -> LinkReliability | None:
    for _, _, attrs in g.edges(data=True):
        if attrs.get("link_id") == link_id:
            link = attrs
            break
    else:
        return None
    cable_type = _cable_type_for(link)
    f_prob = failure_probability_within(horizon_days, cable_type=cable_type)
    annual_downtime = projected_annual_downtime_hours(cable_type)
    cascade_p, cascade_why = cascade_probability(g, link_id)
    return LinkReliability(
        link_id=link_id,
        cable_type=cable_type,
        horizon_days=horizon_days,
        failure_prob=round(f_prob, 6),
        projected_annual_downtime_hours=annual_downtime,
        cascade_prob=round(cascade_p, 4),
        cascade_explanation=cascade_why,
    )
