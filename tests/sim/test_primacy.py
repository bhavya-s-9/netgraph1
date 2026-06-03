"""Primacy table tests."""

from __future__ import annotations

import pytest

from src.sim.scenarios.primacy import (
    PRIMACY_TABLE,
    is_recovery,
    primacy_of,
    validate_against_catalogue,
)


@pytest.mark.fast
def test_interface_down_primacy() -> None:
    assert primacy_of("interface_down") == 90


@pytest.mark.fast
def test_transceiver_low_power_higher_than_interface_down() -> None:
    """Per `02-primacy_table.md`: optical degradation preempts L1 loss."""
    assert primacy_of("transceiver_low_power") > primacy_of("interface_down")


@pytest.mark.fast
def test_recovery_alarms_share_primacy_5() -> None:
    for name in ("interface_up", "bgp_established", "service_restored"):
        assert primacy_of(name) == 5
        assert is_recovery(name)


@pytest.mark.fast
def test_unknown_alarm_raises() -> None:
    with pytest.raises(KeyError):
        primacy_of("not_a_real_alarm")


@pytest.mark.fast
def test_primacy_values_in_range() -> None:
    for name, p in PRIMACY_TABLE.items():
        assert 0 <= p <= 100, f"{name}: {p}"


@pytest.mark.fast
def test_catalogue_alarms_all_in_primacy_table() -> None:
    validate_against_catalogue()
