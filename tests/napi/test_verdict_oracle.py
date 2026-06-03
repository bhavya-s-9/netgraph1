"""Verdict oracle tests — canonicalisation + scoring."""

from __future__ import annotations

import pytest

from src.verdict_oracle.canonicalisation import (
    canonical_category,
    canonical_hostname,
    canonical_intent,
    canonical_interface,
    intents_equivalent,
)
from src.verdict_oracle.scorer import score


@pytest.mark.fast
def test_canonical_hostname_uppercases_and_strips() -> None:
    assert canonical_hostname("fra-p-01") == "FRA-P-01"
    assert canonical_hostname("  FRA-P-01  ") == "FRA-P-01"
    assert canonical_hostname(None) is None


@pytest.mark.fast
def test_canonical_interface_expands_short_form() -> None:
    assert canonical_interface("Gi0/0/1") == "GigabitEthernet0/0/1"
    assert canonical_interface("ge0/0/1") == "GigabitEthernet0/0/1"
    assert canonical_interface("Te0/1/0") == "TenGigabitEthernet0/1/0"
    assert canonical_interface("Hu1/1/c1") == "HundredGigE1/1/c1"
    assert canonical_interface("BE10") == "Bundle-Ether10"
    assert canonical_interface("po1") == "Port-Channel1"


@pytest.mark.fast
def test_canonical_category_normalises_synonyms() -> None:
    assert canonical_category("fiber") == "Physical"
    assert canonical_category("BGP") == "L3 Routing"
    assert canonical_category("layer 2") == "L2"


@pytest.mark.fast
def test_score_match() -> None:
    ticket = {
        "primary_device": "FRA-P-01",
        "primary_interface": "HundredGigE1/1/c1",
        "fault_category": "Physical",
        "fault_id": "fiber_cut",
        "cleared_by": "napi_action_abc",
    }
    diagnosis = {
        "primary_device": "fra-p-01",
        "primary_interface": "Hu1/1/c1",
        "fault_category": "fiber",
    }
    result = score(ticket=ticket, diagnosis=diagnosis)
    assert result.verdict == "MATCH"


@pytest.mark.fast
def test_score_partial_match() -> None:
    ticket = {
        "primary_device": "FRA-P-01",
        "primary_interface": "HundredGigE1/1/c1",
        "fault_category": "Physical",
        "fault_id": "fiber_cut",
        "cleared_by": "napi_action_abc",
    }
    diagnosis = {
        "primary_device": "FRA-P-01",
        "primary_interface": "WRONG-INTERFACE",
        "fault_category": "Physical",
    }
    result = score(ticket=ticket, diagnosis=diagnosis)
    assert result.verdict == "PARTIAL_MATCH"


@pytest.mark.fast
def test_score_mismatch() -> None:
    ticket = {
        "primary_device": "FRA-P-01",
        "primary_interface": "HundredGigE1/1/c1",
        "fault_category": "Physical",
        "fault_id": "fiber_cut",
        "cleared_by": "napi_action_abc",
    }
    diagnosis = {
        "primary_device": "WRONG-DEVICE",
        "primary_interface": "WRONG-INTERFACE",
        "fault_category": "L3 Routing",
    }
    result = score(ticket=ticket, diagnosis=diagnosis)
    assert result.verdict == "MISMATCH"


@pytest.mark.fast
def test_score_human_approved_when_operator_clears() -> None:
    ticket = {
        "primary_device": "FRA-P-01",
        "cleared_by": "operator_clear",
        "fault_id": "fiber_cut",
        "fault_category": "Physical",
    }
    result = score(ticket=ticket, diagnosis=None)
    assert result.verdict == "HUMAN_APPROVED"


@pytest.mark.fast
def test_score_unverified_on_self_recover() -> None:
    ticket = {
        "primary_device": "FRA-P-01",
        "cleared_by": "self_recover",
        "fault_id": "fiber_cut",
        "fault_category": "Physical",
    }
    result = score(ticket=ticket, diagnosis=None)
    assert result.verdict == "UNVERIFIED"


@pytest.mark.fast
def test_intent_equivalence_optional() -> None:
    # Without intent_equivalence_sets in aliases.yaml, both canonicals
    # return the same string when identical and don't crash.
    assert canonical_intent("traffic_failover") == "traffic_failover"
    assert intents_equivalent("traffic_failover", "traffic_failover")
