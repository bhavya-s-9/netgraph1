"""Plan execution orchestrator.

End-to-end: re-evaluate safety (defense-in-depth), snapshot device,
hand commands to driver, confirm via Twin poll, rollback on timeout.

Per `docs_netgraph/05-approval_flow.md` steps 4–6 + Iter 5 decisions
#3 (strict grader), #4 (NetoAI closed-loop poll), #6 (audit via
napi_actions row), #7 (full-device snapshot).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from src.common.logging import logger
from src.napi.confirm import confirm as confirm_postcondition
from src.napi.drivers import get_driver
from src.napi.plans import Plan, get_plan_store, verify_token
from src.napi.safety import evaluate as safety_evaluate
from src.napi.snapshots import capture as snapshot_capture
from src.napi.snapshots import restore as snapshot_restore
from src.napi.snapshots.store import SnapshotRestoreError


class ExecutionError(Exception):
    """Raised when plan execution can't proceed.

    H50: `code` carries a machine-readable identifier the UI maps to a badge.
    Values: plan_state_invalid | safety_blocked_on_reeval | token_invalid.
    """

    def __init__(self, msg: str, *, code: str = "execution_error") -> None:
        super().__init__(msg)
        self.code = code


async def execute_plan(
    plan: Plan,
    *,
    approval_token: str,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Run the plan all the way through to CONFIRMED / ROLLED_BACK."""
    store = get_plan_store()
    if plan.state != "APPROVED":
        raise ExecutionError(
            f"plan not in APPROVED state (current: {plan.state})",
            code="plan_state_invalid",
        )
    if plan.is_expired:
        raise ExecutionError("plan expired", code="plan_state_invalid")
    if plan.approval_token_hash is None or not verify_token(
        approval_token, plan.approval_token_hash,
    ):
        raise ExecutionError("approval token invalid", code="token_invalid")

    # Defense-in-depth safety re-eval — include confidence so the
    # universal `confidence == "LOW"` blocked_by clause can fire.
    safety = safety_evaluate(
        plan.intent, plan.params,
        context={**(plan.safety_result.get("context") or {}), "confidence": plan.confidence},
    )
    if safety.outcome != "OK":
        await store.transition_atomic(
            plan.plan_id, from_state="APPROVED", to_state="SAFETY_BLOCKED",
        )
        raise ExecutionError(
            f"safety re-check blocked: {safety.reason}",
            code="safety_blocked_on_reeval",
        )

    transitioned = await store.transition_atomic(
        plan.plan_id, from_state="APPROVED", to_state="EXECUTING",
        consume_approval_token=True,
        expected_token_hash=plan.approval_token_hash,
    )
    if not transitioned:
        raise ExecutionError("plan transition to EXECUTING failed (race)")

    # Snapshot, then push commands.
    snap = await snapshot_capture(
        plan.device,
        metadata={
            "plan_id": plan.plan_id, "intent": plan.intent,
            "idempotency_key": idempotency_key,
        },
    )
    await store.attach_snapshot_id(plan.plan_id, snap.id)

    driver = get_driver("sim_cli")
    result = await driver.execute(
        device=plan.device, vendor=plan.vendor,
        intent=plan.intent, commands=plan.rendered_commands,
    )
    log = logger.bind(process="napi", plan_id=plan.plan_id)
    if not result.accepted:
        log.warning(
            "driver rejected commands; rolling back",
            status_code=result.status_code, reason=result.reason,
        )
        rollback_outcome = await _safe_rollback(snap.id, log)
        await store.transition_atomic(
            plan.plan_id, from_state="EXECUTING",
            to_state=rollback_outcome["to_state"],
            confirmation_result={
                "outcome": "DRIVER_REJECTED",
                "driver_status": result.status_code,
                "driver_reason": result.reason,
                "rollback": rollback_outcome["rollback"],
            },
        )
        return {
            "plan_id": plan.plan_id, "state": rollback_outcome["to_state"],
            "driver_status": result.status_code, "driver_reason": result.reason,
        }

    log.info("driver accepted; starting confirmation poll")
    confirmation = await confirm_postcondition(
        intent_id=plan.intent, device=plan.device, params=plan.params,
    )
    if confirmation.outcome == "CONVERGED":
        await store.transition_atomic(
            plan.plan_id, from_state="EXECUTING", to_state="CONFIRMED",
            executed_at=datetime.now(tz=UTC),
            confirmation_result={
                "outcome": "CONVERGED",
                "polls": confirmation.polls,
                "elapsed_sec": confirmation.elapsed_sec,
            },
        )
        return {
            "plan_id": plan.plan_id, "state": "CONFIRMED",
            "polls": confirmation.polls,
            "elapsed_sec": confirmation.elapsed_sec,
        }

    log.warning(
        "confirmation TIMEOUT; rolling back",
        polls=confirmation.polls, sla_sec=confirmation.sla_sec,
    )
    rollback_outcome = await _safe_rollback(snap.id, log)
    await store.transition_atomic(
        plan.plan_id, from_state="EXECUTING",
        to_state=rollback_outcome["to_state"],
        confirmation_result={
            "outcome": "TIMEOUT", "polls": confirmation.polls,
            "sla_sec": confirmation.sla_sec,
            "rollback": rollback_outcome["rollback"],
        },
    )
    return {
        "plan_id": plan.plan_id, "state": rollback_outcome["to_state"],
        "outcome": "TIMEOUT", "polls": confirmation.polls,
    }


async def _safe_rollback(snapshot_id: str, log: Any) -> dict[str, Any]:
    """Run snapshot_restore and translate every outcome into a definitive
    plan state. A bare raise here used to leave the plan stuck in
    EXECUTING forever — operators had no path to clean up.

    Returns:
      to_state — ROLLED_BACK on clean restore, ROLLED_BACK_PARTIAL when
        some props pushed but others failed, ROLLBACK_FAILED when the
        rollback itself blew up (e.g. Twin unreachable).
      rollback — the per-property push outcomes for the audit record.
    """
    try:
        rollback = await snapshot_restore(snapshot_id)
        return {"to_state": "ROLLED_BACK", "rollback": rollback}
    except SnapshotRestoreError as exc:
        log.error(
            "rollback partial — some properties failed to push",
            snapshot_id=snapshot_id, pushed=exc.pushed,
        )
        return {
            "to_state": "ROLLED_BACK_PARTIAL",
            "rollback": {"snapshot_id": snapshot_id, "pushed": exc.pushed},
        }
    except Exception as exc:  # noqa: BLE001
        log.error(
            "rollback failed entirely — Twin unreachable or restore raised",
            snapshot_id=snapshot_id, error=str(exc),
        )
        return {
            "to_state": "ROLLBACK_FAILED",
            "rollback": {"snapshot_id": snapshot_id, "error": str(exc)},
        }


__all__ = ["ExecutionError", "execute_plan"]
