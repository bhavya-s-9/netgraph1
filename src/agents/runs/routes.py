"""Agent-run + audit-chain read endpoints (Iter 7.8).

Surfaces:
  GET  /agents/audit/events     — paginated audit-chain timeline
  GET  /agents/audit/verify     — hash-chain integrity check
  GET  /agents/runs             — paginated agent-run list (derived from
                                  AGENT_STARTED + AGENT_COMPLETED rows)
  GET  /agents/runs/{run_id}    — single run with full event timeline

The agent-run view is derived from the audit chain — we don't keep a
separate `agent_runs` table. Each run's payload lives in
AGENT_STARTED.payload.run_id (+ AGENT_COMPLETED + DIAGNOSIS_EMITTED
etc.) so reconstructing a run is one GROUP BY query.

These endpoints unblock Side B's Diagnostics shell + Audit tab.
Per F8.2 (verifier endpoint) + F8.3 (per-Situation drilldown).
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from src.agents.audit.chain import DEFAULT_DB_PATH
from src.agents.audit.verifier import verify as verify_chain
from src.common.logging import logger

router = APIRouter(prefix="/agents", tags=["agents", "audit"])

DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 500


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DEFAULT_DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn


def _row_to_event(row: sqlite3.Row) -> dict[str, Any]:
    try:
        payload = json.loads(row["payload"]) if row["payload"] else {}
    except json.JSONDecodeError:
        payload = {"_parse_error": row["payload"]}
    return {
        "seq": int(row["seq"]),
        "event_type": row["event_type"],
        "tenant_id": row["tenant_id"],
        "situation_id": row["situation_id"],
        "agent": row["agent"],
        "actor": row["actor"],
        "payload": payload,
        "recorded_at": row["recorded_at"],
        "this_hash": row["this_hash"],
        "prev_hash": row["prev_hash"],
    }


@router.get("/audit/verify")
async def audit_verify() -> dict[str, Any]:
    """Verify the audit chain is intact end-to-end (F8.2)."""
    result = verify_chain()
    return {
        "ok": result.ok,
        "total_rows": result.total_rows,
        "first_break_at_seq": result.first_break_at_seq,
    }


@router.get("/audit/events")
async def audit_events(
    situation_id: str | None = Query(default=None),
    agent: str | None = Query(default=None),
    event_type: str | None = Query(default=None),
    actor: str | None = Query(default=None),
    limit: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    before_seq: int | None = Query(default=None, ge=1),
) -> dict[str, Any]:
    """Paginated audit-chain read with optional filters (F8.3).

    Pagination is seq-cursor based: pass `before_seq` of the last seq
    you saw to walk backwards in time. Most-recent-first ordering.
    """
    if not DEFAULT_DB_PATH.exists():
        return {"items": [], "count": 0, "next_before_seq": None}

    where: list[str] = []
    params: list[Any] = []
    if situation_id is not None:
        where.append("situation_id = ?")
        params.append(situation_id)
    if agent is not None:
        where.append("agent = ?")
        params.append(agent)
    if event_type is not None:
        where.append("event_type = ?")
        params.append(event_type)
    if actor is not None:
        where.append("actor = ?")
        params.append(actor)
    if before_seq is not None:
        where.append("seq < ?")
        params.append(before_seq)
    where_sql = ("WHERE " + " AND ".join(where)) if where else ""
    params.append(limit)

    with _connect() as conn:
        cur = conn.execute(
            f"SELECT seq, prev_hash, event_type, tenant_id, situation_id, "
            f"agent, actor, payload, recorded_at, this_hash "
            f"FROM audit_chain {where_sql} "
            f"ORDER BY seq DESC LIMIT ?",
            params,
        )
        items = [_row_to_event(r) for r in cur.fetchall()]
    next_cursor = items[-1]["seq"] if len(items) == limit else None
    return {
        "items": items,
        "count": len(items),
        "next_before_seq": next_cursor,
    }


# ---- agent-run views ----------------------------------------------


_RUN_LIFECYCLE_TYPES = (
    "AGENT_STARTED", "AGENT_COMPLETED", "AGENT_TIMEOUT", "AGENT_FAILED",
    "DIAGNOSIS_EMITTED", "DIAGNOSIS_VALIDATED", "LLM_CALL", "TOOL_CALL",
    "SITUATION_ESCALATED",
)


def _extract_run_id(payload_json: str | None) -> str | None:
    if not payload_json:
        return None
    try:
        p = json.loads(payload_json)
    except json.JSONDecodeError:
        return None
    rid = p.get("run_id")
    return str(rid) if isinstance(rid, str) else None


@router.get("/runs")
async def list_runs(
    agent: str | None = Query(default=None),
    situation_id: str | None = Query(default=None),
    status: str | None = Query(
        default=None,
        description="Filter by final status: 'ok' / 'timeout' / 'error' / 'in_flight'",
    ),
    limit: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
) -> dict[str, Any]:
    """Derive an agent-run summary from the audit chain.

    Groups AGENT_STARTED rows by run_id; joins their matching
    AGENT_COMPLETED / AGENT_TIMEOUT / AGENT_FAILED row (if any) for
    the final status. Most-recent runs first.
    """
    if not DEFAULT_DB_PATH.exists():
        return {"items": [], "count": 0}

    where: list[str] = ["event_type IN " + "(" + ",".join(
        f"'{t}'" for t in _RUN_LIFECYCLE_TYPES
    ) + ")"]
    params: list[Any] = []
    if agent is not None:
        where.append("agent = ?")
        params.append(agent)
    if situation_id is not None:
        where.append("situation_id = ?")
        params.append(situation_id)
    where_sql = "WHERE " + " AND ".join(where)

    runs: dict[str, dict[str, Any]] = {}
    with _connect() as conn:
        cur = conn.execute(
            f"SELECT seq, event_type, tenant_id, situation_id, agent, "
            f"actor, payload, recorded_at FROM audit_chain {where_sql} "
            f"ORDER BY seq ASC",
            params,
        )
        for row in cur.fetchall():
            rid = _extract_run_id(row["payload"])
            if rid is None:
                continue
            entry = runs.setdefault(rid, {
                "run_id": rid,
                "agent": row["agent"],
                "situation_id": row["situation_id"],
                "tenant_id": row["tenant_id"],
                "started_at": None,
                "ended_at": None,
                "status": "in_flight",
                "first_seq": row["seq"],
                "last_seq": row["seq"],
                "event_counts": {},
            })
            entry["last_seq"] = row["seq"]
            entry["event_counts"][row["event_type"]] = (
                entry["event_counts"].get(row["event_type"], 0) + 1
            )
            if row["event_type"] == "AGENT_STARTED":
                entry["started_at"] = row["recorded_at"]
            elif row["event_type"] == "AGENT_COMPLETED":
                entry["ended_at"] = row["recorded_at"]
                entry["status"] = "ok"
            elif row["event_type"] == "AGENT_TIMEOUT":
                entry["ended_at"] = row["recorded_at"]
                entry["status"] = "timeout"
            elif row["event_type"] == "AGENT_FAILED":
                entry["ended_at"] = row["recorded_at"]
                entry["status"] = "error"

    items = sorted(runs.values(), key=lambda r: r["first_seq"], reverse=True)
    if status is not None:
        items = [r for r in items if r["status"] == status]
    items = items[:limit]
    return {"items": items, "count": len(items)}


@router.get("/runs/{run_id}")
async def get_run(run_id: str) -> dict[str, Any]:
    """Full event timeline for one agent run."""
    if not DEFAULT_DB_PATH.exists():
        raise HTTPException(404, {"error": "no_audit_db"})

    where_clause = (
        "event_type IN ("
        + ",".join(f"'{t}'" for t in _RUN_LIFECYCLE_TYPES)
        + ")"
    )
    # SQLite has no JSON path inside `IN`, so we filter in Python after a
    # broad fetch. For small chains this is fine; if audit_chain ever
    # crosses ~1M rows we add a JSON index.
    events: list[dict[str, Any]] = []
    summary: dict[str, Any] = {
        "run_id": run_id,
        "agent": None,
        "situation_id": None,
        "started_at": None,
        "ended_at": None,
        "status": "in_flight",
        "rounds": 0,
        "tool_calls": 0,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "markdown_present": None,
    }
    with _connect() as conn:
        cur = conn.execute(
            f"SELECT seq, prev_hash, event_type, tenant_id, situation_id, "
            f"agent, actor, payload, recorded_at, this_hash "
            f"FROM audit_chain WHERE {where_clause} ORDER BY seq ASC",
        )
        for row in cur.fetchall():
            rid = _extract_run_id(row["payload"])
            if rid != run_id:
                continue
            event = _row_to_event(row)
            events.append(event)
            p = event["payload"]
            if event["event_type"] == "AGENT_STARTED":
                summary["agent"] = event["agent"]
                summary["situation_id"] = event["situation_id"]
                summary["started_at"] = event["recorded_at"]
            elif event["event_type"] == "AGENT_COMPLETED":
                summary["ended_at"] = event["recorded_at"]
                summary["status"] = "ok"
            elif event["event_type"] == "AGENT_TIMEOUT":
                summary["ended_at"] = event["recorded_at"]
                summary["status"] = "timeout"
            elif event["event_type"] == "AGENT_FAILED":
                summary["ended_at"] = event["recorded_at"]
                summary["status"] = "error"
            elif event["event_type"] == "LLM_CALL":
                summary["rounds"] = max(
                    summary["rounds"], int(p.get("round", 0)),
                )
                summary["prompt_tokens"] += int(p.get("prompt_tokens", 0))
                summary["completion_tokens"] += int(p.get("completion_tokens", 0))
            elif event["event_type"] == "TOOL_CALL":
                summary["tool_calls"] += len(p.get("calls", []) or [])
            elif event["event_type"] == "DIAGNOSIS_EMITTED":
                summary["markdown_present"] = bool(p.get("markdown_present"))

    if not events:
        raise HTTPException(404, {"error": "unknown_run", "run_id": run_id})

    logger.bind(process="agents").debug(
        "agent run view", run_id=run_id, events=len(events),
    )
    return {"summary": summary, "events": events}


__all__ = ["router"]
