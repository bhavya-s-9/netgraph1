"""SHA-256 hash-chained audit writer.

Per ADR-0011 + `docs_netgraph/06-algorithm_notes.md` "Hash chain (audit)".
Single-writer guarantee: this module is imported only inside the Agents
process. Other processes emit audit events by POST to `/audit/events`.

Concurrency model: an `asyncio.Lock` serialises chain writes so the
`prev_hash → this_hash` invariant cannot race.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import sqlite3
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from src.agents.audit.events import ALL_EVENT_TYPES
from src.common.config import settings

GENESIS_HASH = "0" * 64
DEFAULT_DB_PATH = Path("data/audit.db")
SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"


def _utc_iso(ts: datetime | None = None) -> str:
    return (ts or datetime.now(tz=UTC)).isoformat()


def _json_default(obj: Any) -> str:
    if isinstance(obj, datetime):
        return obj.isoformat()
    return str(obj)


def _canonical_payload(payload: Any) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=_json_default)


def compute_hash(
    *,
    prev_hash: str,
    seq: int,
    event_type: str,
    situation_id: str | None,
    agent: str | None,
    actor: str | None,
    payload: Any,
    recorded_at_iso: str,
) -> str:
    """SHA-256 over the canonical event material.

    Exposed at module scope so the verifier (and tests) can re-derive the
    expected hash from the same building blocks the writer used.
    """
    material = (
        prev_hash + "|"
        + str(seq) + "|"
        + event_type + "|"
        + (situation_id or "") + "|"
        + (agent or "") + "|"
        + (actor or "") + "|"
        + _canonical_payload(payload) + "|"
        + recorded_at_iso
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


@dataclass(slots=True)
class AuditEvent:
    """An audit event awaiting (or after) write."""

    event_type: str
    payload: dict[str, Any] = field(default_factory=dict)
    tenant_id: str | None = None
    situation_id: str | None = None
    agent: str | None = None
    actor: str | None = None
    recorded_at: datetime | None = None

    def validate(self) -> None:
        if self.event_type not in ALL_EVENT_TYPES:
            raise ValueError(f"unknown audit event_type: {self.event_type!r}")


@dataclass(slots=True)
class AuditRow:
    """A row already written to the chain."""

    seq: int
    prev_hash: str
    event_type: str
    tenant_id: str
    situation_id: str | None
    agent: str | None
    actor: str | None
    payload: dict[str, Any]
    recorded_at_iso: str
    this_hash: str


_BOOTSTRAPPED_DBS: set[str] = set()


class AuditWriter:
    """Process-local, single-writer audit-chain appender."""

    def __init__(self, db_path: Path | None = None) -> None:
        self._db_path = db_path or DEFAULT_DB_PATH
        self._lock = asyncio.Lock()
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        db_key = str(self._db_path)
        if db_key not in _BOOTSTRAPPED_DBS:
            self._bootstrap_schema()
            _BOOTSTRAPPED_DBS.add(db_key)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self._db_path), isolation_level=None)
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
        conn.execute("PRAGMA busy_timeout = 5000")
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _bootstrap_schema(self) -> None:
        ddl = SCHEMA_PATH.read_text(encoding="utf-8")
        with self._connect() as conn:
            conn.executescript(ddl)

    def _last_hash(self, conn: sqlite3.Connection) -> tuple[int, str]:
        row = conn.execute(
            "SELECT seq, this_hash FROM audit_chain ORDER BY seq DESC LIMIT 1"
        ).fetchone()
        if row is None:
            return 0, GENESIS_HASH
        return int(row[0]), str(row[1])

    async def write(self, event: AuditEvent) -> AuditRow:
        """Append one event to the chain. Thread-safe via asyncio.Lock."""
        event.validate()
        tenant_id = event.tenant_id or settings.default_tenant_id
        async with self._lock:
            return await asyncio.to_thread(self._write_blocking, event, tenant_id)

    def _write_blocking(self, event: AuditEvent, tenant_id: str) -> AuditRow:
        recorded_at_iso = _utc_iso(event.recorded_at)
        with self._connect() as conn:
            # BEGIN IMMEDIATE acquires the write lock before we read prev_hash
            # so two concurrent writers (e.g. multi-process, asyncio.to_thread)
            # cannot both read the same prev_seq and insert duplicate seq numbers.
            conn.execute("BEGIN IMMEDIATE")
            prev_seq, prev_hash = self._last_hash(conn)
            next_seq = prev_seq + 1
            this_hash = compute_hash(
                prev_hash=prev_hash,
                seq=next_seq,
                event_type=event.event_type,
                situation_id=event.situation_id,
                agent=event.agent,
                actor=event.actor,
                payload=event.payload,
                recorded_at_iso=recorded_at_iso,
            )
            conn.execute(
                """
                INSERT INTO audit_chain
                  (seq, prev_hash, event_type, tenant_id, situation_id,
                   agent, actor, payload, recorded_at, this_hash)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    next_seq,
                    prev_hash,
                    event.event_type,
                    tenant_id,
                    event.situation_id,
                    event.agent,
                    event.actor,
                    _canonical_payload(event.payload),
                    recorded_at_iso,
                    this_hash,
                ),
            )
            conn.execute("COMMIT")
            return AuditRow(
                seq=next_seq,
                prev_hash=prev_hash,
                event_type=event.event_type,
                tenant_id=tenant_id,
                situation_id=event.situation_id,
                agent=event.agent,
                actor=event.actor,
                payload=event.payload,
                recorded_at_iso=recorded_at_iso,
                this_hash=this_hash,
            )


_writer: AuditWriter | None = None


def get_writer() -> AuditWriter:
    """Return the singleton writer for the Agents process."""
    global _writer
    if _writer is None:
        _writer = AuditWriter()
    return _writer


__all__ = [
    "GENESIS_HASH",
    "AuditEvent",
    "AuditRow",
    "AuditWriter",
    "compute_hash",
    "get_writer",
]
