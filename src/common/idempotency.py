"""Idempotency-Key handling.

Used by every NAPI / sim-faults / twin-sync / bss-notify endpoint. Stores
(key, endpoint, request_hash) → cached response with 24h TTL. Schema lives in
Postgres (`idempotency_cache`); table created in Iter 0 migration.
"""

from __future__ import annotations

import hashlib
import json
import threading
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from psycopg_pool import ConnectionPool

from src.common.config import settings
from src.common.errors import IdempotencyConflict

_TTL_HOURS = 24
_POOL: ConnectionPool | None = None
_POOL_LOCK = threading.Lock()


def _pg_dsn() -> str:
    dsn = settings.postgres_dsn
    if dsn.startswith("postgresql+psycopg://"):
        return dsn.replace("postgresql+psycopg://", "postgresql://", 1)
    return dsn


def _pool() -> ConnectionPool:
    global _POOL
    if _POOL is None:
        with _POOL_LOCK:
            if _POOL is None:
                _POOL = ConnectionPool(
                    conninfo=_pg_dsn(),
                    min_size=1,
                    max_size=4,
                    timeout=5.0,
                    kwargs={"autocommit": False},
                )
    return _POOL


def canonical_request_hash(body: Any) -> str:
    """Hash an HTTP request body deterministically (sorted JSON keys)."""
    serialised = json.dumps(body, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(serialised.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class IdempotencyHit:
    """A cached response for a previously-seen Idempotency-Key."""

    status: int
    body: Any


def check_cache(key: str, endpoint: str, request_hash: str) -> IdempotencyHit | None:
    """Return a cached hit, None (miss), or raise IdempotencyConflict.

    Raises IdempotencyConflict when the key+endpoint pair exists but was
    recorded for a different request_hash — callers must not replay a
    different payload under the same key.
    """
    with _pool().connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT request_hash, response_status, response_body
            FROM idempotency_cache
            WHERE key = %s AND endpoint = %s AND expires_at > now()
            """,
            (key, endpoint),
        )
        row = cur.fetchone()
    if row is None:
        return None
    stored_hash, status, body = row
    if stored_hash != request_hash:
        raise IdempotencyConflict(
            f"Idempotency-Key {key!r} already used with a different request body"
        )
    return IdempotencyHit(status=status, body=body)


def store_response(
    key: str,
    endpoint: str,
    request_hash: str,
    status: int,
    body: Any,
) -> None:
    """Persist a response so duplicate requests return the same result.

    Uses INSERT … ON CONFLICT DO NOTHING so concurrent races are safe —
    whichever writer wins, the response stored is valid.
    """
    expires_at = datetime.now(tz=UTC) + timedelta(hours=_TTL_HOURS)
    with _pool().connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO idempotency_cache
                (key, endpoint, request_hash, response_status, response_body, expires_at)
            VALUES (%s, %s, %s, %s, %s::jsonb, %s)
            ON CONFLICT (key, endpoint) DO NOTHING
            """,
            (key, endpoint, request_hash, status, json.dumps(body), expires_at),
        )
        conn.commit()


__all__ = [
    "IdempotencyHit",
    "canonical_request_hash",
    "check_cache",
    "store_response",
]
