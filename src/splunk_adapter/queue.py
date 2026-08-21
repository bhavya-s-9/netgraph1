"""Bounded async queue with overflow telemetry and worker pool.

A real incident at OBS scale generates 5–50k events/min. At ~20 ms per event
through normalisation + dedup, a single coroutine can drain ~3k/min — far
short of incident volume. We run a configurable worker pool (default 8;
audit gap #5 calls for ~17 at peak).

The receive endpoint never blocks: `submit()` is non-blocking; if the queue
is full it bumps `overflow` and returns False. Splunk's HEC retries on
non-200 responses, so the receiver still acknowledges receipt — we just
record the drop.

Audit gap #7: processor exceptions trigger bounded retry with exponential
backoff. After `max_retries` the event is logged as failed and discarded
(never blocks the worker).
"""

from __future__ import annotations

import asyncio
import contextlib
import random
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

DEFAULT_CAPACITY = 10_000
DEFAULT_WORKERS = 8
DEFAULT_MAX_RETRIES = 3
DEFAULT_RETRY_BASE_SECONDS = 0.05

ProcessorFn = Callable[[dict[str, Any]], Awaitable[None]]


@dataclass
class QueueStats:
    enqueued: int = 0
    processed: int = 0
    overflow: int = 0
    failed: int = 0
    retries: int = 0
    high_watermark: int = 0


@dataclass
class BoundedEventQueue:
    """Bounded queue with a worker pool of `worker_count` concurrent drainers."""

    capacity: int = DEFAULT_CAPACITY
    worker_count: int = DEFAULT_WORKERS
    max_retries: int = DEFAULT_MAX_RETRIES
    retry_base_seconds: float = DEFAULT_RETRY_BASE_SECONDS
    _q: asyncio.Queue[dict[str, Any]] = field(init=False)
    _workers: list[asyncio.Task[None]] = field(init=False, default_factory=list)
    _processor: ProcessorFn | None = field(init=False, default=None)
    stats: QueueStats = field(default_factory=QueueStats)

    def __post_init__(self) -> None:
        self._q = asyncio.Queue(maxsize=self.capacity)

    def submit(self, payload: dict[str, Any]) -> bool:
        try:
            self._q.put_nowait(payload)
        except asyncio.QueueFull:
            self.stats.overflow += 1
            return False
        self.stats.enqueued += 1
        self.stats.high_watermark = max(self.stats.high_watermark, self._q.qsize())
        return True

    async def start(self, processor: ProcessorFn) -> None:
        """Spawn `worker_count` drain tasks. Idempotent."""
        if self._workers and any(not w.done() for w in self._workers):
            return
        self._processor = processor
        self._workers = [
            asyncio.create_task(self._run(), name=f"splunk_adapter_worker_{i}")
            for i in range(self.worker_count)
        ]

    async def stop(self) -> None:
        for w in self._workers:
            w.cancel()
        for w in self._workers:
            with contextlib.suppress(asyncio.CancelledError):
                await w
        self._workers = []

    async def drain(self, timeout: float = 5.0) -> None:
        """Wait until every submitted event has been processed (including
        any retries). Returns silently on timeout."""
        try:
            await asyncio.wait_for(self._q.join(), timeout=timeout)
        except TimeoutError:
            return

    async def _process_with_retry(self, payload: dict[str, Any]) -> None:
        assert self._processor is not None
        attempt = 0
        while True:
            try:
                await self._processor(payload)
                self.stats.processed += 1
                return
            except Exception:
                attempt += 1
                if attempt > self.max_retries:
                    self.stats.failed += 1
                    return
                self.stats.retries += 1
                # Exponential backoff with full jitter.
                delay = self.retry_base_seconds * (2 ** (attempt - 1))
                await asyncio.sleep(delay * (0.5 + random.random() * 0.5))

    async def _run(self) -> None:
        while True:
            payload = await self._q.get()
            try:
                await self._process_with_retry(payload)
            finally:
                self._q.task_done()

    def qsize(self) -> int:
        return self._q.qsize()

    def utilisation(self) -> float:
        return self._q.qsize() / self.capacity if self.capacity else 0.0
