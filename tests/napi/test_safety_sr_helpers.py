"""Iter 6.8 SR safety helper tests.

Verifies fail-closed semantics + happy-path resolution of the 10 SR /
FlexAlgo helper functions wired in `src/napi/safety/functions.py` to
satisfy Side A's pre-staged constraints in
`src/napi/safety/constraints.yaml` § SR/FlexAlgo intents.
"""

from __future__ import annotations

import pytest

from src.napi.safety.functions import (
    FUNCTIONS,
    all_sids_resolvable,
    creates_alt_path_via_other_algo,
    flex_algo_member_count,
    revenue_at_risk_for_policy,
    sid_collision_detected,
    sr_policies_using_flex_algo,
    sr_policy_backup_state,
    sr_policy_candidate_path_count,
    sr_policy_carries_customer_service,
    sr_policy_is_last_path_for_service,
)


# ---- registry --------------------------------------------------------


@pytest.mark.fast
def test_all_sr_helpers_registered_in_FUNCTIONS() -> None:
    for name in (
        "all_sids_resolvable",
        "sid_collision_detected",
        "flex_algo_member_count",
        "sr_policies_using_flex_algo",
        "creates_alt_path_via_other_algo",
        "sr_policy_carries_customer_service",
        "sr_policy_is_last_path_for_service",
        "revenue_at_risk_for_policy",
        "sr_policy_candidate_path_count",
        "sr_policy_backup_state",
    ):
        assert name in FUNCTIONS


# ---- all_sids_resolvable --------------------------------------------


@pytest.mark.fast
def test_all_sids_resolvable_true_when_all_in_db() -> None:
    device = {"sr_db": [16001, 16002, 16003]}
    assert all_sids_resolvable(device, [16001, 16002]) is True


@pytest.mark.fast
def test_all_sids_resolvable_false_when_any_missing() -> None:
    device = {"sr_db": [16001]}
    assert all_sids_resolvable(device, [16001, 16002]) is False


@pytest.mark.fast
def test_all_sids_resolvable_fail_closed_no_context() -> None:
    assert all_sids_resolvable(None, [16001]) is False
    assert all_sids_resolvable({}, [16001]) is False


# ---- sid_collision_detected -----------------------------------------


@pytest.mark.fast
def test_sid_collision_detected_true_when_overlap() -> None:
    device = {"sr_collisions": [16002]}
    assert sid_collision_detected(device, [16001, 16002, 16003]) is True


@pytest.mark.fast
def test_sid_collision_detected_false_when_clean() -> None:
    device = {"sr_collisions": []}
    assert sid_collision_detected(device, [16001, 16002]) is False


# ---- flex_algo / sr_policies_using ----------------------------------


@pytest.mark.fast
def test_flex_algo_member_count_reads_bound_context() -> None:
    ctx = {"members_count": 7}
    assert flex_algo_member_count(ctx) == 7
    assert flex_algo_member_count(None) == 0


@pytest.mark.fast
def test_sr_policies_using_flex_algo_reads_bound_context() -> None:
    ctx = {"policies_count": 3}
    assert sr_policies_using_flex_algo(ctx) == 3
    assert sr_policies_using_flex_algo(None) == 0


@pytest.mark.fast
def test_creates_alt_path_via_other_algo_fail_closed() -> None:
    assert creates_alt_path_via_other_algo(None, 129) is False
    assert creates_alt_path_via_other_algo({}, 129) is False
    assert creates_alt_path_via_other_algo({"alt_path_via_other_algo": True}, 129) is True


# ---- sr_policy_carries_customer_service -----------------------------


@pytest.mark.fast
def test_carries_customer_service_via_carriers_set() -> None:
    device = {"policies_carrying_customers": {"srp-PAR-LON-001"}}
    assert sr_policy_carries_customer_service(device, "srp-PAR-LON-001") is True
    assert sr_policy_carries_customer_service(device, "srp-other") is False


@pytest.mark.fast
def test_carries_customer_service_via_policies_dict() -> None:
    device = {
        "sr_policies": {
            "srp-x": {"customer_services_count": 2},
            "srp-y": {"customer_services_count": 0},
        },
    }
    assert sr_policy_carries_customer_service(device, "srp-x") is True
    assert sr_policy_carries_customer_service(device, "srp-y") is False


# ---- sr_policy_is_last_path_for_service -----------------------------


@pytest.mark.fast
def test_last_path_for_service_fail_closed() -> None:
    """No context → True (blocked_by guard stays armed)."""
    assert sr_policy_is_last_path_for_service(None, "p") is True
    assert sr_policy_is_last_path_for_service({}, "p") is True


@pytest.mark.fast
def test_last_path_for_service_false_when_count_zero() -> None:
    device = {"sr_policies": {"p": {"last_path_for_service_count": 0}}}
    assert sr_policy_is_last_path_for_service(device, "p") is False


@pytest.mark.fast
def test_last_path_for_service_true_when_count_positive() -> None:
    device = {"sr_policies": {"p": {"last_path_for_service_count": 4}}}
    assert sr_policy_is_last_path_for_service(device, "p") is True


# ---- revenue / candidate paths / backup state ----------------------


@pytest.mark.fast
def test_revenue_at_risk_for_policy() -> None:
    device = {"sr_policies": {"p": {"revenue_at_risk": 250000.50}}}
    assert revenue_at_risk_for_policy(device, "p") == 250000.50
    assert revenue_at_risk_for_policy(None, "p") == 0.0


@pytest.mark.fast
def test_sr_policy_candidate_path_count() -> None:
    device = {"sr_policies": {"p": {"candidate_path_count": 3}}}
    assert sr_policy_candidate_path_count(device, "p") == 3
    assert sr_policy_candidate_path_count({}, "p") == 0


@pytest.mark.fast
def test_sr_policy_backup_state_returns_state() -> None:
    device = {"sr_policies": {"p": {"backup_state": "Up"}}}
    assert sr_policy_backup_state(device, "p") == "Up"
    assert sr_policy_backup_state({}, "p") == "Unknown"
    # Non-string backup_state must coerce to Unknown rather than leak.
    bad = {"sr_policies": {"p": {"backup_state": 1}}}
    assert sr_policy_backup_state(bad, "p") == "Unknown"
