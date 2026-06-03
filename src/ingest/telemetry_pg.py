"""Postgres-backed historian — Iter 4 deep-gap C (2026-06-01).

Drop-in replacement for the in-memory telemetry surface of
`src.ingest.store.InMemoryStore`. Same two methods that callers depend
on (`add_telemetry`, `add_telemetry_batch`, `telemetry_for`) so the
pipeline + historian route can pick a backend at startup via
`settings.telemetry_backend`.

Partition rollover lives at the DB level (PL/pgSQL helper
`ensure_raw_telemetry_partition` per migration 0005). This module just
calls the helper opportunistically — once per (process, date) — so we
don't pay a round-trip on every insert.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Iterable
from datetime import UTC, date, datetime

import psycopg
from psycopg_pool import ConnectionPool

from src.common.config import settings
from src.common.logging import logger
from src.ingest.store import TelemetrySample


def _pg_dsn() -> str:
    """Plain-libpq form of the configured Postgres DSN."""
    dsn = settings.postgres_dsn
    if dsn.startswith("postgresql+psycopg://"):
        return dsn.replace("postgresql+psycopg://", "postgresql://", 1)
    return dsn


class PgTelemetryStore:
    """Postgres historian for raw counter / metric samples.

    Thread-safe + pooled. Earlier code opened a fresh `psycopg.connect`
    on every insert — at 40 samples/s that was a connection storm and
    burned a TCP setup per sample. We now lease from a process-wide
    `psycopg_pool.ConnectionPool` (configurable bounds).
    """

    def __init__(self, dsn: str | None = None) -> None:
        self._dsn = dsn or _pg_dsn()
        self._lock = threading.Lock()
        # (process, date) → True once `ensure_raw_telemetry_partition` is
        # confirmed for the day. Avoids round-trips on the hot insert path.
        self._seen_dates: set[date] = set()
        self._pool: ConnectionPool = ConnectionPool(
            conninfo=self._dsn,
            min_size=1,
            max_size=8,
            timeout=10.0,
            kwargs={"autocommit": False},
        )

    def close(self) -> None:
        try:
            self._pool.close()
        except Exception:  # noqa: BLE001
            pass

    # ---- partition management ------------------------------------------------

    def _ensure_partition(self, cur: psycopg.Cursor, d: date) -> None:
        """Idempotent — calls the PL/pgSQL helper once per day per process.

        _seen_dates is capped at 32 entries (about a month of daily partitions)
        and evicted when a DB error occurs so a dropped partition is retried.
        """
        with self._lock:
            if d in self._seen_dates:
                return
            if len(self._seen_dates) > 32:
                self._seen_dates.clear()
            self._seen_dates.add(d)
        try:
            cur.execute("SELECT ensure_raw_telemetry_partition(%s)", (d,))
        except Exception:
            with self._lock:
                self._seen_dates.discard(d)
            raise

    # ---- writes -------------------------------------------------------------

    def add_telemetry(self, sample: TelemetrySample) -> None:
        with self._pool.connection() as conn, conn.cursor() as cur:
            self._ensure_partition(cur, sample.recorded_at.astimezone(UTC).date())
            cur.execute(
                """
                INSERT INTO raw_telemetry
                    (device, metric_name, metric_value, recorded_at, labels, tenant_id)
                VALUES (%s, %s, %s, %s, %s::jsonb, %s::uuid)
                ON CONFLICT (device, metric_name, recorded_at) DO NOTHING
                """,
                (
                    sample.device,
                    sample.metric_name,
                    sample.metric_value,
                    sample.recorded_at,
                    json.dumps(sample.labels or {}),
                    sample.tenant_id,
                ),
            )
            conn.commit()

    def add_telemetry_batch(self, samples: Iterable[TelemetrySample]) -> int:
        rows: list[tuple[object, ...]] = []
        dates: set[date] = set()
        for s in samples:
            dates.add(s.recorded_at.astimezone(UTC).date())
            rows.append((
                s.device, s.metric_name, s.metric_value, s.recorded_at,
                json.dumps(s.labels or {}), s.tenant_id,
            ))
        if not rows:
            return 0
        with self._pool.connection() as conn, conn.cursor() as cur:
            for d in sorted(dates):
                self._ensure_partition(cur, d)
            cur.executemany(
                """
                INSERT INTO raw_telemetry
                    (device, metric_name, metric_value, recorded_at, labels, tenant_id)
                VALUES (%s, %s, %s, %s, %s::jsonb, %s::uuid)
                ON CONFLICT (device, metric_name, recorded_at) DO NOTHING
                """,
                rows,
            )
            conn.commit()
        return len(rows)

    # ---- reads --------------------------------------------------------------

    def telemetry_for(
        self,
        device: str,
        metric: str,
        *,
        limit: int = 1024,
    ) -> list[TelemetrySample]:
        with self._pool.connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT device, metric_name, metric_value, recorded_at, labels, tenant_id
                FROM raw_telemetry
                WHERE device = %s AND metric_name = %s
                ORDER BY recorded_at DESC
                LIMIT %s
                """,
                (device, metric, limit),
            )
            return [
                TelemetrySample(
                    device=row[0],
                    metric_name=row[1],
                    metric_value=float(row[2]) if row[2] is not None else 0.0,
                    recorded_at=row[3] if row[3].tzinfo else row[3].replace(tzinfo=UTC),
                    labels=dict(row[4] or {}),
                    tenant_id=str(row[5]),
                )
                for row in cur.fetchall()
            ]

    # ---- maintenance --------------------------------------------------------

    def reset(self) -> None:
        """Truncate the entire raw_telemetry table — all partitions.

        Used by the /ingest/reset admin endpoint. CASCADE so the per-day
        child partitions get cleared too.
        """
        try:
            with self._pool.connection() as conn, conn.cursor() as cur:
                cur.execute("TRUNCATE raw_telemetry")
                conn.commit()
        except psycopg.Error as e:
            logger.bind(process="ingest").warning(
                "pg telemetry reset failed", error=str(e)
            )

    def stats(self) -> dict[str, int]:
        try:
            with self._pool.connection() as conn, conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM raw_telemetry")
                row = cur.fetchone()
                count = int(row[0]) if row else 0
        except psycopg.Error:
            count = 0
        return {"telemetry_samples": count}


_PG_STORE: PgTelemetryStore | None = None


def get_pg_telemetry_store() -> PgTelemetryStore:
    """Process-singleton PG telemetry store."""
    global _PG_STORE
    if _PG_STORE is None:
        _PG_STORE = PgTelemetryStore()
    return _PG_STORE


def reset_pg_telemetry_store() -> None:
    global _PG_STORE
    if _PG_STORE is not None:
        _PG_STORE.reset()
        _PG_STORE.close()
    _PG_STORE = None


__all__ = [
    "PgTelemetryStore",
    "get_pg_telemetry_store",
    "reset_pg_telemetry_store",
]
