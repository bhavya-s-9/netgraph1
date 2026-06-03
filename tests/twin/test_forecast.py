"""Forecast slope + breach prediction tests (synthetic mode)."""

from __future__ import annotations

import pytest

from src.twin.forecast import (
    forecast_synthetic,
    linregress,
    project_breach,
    recommend,
)


@pytest.mark.fast
def test_linregress_perfect_line() -> None:
    xs = [0.0, 1.0, 2.0, 3.0, 4.0]
    ys = [10.0, 12.0, 14.0, 16.0, 18.0]
    slope, intercept, r2 = linregress(xs, ys)
    assert abs(slope - 2.0) < 1e-9
    assert abs(intercept - 10.0) < 1e-9
    assert abs(r2 - 1.0) < 1e-9


@pytest.mark.fast
def test_project_breach_eta() -> None:
    will, eta = project_breach(current_value=50.0, slope_per_hour=5.0,
                               threshold_pct=85.0)
    assert will is True
    assert eta is not None
    assert abs(eta - 7.0) < 0.01


@pytest.mark.fast
def test_project_breach_flat_line() -> None:
    will, eta = project_breach(current_value=50.0, slope_per_hour=0.0)
    assert will is False
    assert eta is None


@pytest.mark.fast
def test_project_breach_already_breached() -> None:
    will, eta = project_breach(current_value=90.0, slope_per_hour=1.0,
                               threshold_pct=85.0)
    assert will is True
    assert eta == 0.0


@pytest.mark.fast
def test_recommend_action() -> None:
    assert recommend(50.0, 0.0, will_breach=False) == "no_action"
    assert recommend(80.0, 10.0, will_breach=True) == "expand_capacity"
    assert recommend(80.0, 3.0, will_breach=True) == "re_engineer_traffic"
    assert recommend(80.0, 1.5, will_breach=True) == "redistribute_services"
    assert recommend(80.0, 0.5, will_breach=True) == "schedule_maintenance"


@pytest.mark.fast
def test_forecast_synthetic_breach_in_days() -> None:
    f = forecast_synthetic(
        device="X", metric="cpu_pct",
        current_value=40.0,
        slope_per_hour=0.5,
        threshold_pct=85.0,
    )
    assert f.will_breach is True
    assert f.eta_hours is not None
    assert f.eta_iso is not None
    # 45 percentage points / 0.5 per hour = 90 hours = 3.75 days
    assert abs(f.eta_hours - 90.0) < 1.0
    assert f.recommended_action in ("schedule_maintenance", "redistribute_services")
