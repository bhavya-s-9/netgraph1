"""D4 — ConversationSession persistent store.

Postgres-backed multi-turn session keyed by `(user_id, scope_devices_hash)`
so the chat pane's "now consider 10% degradation" follow-up resumes the
same scope without restating it.

Tables (per `migrations/postgres/versions/20260601_0006_conversation_sessions.py`):

    conversation_sessions(id, tenant_id, user_id, scope_devices,
                          scope_devices_hash, tab, created_at, updated_at)
    conversation_messages(id, session_id, role, content, metadata, created_at)

This module owns:
  - hashing `scope_devices` deterministically
  - `get_or_create()` upsert
  - `append_message()` + `recent_messages()` for the LLM turn context
  - simple read helpers for the /agents/chat surface
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID

from src.twin.store.postgres_client import get_pg


def scope_devices_hash(scope_devices: list[str]) -> str:
    """Order-independent SHA-256 over the scope list.

    Sorting first so `["A", "B"]` and `["B", "A"]` resolve to the same
    session. Stored alongside the JSONB so we can resume on the same key.
    """
    normalised = sorted(s.strip() for s in scope_devices if s)
    h = hashlib.sha256()
    h.update(json.dumps(normalised, separators=(",", ":")).encode("utf-8"))
    return h.hexdigest()


@dataclass(slots=True)
class ConversationMessage:
    role: str  # 'user' | 'assistant' | 'tool' | 'system'
    content: str
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: datetime | None = None


@dataclass(slots=True)
class ConversationSession:
    id: UUID
    user_id: str
    tenant_id: UUID | None
    scope_devices: list[str]
    scope_devices_hash: str
    tab: str | None
    created_at: datetime
    updated_at: datetime


class ConversationStore:
    """Postgres adapter for sessions + messages. Stateless; one instance
    per process is fine (uses the shared pg pool)."""

    async def get_or_create(
        self,
        *,
        user_id: str,
        scope_devices: list[str],
        tab: str | None = None,
        tenant_id: UUID | None = None,
    ) -> ConversationSession:
        sd_hash = scope_devices_hash(scope_devices)
        pg = get_pg()
        async with pg.conn() as conn, conn.cursor() as cur:
            await cur.execute(
                """
                SELECT id, tenant_id, user_id, scope_devices,
                       scope_devices_hash, tab, created_at, updated_at
                FROM conversation_sessions
                WHERE user_id = %s AND scope_devices_hash = %s
                """,
                (user_id, sd_hash),
            )
            row = await cur.fetchone()
            if row is not None:
                cols = [d.name for d in (cur.description or [])]
                rec = dict(zip(cols, row, strict=False))
                return _row_to_session(rec)
            await cur.execute(
                """
                INSERT INTO conversation_sessions
                    (tenant_id, user_id, scope_devices, scope_devices_hash, tab)
                VALUES (%s, %s, %s::jsonb, %s, %s)
                RETURNING id, tenant_id, user_id, scope_devices,
                          scope_devices_hash, tab, created_at, updated_at
                """,
                (
                    str(tenant_id) if tenant_id else None,
                    user_id,
                    json.dumps(scope_devices),
                    sd_hash,
                    tab,
                ),
            )
            row = await cur.fetchone()
            cols = [d.name for d in (cur.description or [])]
            await conn.commit()
            return _row_to_session(dict(zip(cols, row, strict=False)))

    async def get(self, session_id: UUID) -> ConversationSession | None:
        pg = get_pg()
        async with pg.conn() as conn, conn.cursor() as cur:
            await cur.execute(
                """
                SELECT id, tenant_id, user_id, scope_devices,
                       scope_devices_hash, tab, created_at, updated_at
                FROM conversation_sessions
                WHERE id = %s
                """,
                (str(session_id),),
            )
            row = await cur.fetchone()
            if row is None:
                return None
            cols = [d.name for d in (cur.description or [])]
            return _row_to_session(dict(zip(cols, row, strict=False)))

    async def touch(self, session_id: UUID) -> None:
        pg = get_pg()
        async with pg.conn() as conn, conn.cursor() as cur:
            await cur.execute(
                "UPDATE conversation_sessions SET updated_at = now() WHERE id = %s",
                (str(session_id),),
            )
            await conn.commit()

    async def append_message(
        self,
        session_id: UUID,
        *,
        role: str,
        content: str,
        metadata: dict[str, Any] | None = None,
    ) -> ConversationMessage:
        pg = get_pg()
        async with pg.conn() as conn, conn.cursor() as cur:
            await cur.execute(
                """
                INSERT INTO conversation_messages
                    (session_id, role, content, metadata)
                VALUES (%s, %s, %s, %s::jsonb)
                RETURNING role, content, metadata, created_at
                """,
                (
                    str(session_id),
                    role,
                    content,
                    json.dumps(metadata or {}),
                ),
            )
            row = await cur.fetchone()
            await cur.execute(
                "UPDATE conversation_sessions SET updated_at = now() WHERE id = %s",
                (str(session_id),),
            )
            await conn.commit()
            return ConversationMessage(
                role=row[0],
                content=row[1],
                metadata=row[2] or {},
                created_at=row[3],
            )

    async def recent_messages(
        self,
        session_id: UUID,
        *,
        limit: int = 20,
    ) -> list[ConversationMessage]:
        pg = get_pg()
        async with pg.conn() as conn, conn.cursor() as cur:
            await cur.execute(
                """
                SELECT role, content, metadata, created_at
                FROM conversation_messages
                WHERE session_id = %s
                ORDER BY created_at DESC
                LIMIT %s
                """,
                (str(session_id), limit),
            )
            rows = await cur.fetchall()
        # Reverse so the caller sees chronological order.
        return [
            ConversationMessage(
                role=row[0],
                content=row[1],
                metadata=row[2] or {},
                created_at=row[3],
            )
            for row in reversed(rows)
        ]


def _row_to_session(rec: dict[str, Any]) -> ConversationSession:
    sd_raw = rec.get("scope_devices")
    if isinstance(sd_raw, str):
        sd_raw = json.loads(sd_raw)
    return ConversationSession(
        id=rec["id"] if isinstance(rec["id"], UUID) else UUID(str(rec["id"])),
        user_id=rec["user_id"],
        tenant_id=(
            rec["tenant_id"]
            if isinstance(rec["tenant_id"], UUID) or rec["tenant_id"] is None
            else UUID(str(rec["tenant_id"]))
        ),
        scope_devices=list(sd_raw or []),
        scope_devices_hash=rec["scope_devices_hash"],
        tab=rec.get("tab"),
        created_at=rec["created_at"],
        updated_at=rec["updated_at"],
    )


_STORE: ConversationStore | None = None


def get_conversation_store() -> ConversationStore:
    global _STORE
    if _STORE is None:
        _STORE = ConversationStore()
    return _STORE


def reset_conversation_store() -> None:
    global _STORE
    _STORE = None


__all__ = [
    "ConversationMessage",
    "ConversationSession",
    "ConversationStore",
    "get_conversation_store",
    "reset_conversation_store",
    "scope_devices_hash",
]
