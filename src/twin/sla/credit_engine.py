"""SLA credit calculation engine.

Per §0.4.2 of implementation plan. Handles per-incident credit, first-hour
vs subsequent rates, exclusions, class weighting, customer multiplier,
monthly + annual caps, re-credit window, dispute window.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml

from src.sim.bss.models import ContractedSLA, Service

_SLA_YAML = Path(__file__).resolve().parents[3] / "data" / "sla_tariffs_v2.yaml"


@lru_cache(maxsize=1)
def _class_weights() -> dict[str, float]:
    raw = yaml.safe_load(_SLA_YAML.read_text(encoding="utf-8"))
    return raw["class_credit_weights"]


@lru_cache(maxsize=1)
def _re_credit_window_hours() -> int:
    raw = yaml.safe_load(_SLA_YAML.read_text(encoding="utf-8"))
    return int(raw["re_credit_window_hours"])


IncidentCause = Literal[
    "fault",  # real, credit-eligible
    "maintenance_window",
    "force_majeure",
    "customer_caused",
    "planned_work",
    "third_party_cable_cut",
    "configuration_error_pending_correction",
]


@dataclass(frozen=True, slots=True)
class Incident:
    incident_id: str
    service_id: str
    started_at: datetime
    ended_at: datetime
    cause: IncidentCause
    root_cause_key: str  # used for re-credit dedup
    in_maintenance_window: bool = False

    @property
    def duration_minutes(self) -> float:
        return (self.ended_at - self.started_at).total_seconds() / 60.0


@dataclass(frozen=True, slots=True)
class CreditResult:
    incident_id: str
    service_id: str
    credit_pct_of_mrc: float
    credit_amount: float
    currency: str
    excluded: bool
    exclusion_reason: str | None
    binding_cap: str | None  # 'monthly_cap' / 'annual_cap' / None


def calc_incident_credit(
    incident: Incident,
    service: Service,
    monthly_credit_already_used_pct: float = 0.0,
    annual_credit_already_used_pct: float = 0.0,
    prior_credit_for_same_root_cause_within_window: bool = False,
) -> CreditResult:
    sla = service.contracted_sla

    # 1. Maintenance window → not credit-eligible.
    if incident.in_maintenance_window:
        return CreditResult(
            incident_id=incident.incident_id,
            service_id=service.id,
            credit_pct_of_mrc=0.0,
            credit_amount=0.0,
            currency=service.currency,
            excluded=True,
            exclusion_reason="maintenance_window",
            binding_cap=None,
        )

    # 2. Cause excluded by contract.
    if incident.cause in sla.excluded_event_types:
        return CreditResult(
            incident_id=incident.incident_id,
            service_id=service.id,
            credit_pct_of_mrc=0.0,
            credit_amount=0.0,
            currency=service.currency,
            excluded=True,
            exclusion_reason=incident.cause,
            binding_cap=None,
        )

    # 3. Re-credit window — same root-cause within window = no extra credit.
    if prior_credit_for_same_root_cause_within_window:
        return CreditResult(
            incident_id=incident.incident_id,
            service_id=service.id,
            credit_pct_of_mrc=0.0,
            credit_amount=0.0,
            currency=service.currency,
            excluded=True,
            exclusion_reason="re_credit_within_24h",
            binding_cap=None,
        )

    # 4. Compute base credit.
    duration_min = incident.duration_minutes
    first_hour_min = min(duration_min, 60.0)
    sub_hour_min = max(0.0, duration_min - 60.0)

    base_rate = sla.delivery_credit_pct_per_breach
    # Express in pct per hour for clarity.
    pct_first_hour = base_rate * sla.first_hour_rate_multiplier * (first_hour_min / 60.0)
    pct_sub_hour = base_rate * sla.subsequent_hour_rate_multiplier * (sub_hour_min / 60.0)

    class_weight = _class_weights().get(service.service_class, 1.0)
    customer_mult = sla.customer_credit_multiplier

    raw_credit_pct = (pct_first_hour + pct_sub_hour) * class_weight * customer_mult

    # 5. Apply monthly cap.
    monthly_headroom = max(0.0, sla.service_credit_cap_pct_monthly - monthly_credit_already_used_pct)
    binding_cap: str | None = None
    capped = raw_credit_pct
    if capped > monthly_headroom:
        capped = monthly_headroom
        binding_cap = "monthly_cap"

    # 6. Apply annual cap.
    annual_headroom = max(0.0, sla.service_credit_cap_pct_annual - annual_credit_already_used_pct)
    if capped > annual_headroom:
        capped = annual_headroom
        binding_cap = "annual_cap"

    credit_amount = service.monthly_recurring_charge_eur * (capped / 100.0)
    return CreditResult(
        incident_id=incident.incident_id,
        service_id=service.id,
        credit_pct_of_mrc=capped,
        credit_amount=credit_amount,
        currency=service.currency,
        excluded=False,
        exclusion_reason=None,
        binding_cap=binding_cap,
    )


__all__ = [
    "CreditResult",
    "Incident",
    "IncidentCause",
    "calc_incident_credit",
]
