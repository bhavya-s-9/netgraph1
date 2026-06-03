"""Iter 7.6 Wiki Maintainer promotion + tier logic tests.

The git-writing half is exercised separately by `scripts/seed_wiki.py`
integration; these tests focus on the pure-logic core (promotion gate
+ tier transitions) so they run anywhere.
"""

from __future__ import annotations

import pytest

from src.agents.wiki_maintainer.promotion import (
    DECAY_ARCHIVE_THRESHOLD,
    DECAY_DEMOTE_THRESHOLD,
    RECONFIRM_TO_VERIFIED,
    evaluate_promotion_gate,
    maybe_demote_tier,
    maybe_promote_tier,
)


# ---- gate ------------------------------------------------------------


def _good_situation(**overrides) -> dict:
    base = {
        "status": "CLOSED",
        "confidence_at_close": "HIGH",
        "verdict": "MATCH",
        "napi_actions": [{"graded_status": "VALID"}],
        "twin_reconverged_within_sla": True,
        "rollback_count": 0,
        "safety_override_count": 0,
    }
    base.update(overrides)
    return base


@pytest.mark.fast
def test_gate_passes_for_clean_match() -> None:
    decision = evaluate_promotion_gate(_good_situation())
    assert decision.eligible is True
    assert decision.gate == "ok"


@pytest.mark.fast
def test_gate_passes_for_human_approved() -> None:
    decision = evaluate_promotion_gate(_good_situation(verdict="HUMAN_APPROVED"))
    assert decision.eligible is True


@pytest.mark.fast
def test_gate_rejects_open_situation() -> None:
    d = evaluate_promotion_gate(_good_situation(status="PROMOTED"))
    assert d.eligible is False
    assert d.gate == "not_closed"


@pytest.mark.fast
def test_gate_rejects_low_confidence() -> None:
    d = evaluate_promotion_gate(_good_situation(confidence_at_close="MEDIUM"))
    assert d.eligible is False
    assert d.gate == "low_confidence"


@pytest.mark.fast
def test_gate_rejects_mismatch_verdict() -> None:
    d = evaluate_promotion_gate(_good_situation(verdict="MISMATCH"))
    assert d.eligible is False
    assert d.gate == "verdict_failed"


@pytest.mark.fast
def test_gate_rejects_invalid_action() -> None:
    d = evaluate_promotion_gate(_good_situation(
        napi_actions=[
            {"graded_status": "VALID"},
            {"graded_status": "INVALID", "intent": "interface_shutdown"},
        ],
    ))
    assert d.eligible is False
    assert d.gate == "invalid_napi_action"


@pytest.mark.fast
def test_gate_rejects_no_reconvergence() -> None:
    d = evaluate_promotion_gate(
        _good_situation(twin_reconverged_within_sla=False),
    )
    assert d.eligible is False
    assert d.gate == "twin_not_reconverged"


@pytest.mark.fast
def test_gate_rejects_rollback() -> None:
    d = evaluate_promotion_gate(_good_situation(rollback_count=1))
    assert d.eligible is False
    assert d.gate == "rollback_occurred"


@pytest.mark.fast
def test_gate_rejects_safety_override() -> None:
    d = evaluate_promotion_gate(_good_situation(safety_override_count=1))
    assert d.eligible is False
    assert d.gate == "safety_override_used"


@pytest.mark.fast
def test_gate_uses_confidence_field_fallback() -> None:
    d = evaluate_promotion_gate({
        **_good_situation(),
        "confidence_at_close": None,
        "confidence": "HIGH",
    })
    assert d.eligible is True


# ---- tier transitions ------------------------------------------------


@pytest.mark.fast
def test_promote_provisional_to_verified_at_threshold() -> None:
    assert maybe_promote_tier("provisional", RECONFIRM_TO_VERIFIED) == "verified"


@pytest.mark.fast
def test_no_promotion_below_threshold() -> None:
    assert maybe_promote_tier("provisional", RECONFIRM_TO_VERIFIED - 1) == "provisional"


@pytest.mark.fast
def test_no_auto_promote_to_golden() -> None:
    """Golden is operator-only per 07-wiki_spec.md."""
    assert maybe_promote_tier("verified", 100) == "verified"


@pytest.mark.fast
def test_demotion_at_decay_threshold() -> None:
    assert maybe_demote_tier("verified", DECAY_DEMOTE_THRESHOLD) == "provisional"
    assert maybe_demote_tier("verified", DECAY_DEMOTE_THRESHOLD - 0.01) == "verified"


@pytest.mark.fast
def test_archive_at_high_decay() -> None:
    assert maybe_demote_tier("verified", DECAY_ARCHIVE_THRESHOLD) == "archive"
    assert maybe_demote_tier("provisional", DECAY_ARCHIVE_THRESHOLD) == "archive"


@pytest.mark.fast
def test_golden_never_decays() -> None:
    """Golden tier never demoted by decay per 07-wiki_spec.md."""
    assert maybe_demote_tier("golden", 0.99) == "golden"
    assert maybe_demote_tier("golden", 0.5) == "golden"
