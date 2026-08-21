"""Safety gate — every NAPI-Write push runs through these 7 checks before
a single byte of CLI leaves the host.

Round-5 acceptance (Phase 4, criterion 4.1):
  1. Maintenance-window-active check at push (refuse unless explicit override + reason)
  2. SNOW change ticket integration (refuse if no `change_id` supplied OR ticket not pre-created)
  3. Two-person rule default for P / RR / backbone changes (single-person allowed
     only for PE-level customer-facing changes)
  4. NSO sync-state coordination (refuse direct push if NSO is mid-sync with the target)
  5. Network-team pre-approval gate for backbone (CC-3)
  6. Lock-manager mutual exclusion (no overlapping in-flight change on the same link set)
  7. Approval-token validity (HITL token must be live + not expired + role-bound)

Each gate returns a `GateResult` — pass / fail / override-used. The executor
collects them and refuses the push if ANY of them fail without an explicit
allowed override.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

from src.agents.mitigation.lock_manager import manager as lock_manager
from src.agents.postsales.change_ticket_store import store as change_ticket_store
from src.napi.write.approval_token import store as token_store
from src.napi.write.intent_schema import target_link_ids
from src.twin.store.maintenance import (
    active_windows,
    device_under_maintenance,
    link_under_maintenance,
)

GateStatus = Literal["pass", "fail", "override"]


@dataclass(frozen=True, slots=True)
class GateResult:
    name: str
    status: GateStatus
    detail: str
    override_reason: str | None = None


@dataclass(frozen=True, slots=True)
class GateContext:
    """Per-push context. The executor builds one from the intent + the
    operator's request (change_id, operator id, network-team approval id,
    backbone flag, override flags) before invoking the gate runner."""
    intent: dict[str, Any]
    change_id: str | None
    operator: str | None
    affected_devices: tuple[str, ...]
    touches_backbone: bool
    approval_token: str | None
    network_team_approval_id: str | None
    nso_sync_state: dict[str, str] = field(default_factory=dict)  # hostname → state
    overrides: dict[str, str] = field(default_factory=dict)       # gate_name → reason


# ───────────────────────────── individual gates ───────────────────────────────


def _check_maintenance(ctx: GateContext) -> GateResult:
    """Block iff a maintenance window overlaps a link or device the push
    will MODIFY. Reference-only links (the `from` side of a migrate, the
    `primary_links` referenced by an install_backup_path) do not block —
    moving traffic OFF a link under maintenance is exactly the right move.
    """
    now = datetime.now(UTC).replace(tzinfo=None)
    links = target_link_ids(ctx.intent)
    conflicting: list[str] = []
    for lid in links:
        w = link_under_maintenance(lid, now)
        if w is not None:
            conflicting.append(f"link {lid} → {w.id}")
    for host in ctx.affected_devices:
        w = device_under_maintenance(host, now)
        if w is not None:
            conflicting.append(f"device {host} → {w.id}")
    # If no link- or device-level match but ANY window is active that
    # explicitly names a touched device via its affected_devices, catch it too.
    if not conflicting:
        for w in active_windows(now):
            for host in ctx.affected_devices:
                if host in w.affected_devices:
                    conflicting.append(f"device {host} → {w.id}")
    if not conflicting:
        return GateResult("maintenance_window", "pass",
                          "no active window overlaps the target links/devices")
    reason = ctx.overrides.get("maintenance_window")
    if reason:
        return GateResult(
            "maintenance_window", "override",
            f"active windows overlap ({', '.join(conflicting)}) — override applied",
            override_reason=reason,
        )
    return GateResult(
        "maintenance_window", "fail",
        f"active maintenance window overlaps push targets: {', '.join(conflicting)}",
    )


def _check_snow_change_ticket(ctx: GateContext) -> GateResult:
    if not ctx.change_id:
        return GateResult(
            "snow_change_ticket", "fail",
            "no change_id supplied — SNOW change-ticket pre-creation is mandatory",
        )
    ticket = change_ticket_store().get(ctx.change_id)
    if ticket is None:
        return GateResult(
            "snow_change_ticket", "fail",
            f"change_id {ctx.change_id} not found in SNOW change-ticket store",
        )
    if ticket.state in ("cancelled",):
        return GateResult(
            "snow_change_ticket", "fail",
            f"change_id {ctx.change_id} is in state '{ticket.state}'",
        )
    return GateResult(
        "snow_change_ticket", "pass",
        f"change_id {ctx.change_id} present (state={ticket.state})",
    )


def _check_two_person_rule(ctx: GateContext) -> GateResult:
    """Default: TWO distinct approvers (not the operator) for backbone, P, RR.
    Single-person only on PE-level customer-facing changes flagged
    `touches_backbone=False`. The ticket store already enforces the
    'operator ≠ approver' rule via fully_approved()."""
    if not ctx.change_id:
        return GateResult(
            "two_person_rule", "fail",
            "two-person check needs change_id (no ticket → no approvers)",
        )
    ticket = change_ticket_store().get(ctx.change_id)
    if ticket is None:
        return GateResult(
            "two_person_rule", "fail",
            f"ticket {ctx.change_id} not found",
        )
    # Backbone changes always require two-person regardless of how the ticket
    # was created — this is the gate's last line of defence.
    if ctx.touches_backbone and not ticket.requires_two_person_approval:
        return GateResult(
            "two_person_rule", "fail",
            "ticket flagged single-person but push touches backbone "
            "(P/RR) — needs two distinct approvers",
        )
    if not change_ticket_store().fully_approved(ctx.change_id):
        return GateResult(
            "two_person_rule", "fail",
            "ticket not fully approved — missing approvers (operator never "
            "counts as one)",
        )
    return GateResult("two_person_rule", "pass", "approver quorum satisfied")


def _check_nso_sync_state(ctx: GateContext) -> GateResult:
    """Refuse if any target device is mid-sync with NSO. v2 takes the state
    map from the request (orchestrator can call NSO `get-sync-state` and pass
    it in); v3 will query the NSO REST endpoint directly here."""
    if not ctx.nso_sync_state:
        # No info supplied → fail safe (cannot push if we don't know).
        if not ctx.overrides.get("nso_sync_state"):
            return GateResult(
                "nso_sync_state", "fail",
                "no NSO sync-state information for any target device — "
                "supply nso_sync_state map or override with reason",
            )
        return GateResult(
            "nso_sync_state", "override",
            "no NSO sync-state info but override applied",
            override_reason=ctx.overrides["nso_sync_state"],
        )
    in_sync_states = {"in_sync", "managed_in_sync", "unmanaged"}
    blocked: list[str] = []
    for host in ctx.affected_devices:
        state = ctx.nso_sync_state.get(host, "unknown")
        if state not in in_sync_states:
            blocked.append(f"{host}={state}")
    if blocked:
        return GateResult(
            "nso_sync_state", "fail",
            f"NSO mid-sync on: {', '.join(blocked)} — wait for resync or override",
        )
    return GateResult(
        "nso_sync_state", "pass",
        f"all {len(ctx.affected_devices)} target devices in_sync with NSO",
    )


def _check_network_team_approval(ctx: GateContext) -> GateResult:
    """CC-3: backbone changes need Network-team pre-approval, distinct from
    HITL and SNOW. Non-backbone changes pass automatically."""
    if not ctx.touches_backbone:
        return GateResult(
            "network_team_approval", "pass",
            "change does not touch backbone — Network-team gate skipped",
        )
    if not ctx.network_team_approval_id:
        return GateResult(
            "network_team_approval", "fail",
            "backbone change requires a Network-team approval id (CC-3)",
        )
    return GateResult(
        "network_team_approval", "pass",
        f"Network-team approval {ctx.network_team_approval_id} recorded",
    )


def _check_lock(ctx: GateContext) -> GateResult:
    """Lock-manager mutual exclusion — change_id must hold a live lock that
    covers every link the push will MODIFY. Reference-only links (the
    `from` of a migrate) don't need a lock; we're not writing them. This
    mirrors the post-sales emit-tool's check and is enforced again at push
    time (the lock could have expired between emit and push, hence the
    purge-on-read in lock_manager)."""
    if not ctx.change_id:
        return GateResult("lock_held", "fail", "no change_id, cannot verify lock")
    links = frozenset(target_link_ids(ctx.intent))
    if not links:
        # No link-level write ops (e.g. pure interface admin-state) — skip.
        return GateResult("lock_held", "pass", "no link-level ops — lock not required")
    if not lock_manager().covers(ctx.change_id, links):
        holder = lock_manager().holder_for(ctx.change_id)
        if holder is None:
            return GateResult(
                "lock_held", "fail",
                f"no live lock under change_id {ctx.change_id}",
            )
        missing = sorted(links - holder.locked_link_ids)
        return GateResult(
            "lock_held", "fail",
            f"lock under change_id {ctx.change_id} does not cover {missing}",
        )
    return GateResult(
        "lock_held", "pass",
        f"lock under change_id {ctx.change_id} covers all {len(links)} target links",
    )


def _check_approval_token(ctx: GateContext) -> GateResult:
    """HITL approval token must be present, recorded in the token store,
    and claimed (consumed=True) by the executor's atomic verify-and-claim
    at step 2. This catches direct executor invocations that bypassed the
    claim step, and also surfaces tokens deleted between claim and push."""
    if not ctx.approval_token:
        return GateResult("approval_token", "fail", "no HITL approval token supplied")
    rec = token_store().get(ctx.approval_token)
    if rec is None:
        return GateResult(
            "approval_token", "fail",
            f"approval token {ctx.approval_token} not in store "
            "(never issued, or store reset)",
        )
    if not rec.consumed:
        return GateResult(
            "approval_token", "fail",
            f"approval token {ctx.approval_token} present but not claimed — "
            "executor's verify_and_claim was bypassed",
        )
    if rec.expires_at < datetime.now(UTC):
        return GateResult(
            "approval_token", "fail",
            f"approval token {ctx.approval_token} expired at "
            f"{rec.expires_at.isoformat()}",
        )
    return GateResult(
        "approval_token", "pass",
        f"approval token {rec.token_id} claimed by {rec.operator}",
    )


# ───────────────────────────── gate runner ────────────────────────────────────


@dataclass(frozen=True, slots=True)
class GateRun:
    results: tuple[GateResult, ...]
    failed: tuple[GateResult, ...]
    overrode: tuple[GateResult, ...]

    @property
    def push_allowed(self) -> bool:
        return not self.failed


def run_safety_gates(ctx: GateContext) -> GateRun:
    """Run every gate in defined order. Returns a `GateRun` that the executor
    inspects — push proceeds iff `push_allowed`."""
    gates = [
        _check_maintenance,
        _check_snow_change_ticket,
        _check_two_person_rule,
        _check_nso_sync_state,
        _check_network_team_approval,
        _check_lock,
        _check_approval_token,
    ]
    results = tuple(g(ctx) for g in gates)
    failed = tuple(r for r in results if r.status == "fail")
    overrode = tuple(r for r in results if r.status == "override")
    return GateRun(results=results, failed=failed, overrode=overrode)
