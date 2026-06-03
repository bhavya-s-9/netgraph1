"""Tick scheduler — emits `tick.5min` + `tick.weekly` on the bus.

Per `docs_netgraph/06-agent_orchestration.md` § Topic catalogue:
  - `tick.5min` → Alarm Prediction + Capacity Mgmt + Config Mgmt
  - `tick.weekly` (Sundays 02:00 UTC) → Wiki Maintainer (lint pass)

Implementation: one asyncio task per cadence. `tick.5min` fires every
5 minutes (configurable for tests). `tick.weekly` fires when wall-clock
crosses the next Sunday-02:00-UTC boundary.

The scheduler is started by `agents/main.py` during lifespan startup
and cleanly cancelled at shutdown.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg

from src.agents.orchestrator.bus import EventBus, get_bus
from src.common.config import settings
from src.common.logging import logger

DEFAULT_TICK_INTERVAL_SEC: int = 300  # 5 minutes

# Stable constant for pg_advisory_lock — one scheduler worker wins the lock;
# the rest skip starting loops to prevent duplicate tick.5min / tick.weekly events.
_SCHEDULER_LOCK_ID: int = 0x5A83_C4D1


def _next_weekly_iso() -> datetime:
    """Next Sunday 02:00 UTC after `now`."""
    now = datetime.now(tz=UTC)
    days_until_sunday = (6 - now.weekday()) % 7  # weekday() Mon=0 .. Sun=6
    candidate = (now + timedelta(days=days_until_sunday)).replace(
        hour=2, minute=0, second=0, microsecond=0,
    )
    if candidate < now:
        candidate = candidate + timedelta(days=7)
    return candidate


class Scheduler:
    """Background tick emitter."""

    def __init__(
        self,
        *,
        bus: EventBus | None = None,
        five_min_interval_sec: int = DEFAULT_TICK_INTERVAL_SEC,
    ) -> None:
        self._bus_override = bus
        self._five_min_interval_sec = five_min_interval_sec
        self._tasks: list[asyncio.Task[None]] = []
        self._running = False
        self._pg_conn: psycopg.AsyncConnection | None = None  # type: ignore[type-arg]

    async def start(self) -> None:
        if self._running:
            return
        # Advisory PG lock: only one worker owns the scheduler loops.
        # pg_advisory_lock is connection-scoped; closing the connection releases it
        # automatically on crash or clean shutdown.
        try:
            pg = await psycopg.AsyncConnection.connect(
                settings.postgres_dsn, autocommit=True,
            )
            cur = await pg.execute(
                "SELECT pg_try_advisory_lock(%s)", (_SCHEDULER_LOCK_ID,),
            )
            row = await cur.fetchone()
            if row is None or not row[0]:
                await pg.close()
                logger.bind(process="agents").info(
                    "scheduler advisory lock held by another worker — skipping start"
                )
                return
            self._pg_conn = pg
        except Exception as exc:  # noqa: BLE001
            logger.bind(process="agents").warning(
                "scheduler advisory lock unavailable — proceeding without guard",
                error=str(exc),
            )
        self._running = True
        self._tasks.append(asyncio.create_task(
            self._five_min_loop(), name="scheduler[tick.5min]",
        ))
        self._tasks.append(asyncio.create_task(
            self._weekly_loop(), name="scheduler[tick.weekly]",
        ))
        logger.bind(process="agents").info("scheduler started")

    async def stop(self) -> None:
        if not self._running:
            return
        self._running = False
        for t in self._tasks:
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()
        if self._pg_conn is not None:
            try:
                await self._pg_conn.close()
            except Exception:  # noqa: BLE001
                pass
            self._pg_conn = None
        logger.bind(process="agents").info("scheduler stopped")

    async def _five_min_loop(self) -> None:
        # Monotonic anchor: compute next-fire from a fixed reference point so
        # emission time doesn't accumulate drift across many ticks.
        loop = asyncio.get_running_loop()
        next_fire = loop.time() + self._five_min_interval_sec
        while True:
            try:
                await self._emit_five_min_tick()
            except asyncio.CancelledError:
                return
            except Exception as exc:  # noqa: BLE001
                logger.bind(process="agents").error(
                    "scheduler 5min tick failed", error=str(exc),
                )
            try:
                delay = max(0.0, next_fire - loop.time())
                next_fire += self._five_min_interval_sec
                await asyncio.sleep(delay)
            except asyncio.CancelledError:
                return

    async def _weekly_loop(self) -> None:
        # On boot: if we are within 10 minutes PAST the Sunday 02:00 window,
        # fire immediately (process restart inside the window must not miss it).
        now = datetime.now(tz=UTC)
        _WEEKLY_WINDOW_SEC = 600
        if now.weekday() == 6 and now.hour == 2 and now.minute < (_WEEKLY_WINDOW_SEC // 60):
            try:
                await self._emit_weekly_tick()
            except asyncio.CancelledError:
                return
            except Exception as exc:  # noqa: BLE001
                logger.bind(process="agents").error(
                    "scheduler weekly tick (boot-catch) failed", error=str(exc),
                )
        while True:
            target = _next_weekly_iso()
            now = datetime.now(tz=UTC)
            delay = (target - now).total_seconds()
            if delay > 0:
                try:
                    await asyncio.sleep(delay)
                except asyncio.CancelledError:
                    return
            try:
                await self._emit_weekly_tick()
            except asyncio.CancelledError:
                return
            except Exception as exc:  # noqa: BLE001
                logger.bind(process="agents").error(
                    "scheduler weekly tick failed", error=str(exc),
                )

    async def _emit_five_min_tick(self) -> None:
        payload: dict[str, Any] = {
            "tick_id": str(uuid.uuid4()),
            "at": datetime.now(tz=UTC).isoformat(),
        }
        await (self._bus_override or get_bus()).publish("tick.5min", payload)
        logger.bind(process="agents").debug(
            "tick.5min emitted", tick_id=payload["tick_id"],
        )

    async def _emit_weekly_tick(self) -> None:
        payload: dict[str, Any] = {
            "tick_id": str(uuid.uuid4()),
            "at": datetime.now(tz=UTC).isoformat(),
        }
        await (self._bus_override or get_bus()).publish("tick.weekly", payload)
        logger.bind(process="agents").info(
            "tick.weekly emitted (wiki lint trigger)",
            tick_id=payload["tick_id"],
        )


_SCHEDULER: Scheduler | None = None


def get_scheduler() -> Scheduler:
    global _SCHEDULER
    if _SCHEDULER is None:
        _SCHEDULER = Scheduler()
    return _SCHEDULER


def reset_scheduler() -> None:
    global _SCHEDULER
    _SCHEDULER = None


__all__ = [
    "DEFAULT_TICK_INTERVAL_SEC",
    "Scheduler",
    "get_scheduler",
    "reset_scheduler",
]
