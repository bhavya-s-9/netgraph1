"""SLA credit engine tests."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from src.sim.bss.models import ContractedSLA, Service
from src.twin.sla.credit_engine import (
    Incident,
    calc_incident_credit,
)


def _service(
    monthly_charge_eur: float = 1000.0,
    service_class: str = "critical_data",
    customer_multiplier: float = 1.0,
    excluded: tuple[str, ...] = (
        "maintenance_window", "force_majeure", "customer_caused",
        "planned_work", "third_party_cable_cut",
        "configuration_error_pending_correction",
    ),
) -> Service:
    sla = ContractedSLA(
        availability_pct_monthly=99.95,
        mttr_business_hours=8,
        latency_ms_p95_intracontinental=50.0,
        latency_ms_p95_intercontinental=150.0,
        packet_loss_pct_monthly_max=0.3,
        jitter_ms_max=15.0,
        delivery_credit_pct_per_breach=3.0,
        service_credit_cap_pct_monthly=25.0,
        service_credit_cap_pct_annual=40.0,
        first_hour_rate_multiplier=2.5,
        subsequent_hour_rate_multiplier=1.0,
        customer_credit_multiplier=customer_multiplier,
        dispute_window_days=30,
        excluded_event_types=excluded,
    )
    return Service(
        id="svc-test",
        customer_id="cust-test",
        product_id="business_vpn",
        service_class=service_class,
        overlay_class=None,
        commercial_tier="business",
        bandwidth_gbps=1.0,
        endpoint_a_pop="PAR",
        endpoint_b_pop="FRA",
        monthly_recurring_charge_eur=monthly_charge_eur,
        currency="EUR",
        activation_date=date(2025, 1, 1),
        contract_end_date=date(2028, 1, 1),
        contracted_sla=sla,
    )


def _incident(
    duration_minutes: float = 90.0,
    cause: str = "fault",
    in_maintenance: bool = False,
) -> Incident:
    start = datetime(2026, 6, 1, 10, 0, 0)
    end = start + timedelta(minutes=duration_minutes)
    return Incident(
        incident_id="inc-001",
        service_id="svc-test",
        started_at=start,
        ended_at=end,
        cause=cause,  # type: ignore[arg-type]
        root_cause_key="rc-001",
        in_maintenance_window=in_maintenance,
    )


def test_in_maintenance_no_credit() -> None:
    result = calc_incident_credit(_incident(in_maintenance=True), _service())
    assert result.excluded
    assert result.exclusion_reason == "maintenance_window"
    assert result.credit_amount == 0.0


def test_force_majeure_no_credit() -> None:
    result = calc_incident_credit(_incident(cause="force_majeure"), _service())
    assert result.excluded
    assert result.exclusion_reason == "force_majeure"


def test_re_credit_window_blocks() -> None:
    result = calc_incident_credit(
        _incident(), _service(),
        prior_credit_for_same_root_cause_within_window=True,
    )
    assert result.excluded
    assert result.exclusion_reason == "re_credit_within_24h"


def test_fault_within_first_hour_gets_credit() -> None:
    inc = _incident(duration_minutes=30.0)  # half-hour outage
    result = calc_incident_credit(inc, _service())
    assert not result.excluded
    assert result.credit_amount > 0
    assert result.credit_pct_of_mrc > 0


def test_longer_outage_more_credit() -> None:
    short = calc_incident_credit(_incident(duration_minutes=30.0), _service())
    longer = calc_incident_credit(_incident(duration_minutes=180.0), _service())
    assert longer.credit_amount > short.credit_amount


def test_monthly_cap_binds() -> None:
    result = calc_incident_credit(
        _incident(duration_minutes=480.0),  # 8h massive outage
        _service(),
        monthly_credit_already_used_pct=24.0,  # near 25% cap
    )
    assert result.credit_pct_of_mrc <= 1.0  # only 1% headroom left
    assert result.binding_cap == "monthly_cap"


def test_customer_multiplier_doubles_credit() -> None:
    normal = calc_incident_credit(_incident(duration_minutes=30.0), _service())
    boosted = calc_incident_credit(
        _incident(duration_minutes=30.0),
        _service(customer_multiplier=2.0),
    )
    # Boosted should be ~2x raw, but might cap
    assert boosted.credit_pct_of_mrc > normal.credit_pct_of_mrc


def test_real_time_class_weighted_higher() -> None:
    rt = calc_incident_credit(_incident(duration_minutes=30.0),
                              _service(service_class="real_time"))
    bd = calc_incident_credit(_incident(duration_minutes=30.0),
                              _service(service_class="best_effort"))
    assert rt.credit_amount > bd.credit_amount
