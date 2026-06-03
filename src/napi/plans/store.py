"""Postgres-backed plan store.

Per `docs_netgraph/04-data_model.md` + `04-schema_addenda.md` `plans` table.
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from typing import Any, cast

from psycopg.types.json import Json

from src.common.logging import logger
from src.napi.plans.model import Plan, PlanState
from src.twin.store.postgres_client import get_pg


_TABLE_VERIFIED: bool = False
_TABLE_VERIFY_LOCK: asyncio.Lock | None = None


def _table_lock() -> asyncio.Lock:
    global _TABLE_VERIFY_LOCK
    if _TABLE_VERIFY_LOCK is None:
        _TABLE_VERIFY_LOCK = asyncio.Lock()
    return _TABLE_VERIFY_LOCK


async def _ensure_table() -> None:
    """Create `plans` if it doesn't exist yet — keeps NAPI self-sufficient
    until Alembic migrations land."""
    global _TABLE_VERIFIED
    if _TABLE_VERIFIED:
        return
    async with _table_lock():
        if _TABLE_VERIFIED:
            return
        pg = get_pg()
        async with pg.conn() as c, c.cursor() as cur:
            await cur.execute(
                """
                CREATE TABLE IF NOT EXISTS plans (
                    plan_id            UUID PRIMARY KEY,
                    tenant_id          UUID NOT NULL,
                    situation_id       UUID NOT NULL,
                    agent              TEXT NOT NULL,
                    intent             TEXT NOT NULL,
                    params             JSONB NOT NULL,
                    rationale          TEXT NOT NULL,
                    confidence         TEXT NOT NULL,
                    safety_result      JSONB NOT NULL,
                    rendered_commands  JSONB NOT NULL,
                    vendor             TEXT NOT NULL,
                    device             TEXT NOT NULL,
                    state              TEXT NOT NULL,
                    approval_token_hash BYTEA,
                    approver_user_id   UUID,
                    approval_reason    TEXT,
                    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
                    expires_at         TIMESTAMPTZ NOT NULL,
                    executed_at        TIMESTAMPTZ,
                    confirmation_result JSONB,
                    predecessor_plan_id UUID,
                    snapshot_id        UUID,
                    metadata           JSONB DEFAULT '{}'::jsonb
                )
                """,
            )
            await cur.execute(
                "CREATE INDEX IF NOT EXISTS idx_plans_state ON plans(state)",
            )
            await cur.execute(
                "CREATE INDEX IF NOT EXISTS idx_plans_situation ON plans(situation_id)",
            )
            await c.commit()
        _TABLE_VERIFIED = True


class PlanStore:
    """Per-process accessor wrapping Postgres reads/writes."""

    async def insert(self, plan: Plan) -> None:
        await _ensure_table()
        pg = get_pg()
        async with pg.conn() as c, c.cursor() as cur:
            await cur.execute(
                """
                INSERT INTO plans
                    (plan_id, tenant_id, situation_id, agent, intent, params,
                     rationale, confidence, safety_result, rendered_commands,
                     vendor, device, state, approval_token_hash, approver_user_id,
                     approval_reason, created_at, expires_at, executed_at,
                     confirmation_result, predecessor_plan_id, snapshot_id, metadata)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    plan.plan_id, plan.tenant_id, plan.situation_id, plan.agent,
                    plan.intent, Json(plan.params), plan.rationale,
                    plan.confidence, Json(plan.safety_result),
                    Json(plan.rendered_commands), plan.vendor, plan.device,
                    plan.state, plan.approval_token_hash, plan.approver_user_id,
                    plan.approval_reason, plan.created_at, plan.expires_at,
                    plan.executed_at, Json(plan.confirmation_result)
                    if plan.confirmation_result is not None else None,
                    plan.predecessor_plan_id, plan.snapshot_id, Json(plan.metadata),
                ),
            )
            await c.commit()

    async def get(self, plan_id: str) -> Plan | None:
        await _ensure_table()
        pg = get_pg()
        async with pg.conn() as c, c.cursor() as cur:
            await cur.execute(
                "SELECT * FROM plans WHERE plan_id = %s", (plan_id,),
            )
            row = await cur.fetchone()
            if row is None:
                return None
            cols = [d.name for d in (cur.description or [])]
            data = dict(zip(cols, row, strict=False))
        return _row_to_plan(data)

    async def list(
        self,
        *,
        state: PlanState | None = None,
        situation_id: str | None = None,
        limit: int = 100,
    ) -> list[Plan]:
        await _ensure_table()
        clauses: list[str] = []
        params: list[Any] = []
        if state is not None:
            clauses.append("state = %s")
            params.append(state)
        if situation_id is not None:
            clauses.append("situation_id = %s")
            params.append(situation_id)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        params.append(limit)
        pg = get_pg()
        async with pg.conn() as c, c.cursor() as cur:
            await cur.execute(
                f"SELECT * FROM plans {where} ORDER BY created_at DESC LIMIT %s",
                params,
            )
            cols = [d.name for d in (cur.description or [])]
            rows = await cur.fetchall()
        return [_row_to_plan(dict(zip(cols, row, strict=False))) for row in rows]

    async def transition_atomic(
        self,
        plan_id: str,
        *,
        from_state: PlanState,
        to_state: PlanState,
        approval_token_hash: bytes | None = None,
        approver_user_id: str | None = None,
        approval_reason: str | None = None,
        executed_at: datetime | None = None,
        confirmation_result: dict[str, Any] | None = None,
        snapshot_id: str | None = None,
        consume_approval_token: bool = False,
        expected_token_hash: bytes | None = None,
    ) -> bool:
        """Race-safe state transition. Returns True when one row updated.

        consume_approval_token=True clears approval_token_hash to NULL
        (one-shot token consumption on APPROVED → EXECUTING). COALESCE
        cannot set a field to NULL, so this flag bypasses it for that column.

        expected_token_hash: when set, the WHERE clause includes
        `AND approval_token_hash = $hash` so the token check is atomic
        with the state transition — prevents TOCTOU if the hash is
        modified between the caller's verify_token call and this UPDATE.
        """
        await _ensure_table()
        pg = get_pg()
        async with pg.conn() as c, c.cursor() as cur:
            # When consuming the token, unconditionally NULL the hash column.
            # Otherwise fall back to COALESCE (no-op if not provided).
            token_expr = (
                "NULL"
                if consume_approval_token
                else "COALESCE(%s, approval_token_hash)"
            )
            # Optionally pin the expected hash in the WHERE clause to close
            # the TOCTOU window between verify_token() and this UPDATE.
            token_where = (
                "AND approval_token_hash = %s"
                if expected_token_hash is not None
                else ""
            )
            params_list: list[Any] = [to_state]
            if not consume_approval_token:
                params_list.append(approval_token_hash)
            params_list += [
                approver_user_id, approval_reason, executed_at,
                Json(confirmation_result) if confirmation_result is not None else None,
                snapshot_id, plan_id, from_state,
            ]
            if expected_token_hash is not None:
                params_list.append(expected_token_hash)
            await cur.execute(
                f"""
                UPDATE plans
                SET state = %s,
                    approval_token_hash = {token_expr},
                    approver_user_id   = COALESCE(%s, approver_user_id),
                    approval_reason    = COALESCE(%s, approval_reason),
                    executed_at        = COALESCE(%s, executed_at),
                    confirmation_result = COALESCE(%s, confirmation_result),
                    snapshot_id        = COALESCE(%s, snapshot_id)
                WHERE plan_id = %s AND state = %s {token_where}
                RETURNING plan_id
                """,
                params_list,
            )
            row = await cur.fetchone()
            await c.commit()
            if row is None:
                logger.bind(process="napi").warning(
                    "plan transition rejected (race or wrong from-state)",
                    plan_id=plan_id, from_state=from_state, to_state=to_state,
                )
            return row is not None

    async def attach_snapshot_id(self, plan_id: str, snapshot_id: str) -> None:
        """Attach snapshot_id to an EXECUTING plan without a state transition."""
        pg = get_pg()
        async with pg.conn() as c, c.cursor() as cur:
            await cur.execute(
                "UPDATE plans SET snapshot_id = %s WHERE plan_id = %s AND state = 'EXECUTING'",
                (snapshot_id, plan_id),
            )
            await c.commit()

    async def expire_due_plans(self) -> int:
        """Bulk-update overdue AWAITING_APPROVAL / APPROVED plans to EXPIRED."""
        await _ensure_table()
        pg = get_pg()
        async with pg.conn() as c, c.cursor() as cur:
            await cur.execute(
                """
                UPDATE plans
                SET state = 'EXPIRED'
                WHERE state IN ('AWAITING_APPROVAL', 'APPROVED')
                  AND expires_at < %s
                """,
                (datetime.now(tz=UTC),),
            )
            count = cur.rowcount
            await c.commit()
            return int(count)


def _force_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def _row_to_plan(row: dict[str, Any]) -> Plan:
    return Plan(
        plan_id=str(row["plan_id"]),
        situation_id=str(row["situation_id"]),
        agent=str(row["agent"]),
        intent=str(row["intent"]),
        params=_load_json(row["params"]),
        rationale=str(row["rationale"]),
        confidence=cast("Any", str(row["confidence"])),
        safety_result=_load_json(row["safety_result"]),
        rendered_commands=list(_load_json(row["rendered_commands"])),
        vendor=str(row["vendor"]),
        device=str(row["device"]),
        state=cast("Any", str(row["state"])),
        approval_token_hash=(
            bytes(row["approval_token_hash"])
            if row.get("approval_token_hash") is not None else None
        ),
        approver_user_id=(
            str(row["approver_user_id"]) if row.get("approver_user_id") else None
        ),
        approval_reason=row.get("approval_reason"),
        created_at=_force_utc(row["created_at"]),
        expires_at=_force_utc(row["expires_at"]),
        executed_at=_force_utc(row.get("executed_at")),
        confirmation_result=_load_json_or_none(row.get("confirmation_result")),
        predecessor_plan_id=(
            str(row["predecessor_plan_id"])
            if row.get("predecessor_plan_id") else None
        ),
        snapshot_id=(
            str(row["snapshot_id"]) if row.get("snapshot_id") else None
        ),
        tenant_id=str(row["tenant_id"]),
        metadata=_load_json(row.get("metadata") or {}),
    )


def _load_json(value: Any) -> Any:
    if isinstance(value, dict | list):
        return value
    if value is None:
        return {}
    if isinstance(value, str | bytes):
        return json.loads(value)
    return value


def _load_json_or_none(value: Any) -> dict[str, Any] | None:
    if value is None:
        return None
    loaded = _load_json(value)
    return cast("dict[str, Any]", loaded)


_STORE: PlanStore | None = None


def get_plan_store() -> PlanStore:
    global _STORE
    if _STORE is None:
        _STORE = PlanStore()
    return _STORE


__all__ = ["PlanStore", "get_plan_store"]
