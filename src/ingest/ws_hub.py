"""WebSocket fan-out hub for `/situations/stream`.

Per `docs_netgraph/09-api_reference.md` § WebSocket events and
`03-transport_contracts.md` § "Per-process WebSocket endpoints".

Hub owns a list of connected clients; the pipeline calls `publish(event)`
and the hub serialises + writes to every client. Failed sends drop the
client. Per `03-transport_contracts.md` auth: `?key=<INTER_SERVICE_KEY>`
query param validated before upgrade.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from prometheus_client import Counter

from src.common.logging import logger

_WS_QUEUE_FULL = Counter(
    "ingest_ws_queue_full_drops_total",
    "Events dropped because a subscriber's queue was full (slow client).",
    labelnames=("event",),
)


@dataclass(slots=True)
class _Subscriber:
    queue: asyncio.Queue[dict[str, Any]]


class WsHub:
    """Per-process fan-out hub. One instance covers all WS endpoints."""

    def __init__(self) -> None:
        self._subscribers: list[_Subscriber] = []
        self._lock = asyncio.Lock()

    async def publish(self, event: str, data: dict[str, Any],
                      tenant_id: str | None = None) -> None:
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
                logger.bind(process="ingest").warning(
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
            self._subscribers.clear()


def serialize(event: dict[str, Any]) -> str:
    """JSON-serialise with sane defaults for datetime."""
    return json.dumps(event, default=str, separators=(",", ":"))


_HUB: WsHub | None = None


def get_hub() -> WsHub:
    global _HUB
    if _HUB is None:
        _HUB = WsHub()
    return _HUB


def reset_hub() -> None:
    global _HUB
    if _HUB is not None:
        logger.bind(process="ingest").debug("ws hub reset")
    _HUB = None


__all__ = ["WsHub", "get_hub", "reset_hub", "serialize"]
