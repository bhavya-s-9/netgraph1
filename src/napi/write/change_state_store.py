"""Per-push state record. NAPI-Write tracks every push from
`accepted → snapshotting → pushing → verifying → succeeded | rolled_back |
failed` so the UI + agents can show progress and so post-mortems have a
trail.

Each record carries: the intent, the rendered bundles, the gate run, the
pre-push snapshot ids, the per-device push outcomes, the verification
result, and any rollback record.

v3 swap: in-memory dict → Postgres `napi_write_changes` table.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

PushState = Literal[
    "accepted",          # passed validation + safety gates
    "snapshotting",      # capturing pre-push configs
    "pushing",           # bundles being applied
    "verifying",         # Health-Prober watching
    "succeeded",         # verification passed
    "regressed",         # verification failed → rollback in progress
    "rolled_back",       # rollback completed cleanly
    "rollback_failed",   # rollback itself regressed → frozen at known-good
    "rejected",          # safety gate refused, never pushed
    "failed",            # push errored before verification could decide
]


@dataclass(frozen=True, slots=True)
class DevicePushResult:
    hostname: str
    vendor: str
    bundles_applied: int
    success: bool
    error: str | None
    applied_at: datetime


@dataclass(frozen=True, slots=True)
class VerificationResult:
    started_at: datetime
    ended_at: datetime
    window_seconds: int
    probes_run: int
    services_observed: int
    services_degraded: int
    degraded_threshold_seconds: int
    regression_detected: bool
    regression_reason: str | None


@dataclass(frozen=True, slots=True)
class PushRecord:
    push_id: str
    change_id: str
    intent_id: str
    intent_kind: str
    operator: str | None
    state: PushState
    started_at: datetime
    updated_at: datetime
    snapshot_ids: tuple[str, ...]
    freeze_point_id: str | None
    device_results: tuple[DevicePushResult, ...]
    verification: VerificationResult | None
    rollback_push_id: str | None
    gate_summary: tuple[tuple[str, str], ...]  # (gate_name, status)
    intent: dict[str, Any] = field(default_factory=dict)
    tenant_id: str = "default"


@dataclass
class ChangeStateStore:
    _records: dict[str, PushRecord] = field(default_factory=dict)

    def create(  # noqa: PLR0913
        self,
        *,
        push_id: str,
        change_id: str,
        intent_id: str,
        intent_kind: str,
        operator: str | None,
        state: PushState,
        gate_summary: tuple[tuple[str, str], ...],
        intent: dict[str, Any],
        tenant_id: str = "default",
    ) -> PushRecord:
        now = datetime.now(UTC)
        rec = PushRecord(
            push_id=push_id,
            change_id=change_id,
            intent_id=intent_id,
            intent_kind=intent_kind,
            operator=operator,
            state=state,
            started_at=now,
            updated_at=now,
            snapshot_ids=(),
            freeze_point_id=None,
            device_results=(),
            verification=None,
            rollback_push_id=None,
            gate_summary=gate_summary,
            intent=intent,
            tenant_id=tenant_id,
        )
        self._records[push_id] = rec
        return rec

    def update(
        self,
        push_id: str,
        *,
        state: PushState | None = None,
        snapshot_ids: tuple[str, ...] | None = None,
        freeze_point_id: str | None = None,
        device_results: tuple[DevicePushResult, ...] | None = None,
        verification: VerificationResult | None = None,
        rollback_push_id: str | None = None,
    ) -> PushRecord | None:
        cur = self._records.get(push_id)
        if cur is None:
            return None
        new = PushRecord(
            push_id=cur.push_id,
            change_id=cur.change_id,
            intent_id=cur.intent_id,
            intent_kind=cur.intent_kind,
            operator=cur.operator,
            state=state if state is not None else cur.state,
            started_at=cur.started_at,
            updated_at=datetime.now(UTC),
            snapshot_ids=snapshot_ids if snapshot_ids is not None else cur.snapshot_ids,
            freeze_point_id=freeze_point_id if freeze_point_id is not None else cur.freeze_point_id,
            device_results=device_results if device_results is not None else cur.device_results,
            verification=verification if verification is not None else cur.verification,
            rollback_push_id=(
                rollback_push_id if rollback_push_id is not None
                else cur.rollback_push_id
            ),
            gate_summary=cur.gate_summary,
            intent=cur.intent,
            tenant_id=cur.tenant_id,
        )
        self._records[push_id] = new
        return new

    def get(self, push_id: str, *, tenant_id: str | None = None) -> PushRecord | None:
        rec = self._records.get(push_id)
        if rec is None:
            return None
        if tenant_id is not None and rec.tenant_id != tenant_id:
            return None
        return rec

    def list(
        self,
        *,
        change_id: str | None = None,
        state: PushState | None = None,
        tenant_id: str | None = None,
    ) -> list[PushRecord]:
        out = list(self._records.values())
        if tenant_id is not None:
            out = [r for r in out if r.tenant_id == tenant_id]
        if change_id is not None:
            out = [r for r in out if r.change_id == change_id]
        if state is not None:
            out = [r for r in out if r.state == state]
        out.sort(key=lambda r: r.started_at)
        return out

    def reset(self) -> None:
        self._records.clear()


_STORE = ChangeStateStore()


def store() -> ChangeStateStore:
    return _STORE


def now() -> datetime:
    return datetime.now(UTC)
