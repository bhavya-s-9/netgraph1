"""Fault catalogue validation tests."""

from __future__ import annotations

import pytest

from src.sim.scenarios.loader import all_fault_ids, fault, load_catalogue


@pytest.mark.fast
def test_catalogue_loads() -> None:
    cat = load_catalogue()
    assert cat.version
    assert len(cat.faults) >= 54  # docs say 54-55


@pytest.mark.fast
def test_all_fault_ids_unique() -> None:
    ids = all_fault_ids()
    assert len(ids) == len(set(ids))


@pytest.mark.fast
def test_fiber_cut_present() -> None:
    f = fault("fiber_cut")
    assert f.category == "Physical"
    assert f.primary_alarm.type == "interface_down"


@pytest.mark.fast
def test_amf_overload_5g() -> None:
    f = fault("amf_overload")
    assert f.category == "5G Core"
    assert "ericsson" in f.applicable_vendors


@pytest.mark.fast
def test_lookup_unknown() -> None:
    with pytest.raises(KeyError):
        fault("not_a_real_fault_id_xyz")


@pytest.mark.fast
def test_every_fault_has_description() -> None:
    for f in load_catalogue().faults:
        assert len(f.description) >= 20, f.fault_id


@pytest.mark.fast
def test_recovery_cascade_present() -> None:
    """Every persistent/cascading fault should ship a recovery_cascade."""
    for f in load_catalogue().faults:
        if f.duration_model in ("persistent", "cascading"):
            assert f.recovery_cascade, f.fault_id


@pytest.mark.fast
def test_intent_resolution_or_manual() -> None:
    for f in load_catalogue().faults:
        # Either an intent or explicit manual_escalation; never empty.
        assert f.intent_for_resolution, f.fault_id
