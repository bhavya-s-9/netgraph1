"""WebSocket fan-out hub for `/twin/events`.

Mirror of `src/ingest/ws_hub.py`; per `03-transport_contracts.md`
authentication is `?key=<INTER_SERVICE_KEY>` on connect.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from prometheus_client import Counter

from src.common.logging import logger

# Process-level counter — slow WS subscribers drop events silently
# otherwise. Operators watching the dashboard for delivery loss can
# diff this counter against the publish rate.
_WS_QUEUE_FULL = Counter(
    "twin_ws_queue_full_drops_total",
    "Events dropped because a subscriber's queue was full (slow client).",
    labelnames=("event",),
)


@dataclass(slots=True)
class _Subscriber:
    queue: asyncio.Queue[dict[str, Any]]


class TwinWsHub:
    """Per-process fan-out hub."""

    def __init__(self) -> None:
        self._subscribers: list[_Subscriber] = []
        self._lock = asyncio.Lock()

    async def publish(
        self,
        event: str,
        data: dict[str, Any],
        tenant_id: str | None = None,
    ) -> None:
        envelope = {
            "event": event,
            "timestamp": datetime.now(tz=UTC).isoformat(),
            "tenant_id": tenant_id,
            "data": data,
        }
        async with self._lock:
            subs = list(self._subscribers)
        for sub in subs:
            try:
                sub.queue.put_nowait(envelope)
            except asyncio.QueueFull:
                _WS_QUEUE_FULL.labels(event=event).inc()
                logger.bind(process="twin").warning(
                    "ws subscriber queue full — dropping event",
                    event=event,
                    queue_max=sub.queue.maxsize,
                )

    async def subscribe(self) -> AsyncIterator[dict[str, Any]]:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=256)
        sub = _Subscriber(queue=queue)
        async with self._lock:
            self._subscribers.append(sub)
        try:
            while True:
                event = await queue.get()
                yield event
        finally:
            async with self._lock:
                if sub in self._subscribers:
                    self._subscribers.remove(sub)

    def subscriber_count(self) -> int:
        return len(self._subscribers)

    async def reset(self) -> None:
        async with self._lock:
            # Drain each subscriber queue so in-flight generators unblock
            # rather than dangling after the hub is cleared.
            for sub in self._subscribers:
                while not sub.queue.empty():
                    try:
                        sub.queue.get_nowait()
                    except asyncio.QueueEmpty:
                        break
            self._subscribers.clear()


_HUB: TwinWsHub | None = None


def get_hub() -> TwinWsHub:
    global _HUB
    if _HUB is None:
        _HUB = TwinWsHub()
    return _HUB


def reset_hub() -> None:
    global _HUB
    _HUB = None


__all__ = ["TwinWsHub", "get_hub", "reset_hub"]
