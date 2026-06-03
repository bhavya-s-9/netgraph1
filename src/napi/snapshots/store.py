"""Snapshot store — Postgres-backed.

Per `docs_netgraph/04-data_model.md` `napi_snapshots` table. Each snapshot
captures the device's mutable runtime fields (per-interface admin_status,
BGP neighbour state, ISIS metrics, oper_status) so a NAPI rollback can
reverse-apply if confirmation polling times out.

Snapshot payload shape is intentionally simple JSON (not vendor CLI dump)
since the sim grader applies state directly to the device registry.
"""

from __future__ import annotations

import asyncio
import json
import uuid as _uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx
import psycopg
from psycopg.types.json import Json

from src.common.config import settings
from src.common.logging import logger
from src.twin.store.postgres_client import get_pg


class SnapshotNotFound(Exception):
    """Raised when `snapshot_id` doesn't exist."""


@dataclass(slots=True)
class Snapshot:
    """One snapshot row."""

    id: str
    device: str
    vendor: str
    config_json: dict[str, Any]
    captured_at: datetime
    tenant_id: str = "00000000-0000-0000-0000-000000000001"
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "device": self.device,
            "vendor": self.vendor,
            "captured_at": self.captured_at.isoformat(),
            "config_json": self.config_json,
            "metadata": self.metadata,
        }


_SNAP_TABLE_VERIFIED: bool = False
_SNAP_TABLE_LOCK: asyncio.Lock | None = None


def _snap_table_lock() -> asyncio.Lock:
    global _SNAP_TABLE_LOCK
    if _SNAP_TABLE_LOCK is None:
        _SNAP_TABLE_LOCK = asyncio.Lock()
    return _SNAP_TABLE_LOCK


async def _ensure_table() -> None:
    """Create `napi_snapshots` if it doesn't exist yet — keeps NAPI
    self-sufficient until Alembic ships."""
    global _SNAP_TABLE_VERIFIED
    if _SNAP_TABLE_VERIFIED:
        return
    async with _snap_table_lock():
        if _SNAP_TABLE_VERIFIED:
            return
        pg = get_pg()
        async with pg.conn() as c, c.cursor() as cur:
            await cur.execute(
                """
                CREATE TABLE IF NOT EXISTS napi_snapshots (
                    id            UUID PRIMARY KEY,
                    tenant_id     UUID NOT NULL,
                    device        TEXT NOT NULL,
                    vendor        TEXT NOT NULL,
                    config_json   JSONB NOT NULL,
                    captured_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
                    metadata      JSONB DEFAULT '{}'::jsonb
                )
                """,
            )
            await cur.execute(
                "CREATE INDEX IF NOT EXISTS idx_snapshots_device ON napi_snapshots(device)",
            )
            await c.commit()
        _SNAP_TABLE_VERIFIED = True


async def _fetch_device_snapshot(device: str) -> tuple[str, dict[str, Any]]:
    """Pull EVERYTHING runtime-mutable about the device.

    Per Iter 5 decision #7 — capture the full device state so rollback
    can reverse-apply any field NAPI might have touched. The richer the
    snapshot, the smaller the blast radius of a failed remediation.

    Sources, in order:
    - Twin's `/topology/device/{hostname}` for graph state (oper/admin
      status, BGP/OSPF/ISIS session indicators, link metrics)
    - Sim's `/sim/topology/device/{hostname}` for the full per-interface
      state + counters + adjacency tables (this is the "everything" leg)
    """
    twin_url = f"{settings.twin_base}/topology/device/{device}"
    sim_url = f"{settings.sim_base}/sim/topology/device/{device}"
    headers = {
        "X-Inter-Service-Key": settings.inter_service_key,
        "X-Tenant-Id": settings.default_tenant_id,
    }
    twin_body: dict[str, Any] = {}
    sim_body: dict[str, Any] = {}
    degraded_sources: list[str] = []
    async with httpx.AsyncClient(timeout=5.0) as client:
        try:
            twin_resp = await client.get(twin_url, headers=headers)
            twin_resp.raise_for_status()
            twin_body = twin_resp.json()
        except httpx.HTTPError as e:
            degraded_sources.append(f"twin:{e}")
        try:
            sim_resp = await client.get(sim_url, headers=headers)
            sim_resp.raise_for_status()
            sim_body = sim_resp.json()
        except httpx.HTTPError as e:
            degraded_sources.append(f"sim:{e}")

    vendor = str(twin_body.get("vendor") or sim_body.get("vendor") or "unknown")

    interfaces = sim_body.get("interfaces") or {}
    interface_state = {
        name: {
            "admin_status": (iface or {}).get("admin_status"),
            "oper_status": (iface or {}).get("oper_status"),
            "bandwidth_gbps": (iface or {}).get("bandwidth_gbps"),
            "isis_metric": (iface or {}).get("isis_metric"),
            "ospf_cost": (iface or {}).get("ospf_cost"),
            "ipv4": (iface or {}).get("ipv4"),
            "ipv6": (iface or {}).get("ipv6"),
            "peer_device": (iface or {}).get("peer_device"),
            "peer_interface": (iface or {}).get("peer_interface"),
            "link_type": (iface or {}).get("link_type"),
        }
        for name, iface in interfaces.items()
    } if isinstance(interfaces, dict) else {}

    # Iter 5 deep-gap B (2026-06-01) — capture SR policies + FlexAlgo
    # plane membership per device so a rollback can reverse an
    # `apply_sr_policy` / `change_flex_algo_membership` intent. Sim
    # exposes these via `Device.public_view()`.
    sr_policies = sim_body.get("sr_policies") or {}
    flex_algo = sim_body.get("flex_algo") or {}

    snapshot_fields = {
        # Device-level mutable state.
        "oper_status": twin_body.get("oper_status") or sim_body.get("oper_status"),
        "admin_status": twin_body.get("admin_status") or sim_body.get("admin_status"),
        "bgp_session_status": twin_body.get("bgp_session_status"),
        # Per-interface state (the "everything" snapshot scope).
        "interfaces": interface_state,
        # Routing adjacency tables — captured so we can recover full
        # session state after a rollback.
        "bgp_neighbors": sim_body.get("bgp_neighbors") or {},
        "ospf_neighbors": sim_body.get("ospf_neighbors") or {},
        "isis_neighbors": sim_body.get("isis_neighbors") or {},
        # SR / FlexAlgo operator-applied state. Captured here so a
        # rollback can re-attach (apply_sr_policy) or remove
        # (remove_sr_policy) the policies and plane memberships that
        # existed before the change-in-flight.
        "sr_policies": sr_policies if isinstance(sr_policies, dict) else {},
        "flex_algo": flex_algo if isinstance(flex_algo, dict) else {},
        # Counters at snapshot time — useful for replay validation in
        # post-rollback inspection.
        "counters": sim_body.get("counters") or {},
        # Twin-side link view, useful when only twin is reachable.
        "links": [
            {
                "peer": link.get("peer"),
                "link_type": link.get("link_type"),
                "isis_metric": link.get("isis_metric"),
                "ospf_cost": link.get("ospf_cost"),
                "oper_status": link.get("oper_status"),
            }
            for link in (twin_body.get("links") or [])
        ],
        "captured_via": (
            "twin+sim" if twin_body and sim_body
            else ("twin" if twin_body else "sim")
        ),
        "degraded_sources": degraded_sources,
    }
    return vendor, snapshot_fields


async def capture(
    device: str,
    *,
    tenant_id: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> Snapshot:
    """Snapshot current device state to Postgres."""
    await _ensure_table()
    vendor, config = await _fetch_device_snapshot(device)
    snap = Snapshot(
        id=str(_uuid.uuid4()),
        device=device,
        vendor=vendor,
        config_json=config,
        captured_at=datetime.now(tz=UTC),
        tenant_id=tenant_id or settings.default_tenant_id,
        metadata=metadata or {},
    )
    pg = get_pg()
    async with pg.conn() as c, c.cursor() as cur:
        await cur.execute(
            """
            INSERT INTO napi_snapshots
                (id, tenant_id, device, vendor, config_json, captured_at, metadata)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (
                snap.id, snap.tenant_id, snap.device, snap.vendor,
                Json(snap.config_json), snap.captured_at, Json(snap.metadata),
            ),
        )
        await c.commit()
    return snap


async def list_snapshots(
    device: str, *, limit: int = 50,
) -> list[Snapshot]:
    await _ensure_table()
    pg = get_pg()
    async with pg.conn() as c, c.cursor() as cur:
        await cur.execute(
            """
            SELECT id, tenant_id, device, vendor, config_json, captured_at, metadata
            FROM napi_snapshots WHERE device = %s
            ORDER BY captured_at DESC LIMIT %s
            """,
            (device, limit),
        )
        rows = await cur.fetchall()
    return [_row_to_snapshot(r) for r in rows]


async def get_snapshot(snapshot_id: str) -> Snapshot:
    await _ensure_table()
    pg = get_pg()
    async with pg.conn() as c, c.cursor() as cur:
        await cur.execute(
            """
            SELECT id, tenant_id, device, vendor, config_json, captured_at, metadata
            FROM napi_snapshots WHERE id = %s
            """,
            (snapshot_id,),
        )
        row = await cur.fetchone()
    if row is None:
        raise SnapshotNotFound(snapshot_id)
    return _row_to_snapshot(row)


# Every captured field that `_fetch_device_snapshot` writes into
# `config_json`. Used by the rollback so any captured property can be
# reversed — the prior 5-property list missed interfaces, BGP/OSPF/
# ISIS neighbours, counters, and links, leaving rollback only partial.
_ROLLBACK_PROPS: tuple[str, ...] = (
    "oper_status",
    "admin_status",
    "bgp_session_status",
    "interfaces",
    "bgp_neighbors",
    "ospf_neighbors",
    "isis_neighbors",
    "counters",
    "sr_policies",
    "flex_algo",
    "links",
)


class SnapshotRestoreError(RuntimeError):
    """Raised when one or more property pushes to Twin failed.

    `attrs.pushed` holds the per-property outcomes so callers (the plan
    executor) can decide whether the rollback was partial.
    """

    def __init__(self, snapshot_id: str, pushed: list[dict[str, Any]]) -> None:
        super().__init__(f"snapshot restore failed for {snapshot_id}")
        self.snapshot_id = snapshot_id
        self.pushed = pushed


async def restore(
    snapshot_id: str,
    *,
    tenant_id: str | None = None,
) -> dict[str, Any]:
    """Reverse-apply a snapshot: push every captured field back to Twin
    via `/twin/sync`. Used by the rollback path on confirmation timeout
    or executor failure.

    Pushes are concurrent so a 12-property restore costs one RTT, not
    twelve. Any non-2xx response raises `SnapshotRestoreError` with the
    partial outcome list — the executor uses that to fail the plan into
    a definitive state instead of leaving it stuck in EXECUTING.
    """
    snap = await get_snapshot(snapshot_id)
    push_tasks: list[tuple[str, Any, Any]] = []
    async with httpx.AsyncClient(timeout=5.0) as client:
        coros = []
        for prop in _ROLLBACK_PROPS:
            val = snap.config_json.get(prop)
            if val is None:
                continue
            push_tasks.append((prop, val, None))
            coros.append(
                client.post(
                    f"{settings.twin_base}/twin/sync",
                    json={
                        "device": snap.device,
                        "property": prop,
                        "value": val,
                        "observed_at": datetime.now(tz=UTC).isoformat(),
                        "source_alarm_id": f"rollback_{snap.id}",
                    },
                    headers={
                        "X-Inter-Service-Key": settings.inter_service_key,
                        "X-Tenant-Id": tenant_id or settings.default_tenant_id,
                        "Idempotency-Key": f"rollback_{snap.id}_{prop}",
                    },
                )
            )
        results = await asyncio.gather(*coros, return_exceptions=True)
    pushed: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    for (prop, val, _), result in zip(push_tasks, results, strict=True):
        entry: dict[str, Any] = {"property": prop, "value": val}
        if isinstance(result, BaseException):
            entry["status_code"] = None
            entry["error"] = f"{type(result).__name__}: {result}"
            failures.append(entry)
        else:
            entry["status_code"] = result.status_code
            if result.status_code >= 400:
                failures.append(entry)
        pushed.append(entry)
    logger.bind(process="napi").info(
        "snapshot restored",
        snapshot_id=snap.id, device=snap.device,
        properties_pushed=len(pushed),
        failures=len(failures),
    )
    if failures:
        raise SnapshotRestoreError(snap.id, pushed)
    return {"snapshot_id": snap.id, "device": snap.device, "pushed": pushed}


def _row_to_snapshot(row: tuple[Any, ...]) -> Snapshot:
    snap_id, tid, device, vendor, cfg, captured_at, metadata = row
    return Snapshot(
        id=str(snap_id),
        tenant_id=str(tid),
        device=str(device),
        vendor=str(vendor),
        config_json=cfg if isinstance(cfg, dict) else json.loads(cfg),
        captured_at=captured_at if isinstance(captured_at, datetime)
        else datetime.fromisoformat(str(captured_at)),
        metadata=metadata if isinstance(metadata, dict) else {},
    )




__all__ = [
    "Snapshot",
    "SnapshotNotFound",
    "capture",
    "get_snapshot",
    "list_snapshots",
    "restore",
]
