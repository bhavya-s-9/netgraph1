"""Saved-search poller — safety net under the webhook.

Every N seconds, poll for new results and feed them into the same submission
pipeline the webhook uses.

Audit gap #8: the LRU used to key on `(host, time, code)`. Splunk's `time`
field differs between the webhook-arrival path and the poll-batch-read path
for the same logical event (millisecond skew, indexer time vs source time).
We now key on a content hash that ignores `time` so cross-path dedup works.

Audit gap #10: v2 fetches via HTTP from the sim service rather than importing
the sim ring in-process. The default fetcher hits
`http://127.0.0.1:8001/splunk-sim/recent`. Tests can pass a custom fetcher
to bypass the network without re-introducing the import coupling.

v3 swap: point at `services/search/jobs/{sid}/results` on real Splunk.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import os
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

import httpx

DEFAULT_INTERVAL_SECONDS = 30.0
DEFAULT_LRU_SIZE = 4096
DEFAULT_PEEK_SIZE = 256
DEFAULT_SIM_RING_URL = os.environ.get(
    "NETGRAPH_SIM_RING_URL", "http://127.0.0.1:8001/splunk-sim/recent"
)

SubmitFn = Callable[[dict[str, Any]], bool]
FetchFn = Callable[[int], Awaitable[list[dict[str, Any]]]]


@dataclass
class PollerStats:
    ticks: int = 0
    events_polled: int = 0
    events_forwarded: int = 0
    events_seen_skipped: int = 0
    events_overflow: int = 0
    fetch_failures: int = 0
    last_tick_at: float | None = None


def _content_signature(payload: dict[str, Any]) -> str:
    """Stable hash of content fields that identify the *logical* event.

    Excludes `time` because webhook vs poll paths see different timestamps for
    the same underlying syslog/SNMP event. Includes the message body so two
    distinct events with the same code don't collide.
    """
    body = payload.get("event") if isinstance(payload.get("event"), dict) else {}
    sig_input = {
        "host": payload.get("host"),
        "sourcetype": payload.get("sourcetype"),
        "code": body.get("code") if isinstance(body, dict) else None,
        "interface": body.get("interface") if isinstance(body, dict) else None,
        "message": body.get("message") if isinstance(body, dict) else None,
    }
    blob = json.dumps(sig_input, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


@dataclass
class SavedSearchPoller:
    submit: SubmitFn
    fetch: FetchFn
    interval_seconds: float = DEFAULT_INTERVAL_SECONDS
    peek_size: int = DEFAULT_PEEK_SIZE
    lru_size: int = DEFAULT_LRU_SIZE
    _task: asyncio.Task[None] | None = field(init=False, default=None)
    _seen: OrderedDict[str, None] = field(init=False, default_factory=OrderedDict)
    stats: PollerStats = field(default_factory=PollerStats)

    def mark_seen(self, sig: str) -> bool:
        if sig in self._seen:
            self._seen.move_to_end(sig)
            return True
        self._seen[sig] = None
        if len(self._seen) > self.lru_size:
            self._seen.popitem(last=False)
        return False

    async def start(self) -> None:
        if self._task is not None and not self._task.done():
            return
        self._task = asyncio.create_task(self._run(), name="splunk_adapter_poller")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    async def tick_once(self) -> None:
        """Run one poll cycle. Public for tests."""
        self.stats.ticks += 1
        self.stats.last_tick_at = time.time()
        try:
            results = await self.fetch(self.peek_size)
        except Exception:
            self.stats.fetch_failures += 1
            return
        for payload in results:
            self.stats.events_polled += 1
            sig = _content_signature(payload)
            if self.mark_seen(sig):
                self.stats.events_seen_skipped += 1
                continue
            ok = self.submit(payload)
            if ok:
                self.stats.events_forwarded += 1
            else:
                self.stats.events_overflow += 1

    async def _run(self) -> None:
        while True:
            await self.tick_once()
            await asyncio.sleep(self.interval_seconds)


async def fetch_from_sim_http(peek_n: int) -> list[dict[str, Any]]:
    """v2 default — fetch from sim service over HTTP (audit gap #10).

    Keeps the v2/v3 boundary stable: in v3 the URL becomes Splunk's REST API.
    """
    url = f"{DEFAULT_SIM_RING_URL}?limit={peek_n}"
    async with httpx.AsyncClient(timeout=5.0) as client:
        r = await client.get(url)
        r.raise_for_status()
        body = r.json()
    if isinstance(body, list):
        return body
    if isinstance(body, dict) and isinstance(body.get("results"), list):
        return body["results"]
    return []


async def fetch_from_sim_ring(peek_n: int) -> list[dict[str, Any]]:
    """In-process fallback — kept for tests that can't run the sim HTTP server."""
    from src.sim.splunk_emitter import ring

    events = ring().peek(peek_n)
    return [ev.to_hec() for ev in events]
