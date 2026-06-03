"""D9 — agent dashboard writer.

NetoAI's claim: "agents continuously update a dashboard at intervals;
no prompt needed." Netgraph's answer is a small aggregator that
subscribes to `tick.5min` (the same scheduler tick the Prediction +
Capacity + Config-Mgmt agents already react to) and writes a
one-row-per-agent summary into the `noc_ops_summary` Postgres table.

The Operator UI Health tab subscribes to that table (Iter 14 polishes
the read endpoint); for Iter 12 we land the writer + the schema.

Aggregates per 5-min tick:
  - runs_last_5min      — count of AGENT_COMPLETED rows
  - errors_last_5min    — count of AGENT_FAILED rows
  - avg_runtime_sec     — mean duration of completed runs
  - active_situations   — open situations the agent class owns
  - csat_score_avg      — placeholder until /agent_csat lands (Iter 14)
  - trending_topics     — placeholder

Reads:  SQLite hash-chained audit log (`audit_chain` per ADR-0011).
Writes: Postgres `noc_ops_summary` via the Twin's shared pg pool.

Both are best-effort: any error logs + skips the row, never crashing
the tick loop.
"""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

from src.agents.audit.chain import DEFAULT_DB_PATH
from src.agents.audit.events import AGENT_COMPLETED, AGENT_FAILED, AGENT_TIMEOUT
from src.agents.orchestrator.bus import BusEvent, EventBus, get_bus
from src.common.config import settings
from src.common.logging import logger
from src.twin.store.postgres_client import get_pg

WINDOW_MINUTES: int = 5


def _read_recent_audit_rows(window_minutes: int) -> list[sqlite3.Row]:
    """Read every audit row written in the last `window_minutes`.

    Best-effort: if the SQLite file is missing (fresh process boot),
    return an empty list rather than raising.
    """
    if not DEFAULT_DB_PATH.exists():
        return []
    window_start = datetime.now(tz=UTC) - timedelta(minutes=window_minutes)
    conn = sqlite3.connect(str(DEFAULT_DB_PATH))
    try:
        conn.row_factory = sqlite3.Row
        cur = conn.execute(
            """
            SELECT agent, event_type, payload, recorded_at
            FROM audit_chain
            WHERE recorded_at >= ?
            """,
            (window_start.isoformat(),),
        )
        return list(cur.fetchall())
    finally:
        conn.close()


class DashboardWriter:
    """Subscribes to `tick.5min` and writes `noc_ops_summary` rows."""

    def __init__(self, *, bus: EventBus | None = None) -> None:
        self._bus = bus or get_bus()
        self._registered = False

    def register(self) -> None:
        """Subscribe to tick.5min. Idempotent; safe to call at bootstrap."""
        if self._registered:
            return
        self._bus.subscribe(
            "tick.5min",
            self._on_tick,
            handler_name="dashboard_writer",
        )
        self._registered = True
        logger.bind(process="agents").info("dashboard_writer subscribed to tick.5min")

    async def _on_tick(self, event: BusEvent) -> None:
        try:
            await self._aggregate_and_write(event)
        except Exception as exc:  # noqa: BLE001 — never crash the tick loop
            logger.bind(process="agents").warning(
                "dashboard_writer tick failed", error=str(exc),
            )

    async def _aggregate_and_write(self, event: BusEvent) -> None:
        rows = _read_recent_audit_rows(WINDOW_MINUTES)

        runs: dict[str, int] = defaultdict(int)
        errors: dict[str, int] = defaultdict(int)
        durations: dict[str, list[float]] = defaultdict(list)

        for row in rows:
            agent_name = (row["agent"] or "").strip()
            etype = row["event_type"]
            if not agent_name:
                continue
            try:
                payload = json.loads(row["payload"] or "{}")
            except (json.JSONDecodeError, TypeError):
                payload = {}
            if etype == AGENT_COMPLETED:
                runs[agent_name] += 1
                dur = payload.get("duration_sec")
                if isinstance(dur, (int, float)):
                    durations[agent_name].append(float(dur))
            elif etype in {AGENT_FAILED, AGENT_TIMEOUT}:
                errors[agent_name] += 1

        if not runs and not errors:
            return  # nothing to summarise this tick

        tenant_id = settings.default_tenant_id
        pg = get_pg()
        async with pg.conn() as conn, conn.cursor() as cur:
            # Union of agent names from both maps so we keep error-only
            # agents in the summary.
            for agent_name in set(runs.keys()) | set(errors.keys()):
                dur_list = durations.get(agent_name, [])
                avg_runtime = (
                    round(sum(dur_list) / len(dur_list), 3)
                    if dur_list else 0.0
                )
                await cur.execute(
                    """
                    INSERT INTO noc_ops_summary
                        (tenant_id, agent_class,
                         runs_last_5min, errors_last_5min,
                         avg_runtime_sec, active_situations,
                         csat_score_avg, trending_topics, updated_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, now())
                    ON CONFLICT (tenant_id, agent_class) DO UPDATE
                    SET runs_last_5min = EXCLUDED.runs_last_5min,
                        errors_last_5min = EXCLUDED.errors_last_5min,
                        avg_runtime_sec = EXCLUDED.avg_runtime_sec,
                        active_situations = EXCLUDED.active_situations,
                        csat_score_avg = EXCLUDED.csat_score_avg,
                        trending_topics = EXCLUDED.trending_topics,
                        updated_at = now()
                    """,
                    (
                        tenant_id, agent_name,
                        runs.get(agent_name, 0),
                        errors.get(agent_name, 0),
                        avg_runtime, 0,
                        None, json.dumps([]),
                    ),
                )
            await conn.commit()
        logger.bind(process="agents").debug(
            "dashboard_writer wrote",
            event_id=event.event_id,
            agents=len(set(runs.keys()) | set(errors.keys())),
        )


_WRITER: DashboardWriter | None = None


def get_dashboard_writer() -> DashboardWriter:
    global _WRITER
    if _WRITER is None:
        _WRITER = DashboardWriter()
    return _WRITER


def reset_dashboard_writer() -> None:
    global _WRITER
    _WRITER = None


def register_in_bootstrap() -> None:
    """Hook called from `src/agents/main.py` lifespan to start the writer."""
    get_dashboard_writer().register()


__all__ = [
    "DashboardWriter",
    "WINDOW_MINUTES",
    "get_dashboard_writer",
    "register_in_bootstrap",
    "reset_dashboard_writer",
]
