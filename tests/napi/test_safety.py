"""Safety evaluator tests."""

from __future__ import annotations

import pytest

from src.napi.safety import evaluate


def _device_ok() -> dict[str, object]:
    return {
        "oper_status": "UP",
        "in_maintenance_window": False,
        "tier": "2",
        "exists": True,
        "unreachable_management": False,
        "alternate_path_count": 2,
        "customer_count": 100,
        "revenue_at_risk": 1000.0,
        "active_situations_on_neighbors": 0,
    }


@pytest.mark.fast
def test_interface_reset_ok() -> None:
    ctx = {
        "device": _device_ok(),
        "interface": {"admin_status": "UP"},
        "confidence": "HIGH",
        "operator": {"role": "operator"},
    }
    result = evaluate(
        "interface_reset",
        params={"device": "PE", "interface": "Gig0/0/1"},
        context=ctx,
    )
    assert result.outcome == "OK"


@pytest.mark.fast
def test_interface_reset_blocked_when_no_alt_paths() -> None:
    ctx = {
        "device": {**_device_ok(), "alternate_path_count": 0},
        "interface": {"admin_status": "UP"},
        "confidence": "HIGH",
        "operator": {"role": "operator"},
    }
    result = evaluate(
        "interface_reset",
        params={"device": "PE", "interface": "Gig0/0/1"},
        context=ctx,
    )
    assert result.outcome == "BLOCKED"
    assert "alternate_paths" in (result.reason or "")


@pytest.mark.fast
def test_universal_blocks_low_confidence() -> None:
    ctx = {
        "device": _device_ok(),
        "interface": {"admin_status": "UP"},
        "confidence": "LOW",
        "operator": {"role": "operator"},
    }
    result = evaluate(
        "interface_reset",
        params={"device": "PE", "interface": "Gig0/0/1"},
        context=ctx,
    )
    assert result.outcome == "BLOCKED"
    assert "confidence" in (result.reason or "")


@pytest.mark.fast
def test_universal_blocks_unreachable_device() -> None:
    ctx = {
        "device": {**_device_ok(), "unreachable_management": True},
        "interface": {"admin_status": "UP"},
        "confidence": "HIGH",
        "operator": {"role": "operator"},
    }
    result = evaluate(
        "interface_reset",
        params={"device": "PE", "interface": "Gig0/0/1"},
        context=ctx,
    )
    assert result.outcome == "BLOCKED"


@pytest.mark.fast
def test_traffic_failover_override_path() -> None:
    """traffic_failover preconditions failing trigger OVERRIDE_REQUIRED when
    `override_allowed: true` is set on the constraint."""
    ctx = {
        "device": _device_ok(),
        "interface": {"current_metric": 100, "utilization_gbps": 5.0},
        "alternate_path": {"spare_capacity_gbps": 0.1},
        "confidence": "HIGH",
        "operator": {"role": "operator"},
    }
    result = evaluate(
        "traffic_failover",
        params={"device": "PE", "interface": "Gig0/0/1", "new_metric": 200},
        context=ctx,
    )
    assert result.outcome in ("OVERRIDE_REQUIRED", "BLOCKED")
