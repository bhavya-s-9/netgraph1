"""Audit read routes — mounted on the Twin service.

Phase-5 audit fixes:
  #7 — every route now requires `Depends(require_auth)` and filters by the
       authenticated tenant_id. `/audit/records`, `/audit/siem-log`,
       `/audit/record/{seq}` no longer leak cross-tenant data.
  #8 — GDPR erase resolves the admin id against
       `audit.admin.admin_role_for(...)` (env allowlist; insecure-dev
       fallback) — not just "any non-empty header passes".
  #9 — the appended `audit.gdpr_erasure` payload now NAMES the erased
       pseudonym handle, so a supervisory query can answer "which
       operator's data was erased on date X?" from the chain alone.

  GET  /audit/head       — current head hash + record count (tenant-scoped count)
  GET  /audit/verify     — walk + verify entire chain (integrity, not tenant data)
  GET  /audit/records    — list records (tenant-filtered)
  GET  /audit/record/{seq} — single record (refuses cross-tenant)
  GET  /audit/siem-log   — recent CIM events (tenant-filtered)
  GET  /audit/trust-panel — trust panel telemetry
  POST /audit/erase/{operator_id} — GDPR right-to-erasure
                                   (admin-gated, chain-recorded)
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException

from src.audit.admin import is_gdpr_admin
from src.audit.chain import chain
from src.audit.pseudo import pseudonym_map
from src.audit.siem_feed import siem_feed
from src.audit.trust_panel import (
    fail_accumulator,
    override_tracker,
    trust_panel_payload,
)
from src.napi.read.auth import require_auth

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("/head")
def head(tenant_id: str = Depends(require_auth)) -> dict[str, Any]:
    c = chain()
    tenant_records = c.list(tenant_id=tenant_id, limit=10_000_000)
    return {
        "head_hash": c.head_hash(),
        "record_count_this_tenant": len(tenant_records),
        "tenant_id": tenant_id,
    }


@router.get("/verify")
def verify(_tid: str = Depends(require_auth)) -> dict[str, Any]:
    report = chain().verify()
    return {
        "ok": report.ok,
        "checked": report.checked,
        "head_hash": report.head_hash,
        "first_bad_seq": report.first_bad_seq,
        "reason": report.reason,
    }


@router.get("/records")
def list_records(
    category: str | None = None,
    event_prefix: str | None = None,
    limit: int = 100,
    tenant_id: str = Depends(require_auth),
) -> dict[str, Any]:
    """Tenant filter is enforced from the auth dependency — callers cannot
    override it via query param. v3 will swap to a JWT claim."""
    recs = chain().list(
        category=category,  # type: ignore[arg-type]
        event_prefix=event_prefix,
        tenant_id=tenant_id,
        limit=limit,
    )
    return {"count": len(recs), "records": [r.to_dict() for r in recs]}


@router.get("/record/{seq}")
def get_record(seq: int, tenant_id: str = Depends(require_auth)) -> dict[str, Any]:
    rec = chain().get(seq)
    if rec is None or rec.tenant_id != tenant_id:
        raise HTTPException(status_code=404, detail=f"seq {seq} not found")
    return rec.to_dict()


@router.get("/siem-log")
def siem_log(tenant_id: str = Depends(require_auth)) -> dict[str, Any]:
    events = [e for e in siem_feed().log() if e.tenant_id == tenant_id]
    return {
        "count": len(events),
        "events": [
            {
                "seq": e.seq,
                "sent_at": e.sent_at.isoformat(),
                "cim_action": e.cim_action,
                "cim_user": e.cim_user,
                "cim_object": e.cim_object,
                "cim_object_id": e.cim_object_id,
                "tenant_id": e.tenant_id,
            }
            for e in events
        ],
    }


@router.post("/trust-panel/override")
def record_override(
    payload: dict[str, Any],
    tenant_id: str = Depends(require_auth),
) -> dict[str, Any]:
    """Capture an operator's rejection of an agent proposal — the distrust
    signal the Trust panel renders. Audit #4: this is the production path
    that feeds `override_tracker`."""
    agent_name = str(payload.get("agent_name", "unknown"))
    reason = str(payload.get("reason", "no reason given"))
    override_tracker().record(agent_name=agent_name, reason=reason)
    return {"recorded": True, "tenant_id": tenant_id}


@router.post("/trust-panel/fail")
def record_fail(
    payload: dict[str, Any],
    tenant_id: str = Depends(require_auth),
) -> dict[str, Any]:
    """Sink for client-side abstain reports — agents call this from the
    abstain branch via the BaseAgent hook."""
    fail_accumulator().record(
        agent_name=str(payload.get("agent_name", "unknown")),
        reason=str(payload.get("reason", "other")),  # type: ignore[arg-type]
        prompt=str(payload.get("prompt", "")),
        trace_id=payload.get("trace_id"),
    )
    return {"recorded": True, "tenant_id": tenant_id}


@router.get("/trust-panel")
def trust_panel(_tid: str = Depends(require_auth)) -> dict[str, Any]:
    return trust_panel_payload()


@router.post("/erase/{operator_id}")
def gdpr_erase(
    operator_id: str,
    x_admin_id: str = Header(default=""),
    _tid: str = Depends(require_auth),
) -> dict[str, Any]:
    """GDPR right-to-erasure. Audit #8: admin id must clear the
    `audit.admin.is_gdpr_admin(...)` gate. Audit #9: chain entry NAMES
    the pseudonym handle that was erased so a supervisory query has a
    handle to point at."""
    if not is_gdpr_admin(x_admin_id):
        raise HTTPException(
            status_code=403,
            detail=(
                "GDPR erasure requires X-Admin-Id matching the "
                "NETGRAPH_GDPR_ADMINS allowlist (or insecure-dev mode)."
            ),
        )
    erased, erased_handle = pseudonym_map().erase(operator_id)
    chain().append(
        category="change",
        event="audit.gdpr_erasure",
        operator_id=x_admin_id, tenant_id="default",
        payload={
            "erased": erased,
            # NAME the erased handle so supervisory bodies can correlate
            # which chain entries were affected (handle is not PII).
            "erased_handle": erased_handle,
            # operator_id itself is NOT included — that's the whole point.
        },
    )
    return {
        "operator_id_present": True,
        "erased": erased,
        "erased_handle": erased_handle,
    }
