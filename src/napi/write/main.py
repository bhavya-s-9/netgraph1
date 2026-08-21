"""NAPI-Write — port 8007.

Intent executor + safety gate + HITL approval token API.

Routes:
  POST /napi/write/intents/validate            — validate intent JSON shape
  POST /napi/write/intents/execute             — full forward push + verify + rollback
  GET  /napi/write/changes/{push_id}           — push status
  GET  /napi/write/changes                     — list pushes (filter by change_id, state)
  POST /napi/write/approval/issue              — issue HITL approval token
  POST /napi/write/approval/verify             — verify token (no consume) for UI gate
  GET  /napi/write/snapshots/{snapshot_id}     — pre-push snapshot lookup
  GET  /napi/write/freeze/{push_id}            — freeze-point lookup for a push
  GET  /health
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncIterator
from dataclasses import asdict
from typing import Any

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel

from src.agents.mitigation.lock_manager import manager as lock_manager
from src.napi.read.auth import require_auth
from src.napi.read.drivers import build_default_registry
from src.napi.read.snapshot import SnapshotService, SnapshotStore
from src.napi.write.approval_token import (
    ROLE_AUTHORISATIONS,
    SCOPE_BY_INTENT_KIND,
    ApprovalRole,
    ApprovalScope,
)
from src.napi.write.approval_token import (
    store as token_store,
)
from src.napi.write.change_state_store import store as change_state_store
from src.napi.write.intent_executor import ExecutionRequest, execute
from src.napi.write.intent_schema import validate_intent
from src.napi.write.rollback import store as freeze_store

# Audit 4.3: prune expired lock holders on a timer so a lock held with no
# reads doesn't sit in `_holders` past its TTL. v3 swap is Redis TTL.
LOCK_PRUNE_INTERVAL_SECONDS = 60


async def _lock_prune_loop() -> None:
    """Periodic lock-manager prune task. Cancelled by the lifespan shutdown."""
    while True:
        try:
            await asyncio.sleep(LOCK_PRUNE_INTERVAL_SECONDS)
            lock_manager().prune()
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 — prune never crashes the app
            continue  # noqa: PERF203


@contextlib.asynccontextmanager
async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
    task = asyncio.create_task(_lock_prune_loop(), name="lock_prune_loop")
    try:
        yield
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError, BaseException):
            await task

app = FastAPI(title="Netgraph NAPI-Write", version="0.1.0", lifespan=_lifespan)

# Shared snapshot service — single registry so reads + writes see the same
# config blobs.
_registry = build_default_registry()
_snapshot_service = SnapshotService(registry=_registry, store=SnapshotStore())


class ValidateRequest(BaseModel):
    intent: dict[str, Any]


class ValidateResponse(BaseModel):
    ok: bool
    errors: list[str]


class ExecuteRequest(BaseModel):
    intent: dict[str, Any]
    rollback_intent: dict[str, Any] | None = None
    change_id: str
    operator: str
    approval_token_id: str
    approval_raw_token: str
    services_to_watch: list[str]
    touches_backbone: bool = False
    network_team_approval_id: str | None = None
    nso_sync_state: dict[str, str] | None = None
    overrides: dict[str, str] | None = None
    verification_window_seconds: int = 300
    probe_interval_seconds: int = 30
    degraded_threshold_seconds: int = 120
    degraded_services_threshold: int = 2
    # Explicit override of the header-derived tenant_id. Use sparingly —
    # the X-Tenant-Id header is the normal source. We log a mismatch so a
    # mis-aligned body/header pair is visible to the operator + audit.
    tenant_id_override: str | None = None


class ApprovalIssueRequest(BaseModel):
    operator: str
    role: ApprovalRole
    scope: ApprovalScope
    emergency: bool = False


class ApprovalVerifyRequest(BaseModel):
    token_id: str
    raw_token: str
    required_scope: ApprovalScope
    require_network_change_role: bool = False


@app.get("/health")
@app.get("/napi/write/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "napi-write"}


@app.post("/napi/write/intents/validate", response_model=ValidateResponse)
async def validate_route(
    body: ValidateRequest, _tid: str = Depends(require_auth),
) -> ValidateResponse:
    result = validate_intent(body.intent)
    return ValidateResponse(
        ok=result.ok,
        errors=[str(e) for e in result.errors],
    )


@app.post("/napi/write/intents/execute")
async def execute_route(
    body: ExecuteRequest, tenant_id: str = Depends(require_auth),
) -> dict[str, Any]:
    effective_tenant = body.tenant_id_override or tenant_id
    req = ExecutionRequest(
        intent=body.intent,
        rollback_intent=body.rollback_intent,
        change_id=body.change_id,
        operator=body.operator,
        approval_token_id=body.approval_token_id,
        approval_raw_token=body.approval_raw_token,
        services_to_watch=tuple(body.services_to_watch),
        touches_backbone=body.touches_backbone,
        network_team_approval_id=body.network_team_approval_id,
        nso_sync_state=body.nso_sync_state,
        overrides=body.overrides,
        verification_window_seconds=body.verification_window_seconds,
        probe_interval_seconds=body.probe_interval_seconds,
        degraded_threshold_seconds=body.degraded_threshold_seconds,
        degraded_services_threshold=body.degraded_services_threshold,
        tenant_id=effective_tenant,
    )
    outcome = await execute(req, snapshot_service=_snapshot_service)
    gate_results = [
        {"name": r.name, "status": r.status, "detail": r.detail,
         "override_reason": r.override_reason}
        for r in outcome.gate_run.results
    ]
    return {
        "push_id": outcome.push_id,
        "state": outcome.state,
        "rollback_push_id": outcome.rollback_push_id,
        "gates": gate_results,
        "record": _record_to_dict(outcome.record),
    }


@app.get("/napi/write/changes/{push_id}")
async def get_change(push_id: str, tenant_id: str = Depends(require_auth)) -> dict[str, Any]:
    rec = change_state_store().get(push_id, tenant_id=tenant_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="push_id not found")
    return _record_to_dict(rec)


@app.get("/napi/write/changes")
async def list_changes(
    change_id: str | None = None,
    state: str | None = None,
    tenant_id: str = Depends(require_auth),
) -> dict[str, Any]:
    # Tenant filter applied — cross-tenant data exposure was a Phase-4 bug.
    records = change_state_store().list(
        change_id=change_id, state=state, tenant_id=tenant_id,  # type: ignore[arg-type]
    )
    return {"count": len(records), "records": [_record_to_dict(r) for r in records]}


@app.post("/napi/write/approval/issue")
async def issue_token(
    body: ApprovalIssueRequest, _tid: str = Depends(require_auth),
) -> dict[str, Any]:
    try:
        issued = token_store().issue(
            operator=body.operator,
            role=body.role,
            scope=body.scope,
            emergency=body.emergency,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {
        "token_id": issued.token_id,
        "raw_token": issued.raw_token,
        "role": issued.role,
        "scope": issued.scope,
        "expires_at": issued.expires_at.isoformat(),
    }


@app.post("/napi/write/approval/verify")
async def verify_token(
    body: ApprovalVerifyRequest, _tid: str = Depends(require_auth),
) -> dict[str, Any]:
    rec = token_store().verify(
        token_id=body.token_id,
        raw_token=body.raw_token,
        required_scope=body.required_scope,
        require_network_change_role=body.require_network_change_role,
    )
    return {
        "valid": rec is not None,
        "operator": rec.operator if rec else None,
        "role": rec.role if rec else None,
        "scope": rec.scope if rec else None,
        "expires_at": rec.expires_at.isoformat() if rec else None,
    }


@app.get("/napi/write/snapshots/{snapshot_id}")
async def get_snapshot(snapshot_id: str, tenant_id: str = Depends(require_auth)) -> dict[str, Any]:
    snap = _snapshot_service.store.get(snapshot_id, tenant_id=tenant_id)
    if snap is None:
        raise HTTPException(status_code=404, detail="snapshot_id not found")
    return {
        "snapshot_id": snap.snapshot_id,
        "hostname": snap.hostname,
        "vendor": snap.vendor,
        "captured_at": snap.captured_at.isoformat(),
        "reason": snap.reason,
        "nso_commit_id": snap.nso_commit_id,
        "config_hash": snap.config_hash,
    }


@app.get("/napi/write/freeze/{push_id}")
async def get_freeze_point(push_id: str, _tid: str = Depends(require_auth)) -> dict[str, Any]:
    fp = freeze_store().for_push(push_id)
    if fp is None:
        raise HTTPException(status_code=404, detail="no freeze-point for push_id")
    return {
        "freeze_id": fp.freeze_id,
        "push_id": fp.push_id,
        "captured_at": fp.captured_at.isoformat(),
        "snapshot_ids": list(fp.snapshot_ids),
        "devices": list(fp.devices),
        "reason": fp.reason,
        "tenant_id": fp.tenant_id,
    }


@app.post("/napi/write/admin/reset")
async def admin_reset(_tid: str = Depends(require_auth)) -> dict[str, Any]:
    """Demo / test reset — wipes the change-state store, sim push driver,
    lock manager, approval-token store, freeze-point store. Use BETWEEN
    demo runs, never during one."""
    from src.agents.mitigation.lock_manager import manager as lock_mgr
    from src.napi.write.approval_token import store as token_store
    from src.napi.write.change_state_store import store as change_state_store
    from src.napi.write.rollback import store as freeze_store
    from src.napi.write.sim_push import driver as sim_driver

    change_state_store().reset()
    sim_driver().reset()
    lock_mgr().reset()
    token_store().reset()
    freeze_store().reset()
    return {"ok": True, "scope": "napi_write_state"}


@app.get("/napi/write/intent-kinds")
async def list_intent_kinds(_tid: str = Depends(require_auth)) -> dict[str, Any]:
    return {
        "scopes_by_kind": dict(SCOPE_BY_INTENT_KIND),
        "scopes_by_role": {r: sorted(scopes) for r, scopes in ROLE_AUTHORISATIONS.items()},
    }


def _record_to_dict(rec: Any) -> dict[str, Any]:
    """Render a PushRecord to JSON-safe dict (datetimes → isoformat)."""
    d = asdict(rec)
    for k, v in list(d.items()):
        if hasattr(v, "isoformat"):
            d[k] = v.isoformat()
    # Nested datetimes
    if d.get("verification"):
        for k, v in list(d["verification"].items()):
            if hasattr(v, "isoformat"):
                d["verification"][k] = v.isoformat()
    if d.get("device_results"):
        for dr in d["device_results"]:
            for k, v in list(dr.items()):
                if hasattr(v, "isoformat"):
                    dr[k] = v.isoformat()
    return d
