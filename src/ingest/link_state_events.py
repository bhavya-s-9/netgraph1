"""Link state-event write-path (Iter 10 A2/A4 follow-up).

When the ingest pipeline normalises an `interface_down` /
`interface_up` (or `link_down` / `link_up`) alarm, this module
appends a row to `link_state_events` so the off-line refresh job
in `src/twin/jobs/link_metrics_refresh.py` can roll up downtime +
reliability per link.

Idempotency: the alarm pipeline already dedup-filters; we don't
re-check here. Write is best-effort — a Postgres outage must not
break the alarm hot-path, so we swallow + log on failure.
"""

from __future__ import annotations

import threading
from typing import Literal

import psycopg
from psycopg_pool import ConnectionPool

from src.common.config import settings
from src.common.logging import logger
from src.ingest.types import NormalizedAlarm

Transition = Literal["down", "up"]

# Alarm types that count as link state transitions. Mapped to the
# direction we persist. New alarm types extending the set should be
# added here (or, better, derived from `is_recovery()` in
# `src/sim/scenarios/primacy.py`).
_DOWN_ALARM_TYPES: frozenset[str] = frozenset({
    "interface_down", "link_down", "link_failure",
    "oper_status_down",
})
_UP_ALARM_TYPES: frozenset[str] = frozenset({
    "interface_up", "link_up", "link_restored",
    "oper_status_up",
})


def classify_transition(alarm_type: str) -> Transition | None:
    """Return "down" / "up" / None depending on the alarm type."""
    if alarm_type in _DOWN_ALARM_TYPES:
        return "down"
    if alarm_type in _UP_ALARM_TYPES:
        return "up"
    return None


def _pg_dsn() -> str:
    dsn = settings.postgres_dsn
    if dsn.startswith("postgresql+psycopg://"):
        return dsn.replace("postgresql+psycopg://", "postgresql://", 1)
    return dsn


_LOCK = threading.Lock()
_TABLE_VERIFIED = False
_POOL: ConnectionPool | None = None


def _pool() -> ConnectionPool:
    global _POOL
    if _POOL is None:
        with _LOCK:
            if _POOL is None:
                _POOL = ConnectionPool(
                    conninfo=_pg_dsn(),
                    min_size=1,
                    max_size=4,
                    timeout=5.0,
                    kwargs={"autocommit": False},
                )
    return _POOL


def _ensure_table(cur: psycopg.Cursor) -> None:
    """Self-heal — create the table if Alembic hasn't run yet.

    Production should land migration 0006; this fallback exists so dev
    + test setups without `alembic upgrade head` still capture events
    instead of crashing the alarm hot path."""
    global _TABLE_VERIFIED
    with _LOCK:
        if _TABLE_VERIFIED:
            return
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS link_state_events (
                id BIGSERIAL PRIMARY KEY,
                device TEXT NOT NULL,
                interface TEXT NOT NULL,
                transition TEXT NOT NULL CHECK (transition IN ('down','up')),
                transition_at TIMESTAMPTZ NOT NULL,
                alarm_id TEXT,
                tenant_id UUID NOT NULL
            )
            """
        )
        cur.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_link_state_device_iface_time
                ON link_state_events (device, interface, transition_at DESC)
            """
        )
        _TABLE_VERIFIED = True


def record_state_event(alarm: NormalizedAlarm) -> bool:
    """Persist one transition row when the alarm signals a state flip.

    Returns True if a row was written. False when the alarm is not a
    link-state event (most alarms aren't — BGP / OSPF / 5G core, etc.).
    """
    transition = classify_transition(alarm.alarm_type)
    if transition is None:
        return False
    if not alarm.interface:
        # No interface → not link-scoped (typically a device-level
        # event). Skip rather than synthesise a "*" interface row.
        return False
    try:
        with _pool().connection() as conn, conn.cursor() as cur:
            _ensure_table(cur)
            cur.execute(
                """
                INSERT INTO link_state_events
                    (device, interface, transition, transition_at,
                     alarm_id, tenant_id)
                VALUES (%s, %s, %s, %s, %s, %s::uuid)
                """,
                (
                    alarm.device, alarm.interface, transition,
                    alarm.detected_at, alarm.alarm_id, alarm.tenant_id,
                ),
            )
            conn.commit()
        return True
    except psycopg.Error as e:
        # Hot-path resilience — never block the alarm pipeline on PG.
        logger.bind(process="ingest").warning(
            "link_state_event write failed",
            device=alarm.device, interface=alarm.interface,
            transition=transition, error=str(e),
        )
        return False


def reset_table_verified() -> None:
    """Test-only: re-run `CREATE TABLE IF NOT EXISTS` on next call."""
    global _TABLE_VERIFIED
    with _LOCK:
        _TABLE_VERIFIED = False


__all__ = [
    "classify_transition",
    "record_state_event",
    "reset_table_verified",
]
