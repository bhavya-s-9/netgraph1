"""Rollback + freeze-point — the safety net under every NAPI-Write push.

Two distinct safety constructs:

  1. **Per-push rollback intent** — the agent that emits the forward intent
     also emits a rollback intent (post-sales' `build_rollback`, mitigation's
     `build_rollback`). If verification fails, the executor runs the rollback
     intent as if it were another push, skipping the safety gates (we're
     already in a degraded state — re-gating would deadlock). Rollback runs
     in REVERSE bundle order (ingress first, egress last).

  2. **Freeze point** — a wider safety net captured BEFORE the forward push
     starts. If the rollback itself regresses (e.g. operator pushes mitigation
     A → A regresses → rollback A regresses too because the topology is now
     in a state neither was modelled for), the executor aborts to the freeze
     point: a full snapshot of every touched device's config, applied without
     any other validation. This is the "rollback-of-rollback safety" Round-5
     callout.

The freeze point isn't a clever construct — it's a SnapshotStore-backed
record + a per-host `restore_from_snapshot` helper.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime

from src.napi.read.snapshot import Snapshot, SnapshotStore


@dataclass(frozen=True, slots=True)
class FreezePoint:
    freeze_id: str
    push_id: str
    captured_at: datetime
    snapshot_ids: tuple[str, ...]
    devices: tuple[str, ...]
    reason: str
    tenant_id: str = "default"


@dataclass
class FreezePointStore:
    _records: dict[str, FreezePoint] = field(default_factory=dict)

    def save(self, fp: FreezePoint) -> None:
        self._records[fp.freeze_id] = fp

    def get(self, freeze_id: str) -> FreezePoint | None:
        return self._records.get(freeze_id)

    def for_push(self, push_id: str) -> FreezePoint | None:
        for fp in self._records.values():
            if fp.push_id == push_id:
                return fp
        return None

    def reset(self) -> None:
        self._records.clear()


_STORE = FreezePointStore()


def store() -> FreezePointStore:
    return _STORE


def make_freeze_point(
    *,
    freeze_id: str,
    push_id: str,
    snapshots: list[Snapshot],
    reason: str,
    tenant_id: str = "default",
) -> FreezePoint:
    """Persist a freeze-point referencing the snapshots taken before a push.
    The snapshots themselves live in the SnapshotStore — we just record which
    snapshot ids belong to which freeze and when."""
    fp = FreezePoint(
        freeze_id=freeze_id,
        push_id=push_id,
        captured_at=datetime.now(UTC),
        snapshot_ids=tuple(s.snapshot_id for s in snapshots),
        devices=tuple(sorted({s.hostname for s in snapshots})),
        reason=reason,
        tenant_id=tenant_id,
    )
    store().save(fp)
    return fp


def freeze_point_snapshots(
    freeze_id: str, snapshot_store: SnapshotStore,
) -> list[Snapshot]:
    """Materialise the snapshots referenced by a freeze-point."""
    fp = store().get(freeze_id)
    if fp is None:
        return []
    out: list[Snapshot] = []
    for sid in fp.snapshot_ids:
        snap = snapshot_store.get(sid, tenant_id=fp.tenant_id)
        if snap is not None:
            out.append(snap)
    return out
