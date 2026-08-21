"""Intent executor — the orchestrator that turns an approved intent into a
verified, possibly-rolled-back push.

Flow:
  1. validate intent shape (intent_schema.validate_intent)
  2. verify-and-claim HITL approval token atomically (scope + role + expiry +
     mark consumed in one step so a concurrent execute can't double-spend)
  3. resolve affected devices + per-device vendor
  4. run 7 safety gates — refuse on any fail
  5. snapshot every affected device (real per-device vendor) → freeze-point
  6. render bundles per vendor
  7. push bundles via SimPushDriver (v2) or NSO/vManage (v3), wrapped in
     asyncio.to_thread so v3's blocking RESTCONF calls don't stall the loop
  8. run health verification (5–10 min window, regression rules)
  9. on regression: validate + run the agent-supplied rollback intent under
     the SAME change_id lock. On rollback failure or empty render, mark
     rollback_failed and leave the freeze-point as the escape hatch.
 10. on partial push (apply errored mid-stream): SKIP the rollback intent
     (it would undo ops that were never applied) and mark rollback_failed,
     pointing the operator at the freeze-point.
 11. on success: mark push succeeded (token already consumed at step 2)
 12. every step writes to the change-state store with the tenant_id from
     the request, so list/get filter by tenant correctly.
"""

from __future__ import annotations

import asyncio
import contextlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from src.napi.read.drivers import build_default_registry
from src.napi.read.snapshot import SnapshotService, SnapshotStore
from src.napi.write.approval_token import SCOPE_BY_INTENT_KIND
from src.napi.write.approval_token import store as token_store
from src.napi.write.change_state_store import (
    DevicePushResult,
    PushRecord,
)
from src.napi.write.change_state_store import store as change_state_store
from src.napi.write.health_watcher import (
    VerificationRequest,
    run_verification,
)
from src.napi.write.intent_schema import validate_intent
from src.napi.write.renderer import RenderingError, render
from src.napi.write.renderer.base import affected_devices
from src.napi.write.rollback import make_freeze_point
from src.napi.write.safety_gate import (
    GateContext,
    GateRun,
    run_safety_gates,
)
from src.napi.write.sim_push import ApplyResult, SimPushDriver
from src.napi.write.sim_push import driver as sim_driver


@dataclass(frozen=True, slots=True)
class ExecutionRequest:
    intent: dict[str, Any]
    rollback_intent: dict[str, Any] | None
    change_id: str
    operator: str
    approval_token_id: str
    approval_raw_token: str
    services_to_watch: tuple[str, ...]
    touches_backbone: bool = False
    network_team_approval_id: str | None = None
    nso_sync_state: dict[str, str] | None = None
    overrides: dict[str, str] | None = None
    verification_window_seconds: int = 300
    probe_interval_seconds: int = 30
    degraded_threshold_seconds: int = 120
    degraded_services_threshold: int = 2
    tenant_id: str = "default"


@dataclass(frozen=True, slots=True)
class ExecutionOutcome:
    push_id: str
    state: str
    rollback_push_id: str | None
    gate_run: GateRun
    record: PushRecord


def _new_push_id() -> str:
    return f"psh-{secrets.token_hex(6)}"


def _vendor_for(hostname: str) -> str:
    """Read the device's real vendor from the topology graph. Falls back to
    `cisco_iosxr` only when the node is missing — which would be a manifest
    bug, but we don't want snapshot capture to crash on it."""
    try:
        from src.solver.graph import topology
        g = topology().graph
        if g.has_node(hostname):
            return str(g.nodes[hostname].get("vendor") or "cisco_iosxr")
    except Exception:  # noqa: BLE001 — fallback is safe
        pass
    return "cisco_iosxr"


async def _snapshot_devices(
    devices: tuple[str, ...],
    *,
    push_id: str,
    snapshot_service: SnapshotService,
    tenant_id: str,
) -> list:
    """Capture pre-push config for every target device, tagging the snapshot
    with the device's REAL vendor (so v3 freeze-point restore picks the right
    driver)."""
    snaps = []
    for host in devices:
        snap = await snapshot_service.capture(
            host, vendor=_vendor_for(host),
            reason=f"pre_push:{push_id}",
            tenant_id=tenant_id,
        )
        snaps.append(snap)
    return snaps


async def execute(  # noqa: PLR0915, PLR0912, PLR0911
    req: ExecutionRequest,
    *,
    push_driver: SimPushDriver | None = None,
    snapshot_service: SnapshotService | None = None,
) -> ExecutionOutcome:
    """Run a full forward push. Atomic token claim at step 2 prevents
    concurrent reuse. Partial-push failures abort to the freeze-point
    rather than running the full rollback intent. Verification regressions
    DO run the rollback intent (under the same lock)."""
    pdrv = push_driver or sim_driver()
    snaps_svc = snapshot_service or SnapshotService(
        registry=build_default_registry(),
        store=SnapshotStore(),
    )
    cstore = change_state_store()
    push_id = _new_push_id()

    # 1. Validate intent shape.
    intent = req.intent
    validation = validate_intent(intent)
    if not validation.ok:
        rec = cstore.create(
            push_id=push_id,
            change_id=req.change_id,
            intent_id=str(intent.get("intent_id", "")),
            intent_kind=str(intent.get("intent_kind", "")),
            operator=req.operator,
            state="rejected",
            gate_summary=(("intent_validation", "fail"),),
            intent=intent,
            tenant_id=req.tenant_id,
        )
        return ExecutionOutcome(
            push_id=push_id, state="rejected",
            rollback_push_id=None,
            gate_run=GateRun(results=(), failed=(), overrode=()),
            record=rec,
        )

    # 2. Atomic verify-and-claim HITL approval token. A concurrent execute
    # presenting the same token gets None here because consumed flips on
    # the FIRST successful claim.
    kind = str(intent.get("intent_kind", ""))
    required_scope = SCOPE_BY_INTENT_KIND.get(kind)
    if required_scope is None:
        rec = cstore.create(
            push_id=push_id, change_id=req.change_id,
            intent_id=str(intent.get("intent_id", "")),
            intent_kind=kind, operator=req.operator,
            state="rejected",
            gate_summary=(("approval_scope_unknown", "fail"),),
            intent=intent, tenant_id=req.tenant_id,
        )
        return ExecutionOutcome(
            push_id=push_id, state="rejected",
            rollback_push_id=None,
            gate_run=GateRun(results=(), failed=(), overrode=()),
            record=rec,
        )
    token = token_store().verify_and_claim(
        token_id=req.approval_token_id,
        raw_token=req.approval_raw_token,
        required_scope=required_scope,
        require_network_change_role=req.touches_backbone,
    )
    if token is None:
        rec = cstore.create(
            push_id=push_id, change_id=req.change_id,
            intent_id=str(intent.get("intent_id", "")),
            intent_kind=kind, operator=req.operator,
            state="rejected",
            gate_summary=(("approval_token", "fail"),),
            intent=intent, tenant_id=req.tenant_id,
        )
        return ExecutionOutcome(
            push_id=push_id, state="rejected",
            rollback_push_id=None,
            gate_run=GateRun(results=(), failed=(), overrode=()),
            record=rec,
        )

    # 3 + 4. Resolve devices, build context, run safety gates.
    devices = affected_devices(intent)
    ctx = GateContext(
        intent=intent,
        change_id=req.change_id,
        operator=req.operator,
        affected_devices=devices,
        touches_backbone=req.touches_backbone,
        approval_token=req.approval_token_id,
        network_team_approval_id=req.network_team_approval_id,
        nso_sync_state=req.nso_sync_state or {},
        overrides=req.overrides or {},
    )
    gate_run = run_safety_gates(ctx)
    gate_summary = tuple((r.name, r.status) for r in gate_run.results)
    if not gate_run.push_allowed:
        rec = cstore.create(
            push_id=push_id, change_id=req.change_id,
            intent_id=str(intent.get("intent_id", "")),
            intent_kind=kind, operator=req.operator,
            state="rejected",
            gate_summary=gate_summary,
            intent=intent, tenant_id=req.tenant_id,
        )
        return ExecutionOutcome(
            push_id=push_id, state="rejected",
            rollback_push_id=None,
            gate_run=gate_run, record=rec,
        )

    # Create the push record now that we've passed gates.
    rec = cstore.create(
        push_id=push_id, change_id=req.change_id,
        intent_id=str(intent.get("intent_id", "")),
        intent_kind=kind, operator=req.operator,
        state="accepted", gate_summary=gate_summary, intent=intent,
        tenant_id=req.tenant_id,
    )

    # Audit #2: fire mitigation_proposed BEFORE the push so EP comms can
    # pre-stage customer notification.
    _fire_mitigation_proposed(req, rec, intent_id=str(intent.get("intent_id", "")))
    # Audit #3 + #4: record agent run + chain entry for the accepted state.
    _record_audit_and_drift(req, rec, state="accepted")

    # 5. Snapshot + freeze-point.
    cstore.update(push_id, state="snapshotting")
    snaps = await _snapshot_devices(
        devices, push_id=push_id, snapshot_service=snaps_svc,
        tenant_id=req.tenant_id,
    )
    snap_ids = tuple(s.snapshot_id for s in snaps)
    freeze = make_freeze_point(
        freeze_id=f"frz-{push_id}", push_id=push_id, snapshots=snaps,
        reason=f"pre_push:{push_id}", tenant_id=req.tenant_id,
    )
    cstore.update(push_id, snapshot_ids=snap_ids, freeze_point_id=freeze.freeze_id)

    # 6. Render.
    try:
        bundles = list(render(intent))
    except RenderingError:
        cstore.update(push_id, state="failed")
        rec2 = cstore.get(push_id)
        return ExecutionOutcome(
            push_id=push_id, state="failed", rollback_push_id=None,
            gate_run=gate_run,
            record=rec2 if rec2 else rec,
        )

    # 7. Push bundles — wrapped in to_thread so the v3 NSO/vManage RESTCONF
    # (blocking I/O) doesn't stall the FastAPI event loop.
    cstore.update(push_id, state="pushing")
    apply_results: list[ApplyResult] = await asyncio.to_thread(
        pdrv.apply, bundles, push_id=push_id,
    )
    per_device, push_succeeded = _summarise_apply(apply_results)
    cstore.update(push_id, device_results=tuple(per_device.values()))

    if not push_succeeded:
        # Partial push — apply errored mid-stream. DO NOT run the rollback
        # intent (it would undo operations that were never applied). The
        # freeze-point is the escape hatch; operator must restore manually
        # in v2 / v3 from snapshot_ids.
        cstore.update(push_id, state="rollback_failed")
        rec2 = cstore.get(push_id)
        return ExecutionOutcome(
            push_id=push_id, state="rollback_failed",
            rollback_push_id=None,
            gate_run=gate_run, record=rec2 if rec2 else rec,
        )

    # 8. Verify. Audit 4.2: `run_verification` is async; we `await`
    # directly so its `asyncio.sleep(probe_interval_seconds)` cooperates
    # with the event loop instead of busy-spinning (the pre-fix default
    # `sleep = sleep or (lambda _s: None)` was a no-op).
    cstore.update(push_id, state="verifying")
    verification = await run_verification(VerificationRequest(
        services_to_watch=req.services_to_watch,
        window_seconds=req.verification_window_seconds,
        probe_interval_seconds=req.probe_interval_seconds,
        degraded_threshold_seconds=req.degraded_threshold_seconds,
        degraded_services_threshold=req.degraded_services_threshold,
    ))
    cstore.update(push_id, verification=verification)

    # 9. Regression → run rollback intent. Rollback failure / empty render
    # → freeze-point fallback (rollback_failed).
    if verification.regression_detected:
        rollback_push_id = await _run_rollback(
            req=req, parent_push_id=push_id, push_driver=pdrv,
            reason=verification.regression_reason or "regression",
        )
        rollback_rec = cstore.get(rollback_push_id) if rollback_push_id else None
        if (
            rollback_push_id is None
            or rollback_rec is None
            or rollback_rec.state in ("rollback_failed", "regressed", "failed")
        ):
            cstore.update(push_id, state="rollback_failed",
                          rollback_push_id=rollback_push_id)
            rec2 = cstore.get(push_id)
            return ExecutionOutcome(
                push_id=push_id, state="rollback_failed",
                rollback_push_id=rollback_push_id,
                gate_run=gate_run, record=rec2 if rec2 else rec,
            )
        cstore.update(push_id, state="rolled_back", rollback_push_id=rollback_push_id)
        rec2 = cstore.get(push_id)
        return ExecutionOutcome(
            push_id=push_id, state="rolled_back",
            rollback_push_id=rollback_push_id,
            gate_run=gate_run, record=rec2 if rec2 else rec,
        )

    # 10. Success — token was claimed atomically at step 2, no further
    # consume call needed.
    cstore.update(push_id, state="succeeded")
    rec2 = cstore.get(push_id)
    final_rec = rec2 if rec2 else rec
    _record_audit_and_drift(req, final_rec, state="succeeded",
                            verification=verification)
    _fire_service_restored_for_push(req, intent)
    return ExecutionOutcome(
        push_id=push_id, state="succeeded", rollback_push_id=None,
        gate_run=gate_run, record=final_rec,
    )


def _fire_mitigation_proposed(
    req: ExecutionRequest, rec: PushRecord, *, intent_id: str,
) -> None:
    """Audit #2 — emit_mitigation_proposed before the push lands so EP
    can pre-stage customer comms."""
    from src.twin.outbound.ep_webhooks import emit_mitigation_proposed
    with contextlib.suppress(Exception):  # webhook never blocks executor
        emit_mitigation_proposed(
            service_id=str(req.intent.get("service_id", "")),
            customer_id=str(req.intent.get("customer_id", "")),
            change_id=req.change_id,
            intent_kind=rec.intent_kind,
            summary=f"intent {intent_id}",
            proposed_at=datetime.now(UTC).isoformat(),
        )


def _fire_service_restored_for_push(
    req: ExecutionRequest, intent: dict[str, Any],
) -> None:
    """Audit #2 — emit_service_restored when a mitigation push verifies
    clean. Only fires for service-scoped intents; backbone-only changes
    have no single service_id to report."""
    from src.twin.outbound.ep_webhooks import emit_service_restored
    sid = str(intent.get("service_id", ""))
    if not sid:
        return
    with contextlib.suppress(Exception):
        emit_service_restored(
            service_id=sid,
            customer_id=str(intent.get("customer_id", "")),
            restored_at=datetime.now(UTC).isoformat(),
            duration_seconds=req.verification_window_seconds,
        )


def _record_audit_and_drift(
    req: ExecutionRequest,
    rec: PushRecord,
    *,
    state: str,
    verification: Any = None,
) -> None:
    """Audit #3 + #4 — chain-record every push state transition + sample
    the drift tracker when verification completes."""
    from src.audit.chain import record_napi_write_push
    from src.audit.trust_panel import drift_tracker
    with contextlib.suppress(Exception):
        record_napi_write_push(
            push_id=rec.push_id, change_id=rec.change_id,
            intent_kind=rec.intent_kind, operator_id=req.operator,
            tenant_id=req.tenant_id, state=state,
            gate_summary=list(rec.gate_summary),
            rollback_push_id=rec.rollback_push_id,
        )
    if verification is not None and state == "succeeded":
        with contextlib.suppress(Exception):
            # v2: "actual" recovery is the verification window we ran.
            # When v3 wires real recovery timestamps from probe history,
            # swap to that source.
            actual = (verification.ended_at - verification.started_at).total_seconds()
            drift_tracker().record(
                push_id=rec.push_id, intent_kind=rec.intent_kind,
                predicted_recovery_seconds=float(req.verification_window_seconds),
                actual_recovery_seconds=max(1.0, actual),
            )


def _summarise_apply(
    apply_results: list[ApplyResult],
) -> tuple[dict[str, DevicePushResult], bool]:
    """Reduce per-bundle results to per-device DevicePushResults. A device
    is `success=True` iff every bundle for it was `applied`; a single
    `failed` or `skipped` makes the device unsuccessful so the operator
    sees un-attempted hosts (they were skipped because a prior bundle
    failed)."""
    per_device: dict[str, DevicePushResult] = {}
    push_succeeded = True
    for ar in apply_results:
        host = ar.bundle.hostname
        prev = per_device.get(host)
        bundles_applied = (prev.bundles_applied if prev else 0) + (
            1 if ar.status == "applied" else 0
        )
        ok = ar.status == "applied" and (prev is None or prev.success)
        err_msg: str | None = None
        if ar.status == "failed":
            err_msg = ar.error
        elif ar.status == "skipped":
            err_msg = ar.error or "not attempted — earlier bundle failed"
        elif prev is not None and prev.error:
            err_msg = prev.error
        per_device[host] = DevicePushResult(
            hostname=host, vendor=ar.bundle.vendor,
            bundles_applied=bundles_applied,
            success=ok,
            error=err_msg,
            applied_at=datetime.now(UTC),
        )
        if ar.status in ("failed", "skipped"):
            push_succeeded = False
    return per_device, push_succeeded


async def _run_rollback(  # noqa: PLR0911
    *,
    req: ExecutionRequest,
    parent_push_id: str,
    push_driver: SimPushDriver,
    reason: str,
) -> str | None:
    """Run the agent-supplied rollback intent under the SAME change_id lock
    as the forward push. Validates the rollback shape first (a malformed
    rollback shouldn't crash or render zero bundles silently). Empty render
    or apply failure → rollback_failed."""
    if req.rollback_intent is None:
        return None
    cstore = change_state_store()
    intent = req.rollback_intent
    push_id = _new_push_id()
    # Pre-create the record so the caller has something to look up even
    # if validation fails immediately.
    cstore.create(
        push_id=push_id, change_id=req.change_id,
        intent_id=str(intent.get("intent_id", "")),
        intent_kind=str(intent.get("intent_kind", "rollback_unknown")),
        operator=req.operator,
        state="pushing",
        gate_summary=(
            ("rollback_intent_reason", reason),
            ("rollback_skips_snow_two_person", "override"),
        ),
        intent=intent, tenant_id=req.tenant_id,
    )

    # Validate shape first — malformed rollbacks must fail loud.
    validation = validate_intent(intent)
    if not validation.ok:
        cstore.update(push_id, state="rollback_failed")
        return push_id

    # Audit 4.1: run a SUBSET of the safety gates on rollback. We can't
    # re-run every gate (a regression IS the degraded state, and waiting
    # for fresh SNOW + two-person sign-off during a fire is wrong), but
    # the ones that protect against STOMPING on a concurrent operation
    # must still fire:
    #   - lock_held         — rollback writes the same links; the change_id
    #                         lock must still cover the rollback target set.
    #   - maintenance_window — a window covering the rollback target
    #                         (often the OLD path) means pushing during
    #                         maintenance, which is dangerous.
    #   - nso_sync_state    — refuse direct push if NSO is mid-sync; v3
    #                         picks up the state map from the request.
    # SNOW change_ticket + two_person_rule + network_team_approval +
    # approval_token are SKIPPED — the original forward push already
    # cleared them; demanding fresh evidence during a degraded state
    # would deadlock.
    rollback_ctx = GateContext(
        intent=intent,
        change_id=req.change_id,
        operator=req.operator,
        affected_devices=affected_devices(intent),
        touches_backbone=req.touches_backbone,
        approval_token=req.approval_token_id,
        network_team_approval_id=req.network_team_approval_id,
        nso_sync_state=req.nso_sync_state or {},
        overrides={
            # Auto-override the gates we deliberately skip on rollback.
            "snow_change_ticket": f"rollback:{reason}",
            "two_person_rule": f"rollback:{reason}",
            "network_team_approval": f"rollback:{reason}",
            "approval_token": f"rollback:{reason}",
        },
    )
    rollback_gates = run_safety_gates(rollback_ctx)
    blocking = [
        r for r in rollback_gates.failed
        if r.name in ("lock_held", "maintenance_window", "nso_sync_state")
    ]
    if blocking:
        cstore.update(push_id, state="rollback_failed")
        return push_id

    try:
        bundles = list(render(intent))
    except RenderingError:
        cstore.update(push_id, state="rollback_failed")
        return push_id

    # Zero bundles after a valid intent with operations = render produced
    # nothing for any device. That's not a successful rollback — it's a
    # no-op masquerading as one.
    if not bundles:
        cstore.update(push_id, state="rollback_failed")
        return push_id

    # Reverse order — ingress first on the way back.
    bundles.reverse()
    apply_results = await asyncio.to_thread(
        push_driver.apply, bundles, push_id=push_id,
    )
    any_bad = any(ar.status in ("failed", "skipped") for ar in apply_results)
    if any_bad:
        cstore.update(push_id, state="rollback_failed")
        return push_id
    cstore.update(push_id, state="rolled_back")
    return push_id
