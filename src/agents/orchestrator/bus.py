"""In-process event bus.

Per `docs_netgraph/06-agent_orchestration.md` § "Subscription contract":

- Per-subscription `asyncio.Queue` of fixed size (default 100)
- Per-topic FIFO ordering; cross-topic ordering not guaranteed
- Overflow: incoming event dropped (backpressure) + `EVENT_DROPPED` audit row
- Each subscriber runs in its own asyncio Task pulling from its own queue
- Start/stop via `start()` / `stop()`; clean shutdown drains in-flight handlers

No external broker — single-process, asyncio-only.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from src.agents.audit.chain import AuditEvent
from src.agents.audit.events import EVENT_DROPPED
from src.common.logging import logger

DEFAULT_QUEUE_SIZE: int = 100
SHUTDOWN_DRAIN_TIMEOUT_SEC: float = 5.0


@dataclass(slots=True)
class BusEvent:
    """One event on the bus.

    `event_id` is auto-generated so the dispatcher can correlate audit
    rows to the bus event that triggered them.
    """

    topic: str
    payload: dict[str, Any]
    event_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    published_at: datetime = field(default_factory=lambda: datetime.now(tz=UTC))


Handler = Callable[[BusEvent], Awaitable[None]]


@dataclass(slots=True)
class _Subscription:
    """One handler bound to one topic, with its own queue + reader task."""

    topic: str
    handler: Handler
    queue: asyncio.Queue[BusEvent]
    handler_name: str
    task: asyncio.Task[None] | None = None


class EventBus:
    """In-process event bus. One per Agents process."""

    def __init__(self, *, audit_writer: Any = None) -> None:
        # Map topic → list of subscriptions on that topic.
        self._subs: dict[str, list[_Subscription]] = {}
        self._started: bool = False
        # AuditWriter is injected so tests can pass a fake. None at construction
        # is fine; the bus tries to lazy-resolve via `_get_audit_writer()` when
        # it needs to record an EVENT_DROPPED. If audit isn't available, the
        # overflow is logged + counted but not chained.
        self._audit_writer = audit_writer

    # ---- subscription -------------------------------------------------

    def subscribe(
        self,
        topic: str,
        handler: Handler,
        *,
        queue_size: int = DEFAULT_QUEUE_SIZE,
        handler_name: str | None = None,
    ) -> None:
        """Register `handler` to receive every event published on `topic`.

        Subscribing after `start()` is supported — the bus spawns the
        reader task immediately. Safe to call from the event-loop thread;
        tasks are created synchronously (no yield point between list-append
        and task creation) to prevent a late-subscribe gap.
        """
        if topic == "":
            raise ValueError("topic must be a non-empty string")
        if queue_size < 1:
            raise ValueError("queue_size must be >= 1")
        sub = _Subscription(
            topic=topic,
            handler=handler,
            queue=asyncio.Queue(maxsize=queue_size),
            handler_name=handler_name or getattr(handler, "__qualname__", repr(handler)),
        )
        # Append to the list and create the task in one synchronous block — no
        # await between them prevents start() from racing to create a duplicate
        # task for the same subscription.
        self._subs.setdefault(topic, []).append(sub)
        if self._started and sub.task is None:
            sub.task = asyncio.create_task(
                self._drain_subscription(sub),
                name=f"bus[{topic}:{sub.handler_name}]",
            )

    # ---- lifecycle ----------------------------------------------------

    async def start(self) -> None:
        """Spawn reader tasks for every subscription registered so far."""
        if self._started:
            return
        self._started = True
        for subs in self._subs.values():
            for sub in subs:
                if sub.task is None:
                    sub.task = asyncio.create_task(
                        self._drain_subscription(sub),
                        name=f"bus[{sub.topic}:{sub.handler_name}]",
                    )

    async def stop(self) -> None:
        """Cancel reader tasks; wait briefly for in-flight handlers."""
        if not self._started:
            return
        self._started = False
        tasks: list[asyncio.Task[None]] = []
        for subs in self._subs.values():
            for sub in subs:
                if sub.task is not None and not sub.task.done():
                    sub.task.cancel()
                    tasks.append(sub.task)
        if tasks:
            try:
                await asyncio.wait_for(
                    asyncio.gather(*tasks, return_exceptions=True),
                    timeout=SHUTDOWN_DRAIN_TIMEOUT_SEC,
                )
            except TimeoutError:
                logger.bind(process="agents").warning(
                    "bus shutdown drain timed out",
                    pending=sum(1 for t in tasks if not t.done()),
                )
        for sub in (s for subs in self._subs.values() for s in subs):
            sub.task = None

    # ---- publish ------------------------------------------------------

    async def publish(self, topic: str, payload: dict[str, Any]) -> BusEvent:
        """Enqueue an event for every subscriber on `topic`.

        If a subscriber queue is full the **incoming** event is dropped
        (backpressure). The dropped event is audited as `EVENT_DROPPED`.
        Returns the new BusEvent so callers can correlate it in their
        own audit rows.
        """
        event = BusEvent(topic=topic, payload=payload)
        subs = self._subs.get(topic, ())
        for sub in subs:
            await self._enqueue_with_overflow(sub, event)
        return event

    async def _enqueue_with_overflow(
        self, sub: _Subscription, event: BusEvent
    ) -> None:
        # Try fast path first.
        try:
            sub.queue.put_nowait(event)
            return
        except asyncio.QueueFull:
            pass
        # Queue full: drop the INCOMING event (backpressure) to preserve FIFO
        # ordering of already-queued events. Dropping the oldest would break
        # FIFO — the subscriber would miss an earlier event and process later
        # ones in its place, violating the per-topic ordering guarantee.
        await self._record_drop(sub, event)

    async def _record_drop(self, sub: _Subscription, dropped: BusEvent) -> None:
        logger.bind(process="agents").warning(
            "bus queue overflow — oldest event dropped",
            topic=sub.topic,
            handler=sub.handler_name,
            dropped_event_id=dropped.event_id,
        )
        writer = self._get_audit_writer()
        if writer is None:
            return
        try:
            await writer.write(
                AuditEvent(
                    event_type=EVENT_DROPPED,
                    payload={
                        "topic": sub.topic,
                        "handler": sub.handler_name,
                        "dropped_event_id": dropped.event_id,
                        "published_at": dropped.published_at.isoformat(),
                    },
                )
            )
        except Exception as exc:  # noqa: BLE001 — audit must not break the bus
            logger.bind(process="agents").error(
                "audit write for EVENT_DROPPED failed",
                error=str(exc),
            )

    def _get_audit_writer(self) -> Any:
        if self._audit_writer is not None:
            return self._audit_writer
        # Late-bind to avoid an import cycle at module-load time.
        try:
            from src.agents.audit import get_writer  # type: ignore[attr-defined]
        except ImportError:
            return None
        try:
            return get_writer()
        except Exception:  # pragma: no cover — defensive
            return None

    # ---- reader -------------------------------------------------------

    async def _drain_subscription(self, sub: _Subscription) -> None:
        """Per-subscription reader loop. Pulls events; invokes handler.

        A handler exception does NOT kill the reader — it is logged.
        Cancellation propagates cleanly (returns immediately).
        """
        while True:
            try:
                event = await sub.queue.get()
            except asyncio.CancelledError:
                return
            try:
                await sub.handler(event)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001
                logger.bind(process="agents").error(
                    "bus handler raised",
                    topic=sub.topic,
                    handler=sub.handler_name,
                    event_id=event.event_id,
                    error=str(exc),
                )
            finally:
                sub.queue.task_done()


# ---- process-singleton -----------------------------------------------

_BUS: EventBus | None = None


def get_bus() -> EventBus:
    """Return the process-singleton EventBus, creating it on first use."""
    global _BUS
    if _BUS is None:
        _BUS = EventBus()
    return _BUS


def reset_bus() -> None:
    """Drop the singleton (test helper). Caller is responsible for `stop()`."""
    global _BUS
    _BUS = None


__all__ = [
    "BusEvent",
    "DEFAULT_QUEUE_SIZE",
    "EventBus",
    "Handler",
    "get_bus",
    "reset_bus",
]
