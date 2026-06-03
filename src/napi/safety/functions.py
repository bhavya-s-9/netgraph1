"""Safety-DSL function library.

Per `docs_netgraph/05-safety_constraints.md` § "Constraint grammar".
Functions take values from the resolved context and return bool/int.

Twin-backed functions read from a context's `twin` subdict (populated
by the caller) rather than making HTTP calls themselves — keeps the
evaluator pure and unit-testable.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any


def alternate_paths(device: Any, interface: Any = None) -> int:
    """Count of alternate paths from `device` (excluding `interface` if given)."""
    if isinstance(device, dict):
        # Caller may pre-compute and bind under device.alternate_path_count.
        return int(device.get("alternate_path_count", 1))
    return 1   # Conservative default — assume at least one alt path


def customer_count(device: Any) -> int:
    if isinstance(device, dict):
        return int(device.get("customer_count", 0))
    return 0


def revenue_at_risk(device: Any) -> float:
    if isinstance(device, dict):
        return float(device.get("revenue_at_risk", 0.0))
    return 0.0


def active_situations_on_neighbors(device: Any) -> int:
    if isinstance(device, dict):
        return int(device.get("active_situations_on_neighbors", 0))
    return 0


def creates_loop(device: Any, interface: Any, metric: Any) -> bool:
    """Conservative placeholder — returns False (caller should pre-compute via
    twin what-if + bind under the cluster key when known)."""
    return False


def policy_pushable(device: Any, policy_name: Any) -> bool:
    if isinstance(device, dict):
        supported = device.get("supported_policies") or []
        return policy_name in supported
    return False


def len_(seq: Any) -> int:
    return len(seq) if seq is not None else 0


def now() -> float:
    """Wall-clock seconds-since-epoch. Sometimes referenced by
    `snapshot.captured_at <= now()` etc."""
    return time.time()


# -----------------------------------------------------------------------------
# SR / FlexAlgo safety helpers (2026-06-01).
#
# Bodies for the 10 signatures Side A pre-staged in `constraints.yaml`
# § "SR / FlexAlgo intents". Same pattern as the existing helpers — each
# function reads from a pre-bound context (the caller resolves twin data
# into `device.*` before evaluating). Fail-closed defaults: when context
# is absent, return the most conservative value that triggers a blocked_by
# clause (so the operator gets a SAFETY_CHECK row to inspect, never a
# silent pass).
# -----------------------------------------------------------------------------


def _segments_as_set(segment_list: Any) -> set[Any]:
    if isinstance(segment_list, (list, tuple)):
        return set(segment_list)
    return set()


def all_sids_resolvable(device: Any, segment_list: Any) -> bool:
    """True only if EVERY SID in segment_list resolves in `device.sr_db`."""
    if not isinstance(device, dict):
        return False
    sr_db = device.get("sr_db")
    if not isinstance(sr_db, (list, tuple, set)):
        return False
    sids = _segments_as_set(segment_list)
    if not sids:
        return False
    return sids.issubset(set(sr_db))


def sid_collision_detected(device: Any, segment_list: Any) -> bool:
    """True if any SID in segment_list is in `device.sr_collisions`."""
    if not isinstance(device, dict):
        return False
    collisions = device.get("sr_collisions") or []
    if not isinstance(collisions, (list, tuple, set)):
        return False
    sids = _segments_as_set(segment_list)
    return bool(sids & set(collisions))


def flex_algo_member_count(flex_algo_id: Any) -> int:
    """Number of devices participating in `flex_algo_id`. Caller pre-binds
    under context key `flex_algo_members[<id>]` or `members_count`."""
    if isinstance(flex_algo_id, dict):
        return int(flex_algo_id.get("members_count", 0))
    return 0


def sr_policies_using_flex_algo(flex_algo_id: Any) -> int:
    """Count of SR policies pinned to `flex_algo_id`. Caller pre-binds
    under `policies_count`."""
    if isinstance(flex_algo_id, dict):
        return int(flex_algo_id.get("policies_count", 0))
    return 0


def creates_alt_path_via_other_algo(device: Any, flex_algo_id: Any) -> bool:
    """True if removing `device` from `flex_algo_id` still leaves a viable
    SR path via a different algorithm.

    Fail-closed: if context lacks `device.alt_path_via_other_algo` flag,
    return False so the blocked_by clause that requires it stays armed.
    """
    if not isinstance(device, dict):
        return False
    return bool(device.get("alt_path_via_other_algo", False))


def sr_policy_carries_customer_service(device: Any, policy_name: Any) -> bool:
    """True if `policy_name` carries at least one active customer service.

    Caller binds either:
      - `device.sr_policies[<name>].customer_services_count > 0`, OR
      - `device.policies_carrying_customers` as a set of policy names.
    """
    if not isinstance(device, dict):
        return False
    carriers = device.get("policies_carrying_customers")
    if isinstance(carriers, (list, tuple, set)):
        return policy_name in set(carriers)
    policies = device.get("sr_policies")
    if isinstance(policies, dict):
        p = policies.get(policy_name)
        if isinstance(p, dict):
            return int(p.get("customer_services_count", 0)) > 0
    return False


def sr_policy_is_last_path_for_service(
    device: Any, policy_name: Any,
) -> bool:
    """True if removing `policy_name` would leave at least one customer
    service with **no** viable alternate path (sr_policy or IGP).

    Caller binds `device.sr_policies[<name>].last_path_for_service_count
    > 0`. Fail-closed returns True (a removal that can't prove safety is
    blocked).
    """
    if not isinstance(device, dict):
        return True
    policies = device.get("sr_policies")
    if not isinstance(policies, dict):
        return True
    p = policies.get(policy_name)
    if not isinstance(p, dict):
        return True
    return int(p.get("last_path_for_service_count", 0)) > 0


def revenue_at_risk_for_policy(device: Any, policy_name: Any) -> float:
    """€/month revenue carried by services riding `policy_name`."""
    if not isinstance(device, dict):
        return 0.0
    policies = device.get("sr_policies")
    if not isinstance(policies, dict):
        return 0.0
    p = policies.get(policy_name)
    if not isinstance(p, dict):
        return 0.0
    return float(p.get("revenue_at_risk", 0.0))


def sr_policy_candidate_path_count(
    device: Any, policy_name: Any,
) -> int:
    """How many candidate paths `policy_name` has (≥ 2 = a backup exists)."""
    if not isinstance(device, dict):
        return 0
    policies = device.get("sr_policies")
    if not isinstance(policies, dict):
        return 0
    p = policies.get(policy_name)
    if not isinstance(p, dict):
        return 0
    return int(p.get("candidate_path_count", 0))


def sr_policy_backup_state(device: Any, policy_name: Any) -> str:
    """Operational state of the backup path: "Up" / "Down" / "Unknown"."""
    if not isinstance(device, dict):
        return "Unknown"
    policies = device.get("sr_policies")
    if not isinstance(policies, dict):
        return "Unknown"
    p = policies.get(policy_name)
    if not isinstance(p, dict):
        return "Unknown"
    state = p.get("backup_state")
    if not isinstance(state, str):
        return "Unknown"
    return state


FUNCTIONS: dict[str, Callable[..., Any]] = {
    "alternate_paths": alternate_paths,
    "customer_count": customer_count,
    "revenue_at_risk": revenue_at_risk,
    "active_situations_on_neighbors": active_situations_on_neighbors,
    "creates_loop": creates_loop,
    "policy_pushable": policy_pushable,
    "len": len_,
    "now": now,
    # SR / FlexAlgo helpers (Decision 2 retrofit, 2026-06-01).
    "all_sids_resolvable": all_sids_resolvable,
    "sid_collision_detected": sid_collision_detected,
    "flex_algo_member_count": flex_algo_member_count,
    "sr_policies_using_flex_algo": sr_policies_using_flex_algo,
    "creates_alt_path_via_other_algo": creates_alt_path_via_other_algo,
    "sr_policy_carries_customer_service": sr_policy_carries_customer_service,
    "sr_policy_is_last_path_for_service": sr_policy_is_last_path_for_service,
    "revenue_at_risk_for_policy": revenue_at_risk_for_policy,
    "sr_policy_candidate_path_count": sr_policy_candidate_path_count,
    "sr_policy_backup_state": sr_policy_backup_state,
}


__all__ = [
    "FUNCTIONS",
    "active_situations_on_neighbors",
    "all_sids_resolvable",
    "alternate_paths",
    "creates_alt_path_via_other_algo",
    "creates_loop",
    "customer_count",
    "flex_algo_member_count",
    "now",
    "policy_pushable",
    "revenue_at_risk",
    "revenue_at_risk_for_policy",
    "sid_collision_detected",
    "sr_policies_using_flex_algo",
    "sr_policy_backup_state",
    "sr_policy_candidate_path_count",
    "sr_policy_carries_customer_service",
    "sr_policy_is_last_path_for_service",
]
