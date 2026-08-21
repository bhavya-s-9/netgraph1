"""Snapshot service — pre-write config capture used by NAPI-Write (Phase 4).

The contract: before a write lands, we capture the *current* state so we can
rollback to it. The captured config carries an NSO commit-id so the version
record is anchored in the source-of-truth (NSO's commit-history), not our
local store. v3 just stores `(hostname, nso_commit_id, captured_at)`; the
config blob itself lives in NSO/Git and we resolve via commit-id.

Audit gap #30 — tenant_id keying. Snapshots are tagged with the tenant that
captured them; reads filter by tenant so tenant A can't view tenant B's
snapshots. The default tenant is `"default"`.

In v2 the blob is the SimDriver-rendered text. The store is in-memory keyed
by snapshot_id. Phase 4 will persist via Postgres.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime

from src.napi.read.drivers.base import Driver, DriverRegistry


@dataclass(frozen=True, slots=True)
class Snapshot:
    snapshot_id: str
    hostname: str
    vendor: str
    nso_commit_id: str | None
    config_hash: str
    config_text: str
    captured_at: datetime
    reason: str
    tenant_id: str = "default"


@dataclass
class SnapshotStore:
    _snapshots: dict[str, Snapshot] = field(default_factory=dict)
    _by_hostname: dict[tuple[str, str], list[str]] = field(default_factory=dict)

    def save(self, snap: Snapshot) -> None:
        self._snapshots[snap.snapshot_id] = snap
        self._by_hostname.setdefault((snap.tenant_id, snap.hostname), []).append(
            snap.snapshot_id
        )

    def get(self, snapshot_id: str, *, tenant_id: str | None = None) -> Snapshot | None:
        snap = self._snapshots.get(snapshot_id)
        if snap is None:
            return None
        if tenant_id is not None and snap.tenant_id != tenant_id:
            return None
        return snap

    def latest(self, hostname: str, *, tenant_id: str = "default") -> Snapshot | None:
        ids = self._by_hostname.get((tenant_id, hostname)) or []
        if not ids:
            return None
        return self._snapshots[ids[-1]]

    def list(
        self,
        hostname: str | None = None,
        *,
        tenant_id: str | None = None,
    ) -> list[Snapshot]:
        items = list(self._snapshots.values())
        if tenant_id is not None:
            items = [s for s in items if s.tenant_id == tenant_id]
        if hostname is not None:
            items = [s for s in items if s.hostname == hostname]
        return items

    def reset(self) -> None:
        self._snapshots.clear()
        self._by_hostname.clear()


@dataclass
class SnapshotService:
    registry: DriverRegistry
    store: SnapshotStore = field(default_factory=SnapshotStore)

    async def capture(
        self,
        hostname: str,
        vendor: str,
        *,
        reason: str = "manual",
        tenant_id: str = "default",
    ) -> Snapshot:
        driver: Driver = self.registry.get(vendor)
        config = await driver.get_config(hostname)
        snap = Snapshot(
            snapshot_id=str(uuid.uuid4()),
            hostname=hostname,
            vendor=config.vendor,
            nso_commit_id=config.nso_commit_id,
            config_hash=config.config_hash,
            config_text=config.config_text,
            captured_at=config.captured_at or datetime.now(UTC),
            reason=reason,
            tenant_id=tenant_id,
        )
        self.store.save(snap)
        return snap
