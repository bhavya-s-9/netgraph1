"""Tier × MRC × SLA-tightness weighted blast radius.

Round-5: "touching 1 Auralis VPN > touching 50 background services" — raw
count is misleading. We rank by `tier_weight × monthly_charge × sla_tightness`.
"""

from __future__ import annotations

from dataclasses import dataclass

TIER_WEIGHT: dict[str, float] = {
    "premium": 3.0,
    "anchor": 4.0,
    "enterprise": 2.0,
    "standard": 1.0,
    "background": 0.2,
}


@dataclass(frozen=True, slots=True)
class AffectedService:
    service_id: str
    customer_id: str
    tier: str
    monthly_charge_eur: float
    sla_availability_target: float  # 0.99..0.99999
    service_class: str = "standard"


@dataclass(frozen=True, slots=True)
class BlastEntry:
    service_id: str
    customer_id: str
    tier: str
    score: float
    rank: int


def _sla_tightness(avail: float) -> float:
    """0.99 -> ~1.0, 0.999 -> ~3.0, 0.9999 -> ~10.0; capped at 30."""
    if avail >= 1.0:
        return 30.0
    return min(30.0, 1.0 / max(1e-6, 1 - avail) * 1e-2)


def rank_blast_radius(services: list[AffectedService]) -> list[BlastEntry]:
    scored: list[tuple[float, AffectedService]] = []
    for s in services:
        weight = TIER_WEIGHT.get(s.tier, 1.0)
        tightness = _sla_tightness(s.sla_availability_target)
        score = round(weight * (s.monthly_charge_eur / 1000.0) * tightness, 2)
        scored.append((score, s))
    scored.sort(key=lambda kv: -kv[0])
    return [
        BlastEntry(
            service_id=s.service_id,
            customer_id=s.customer_id,
            tier=s.tier,
            score=sc,
            rank=i + 1,
        )
        for i, (sc, s) in enumerate(scored)
    ]
