"""Push oper-state changes to Twin on PROMOTED.

Per `docs_netgraph/03-transport_contracts.md` § "Ingest → Twin: oper-status
sync" + Iter 3 decision #8 (robust retry, Twin endpoint stub lands in
Iter 4). Uses `tenacity` exponential backoff (1s, 2s, 4s, max 30s) and
`circuitbreaker` for fail-fast on persistent Twin outage.

When Twin is unreachable or the breaker is open, failed syncs queue to a
bounded in-memory list (10 000 per `03-transport_contracts.md` "Buffering
and durability") and replay on the next successful sync.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx
from circuitbreaker import CircuitBreakerError, circuit
from tenacity import (
    AsyncRetrying,
    RetryError,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from src.common.config import settings
from src.common.logging import logger

MAX_QUEUE = 10_000
HTTP_TIMEOUT_SEC = 5.0
RETRY_ATTEMPTS = 4
BREAKER_FAIL_THRESHOLD = 5
BREAKER_RECOVERY_SEC = 30


@dataclass(slots=True)
class SyncPayload:
    device: str
    property: str
    value: Any
    observed_at: datetime
    source_alarm_id: str
    tenant_id: str
    attempts: int = 0


@dataclass(slots=True)
class TwinSyncStats:
    posted: int = 0
    queued: int = 0
    replayed: int = 0
    dropped: int = 0
    breaker_open_count: int = 0

    def reset(self) -> None:
        self.posted = 0
        self.queued = 0
        self.replayed = 0
        self.dropped = 0
        self.breaker_open_count = 0


class TwinSyncClient:
    """Outbound client for /twin/sync. Lifecycle-managed by the app."""

    def __init__(
        self,
        *,
        base_url: str | None = None,
        timeout_sec: float = HTTP_TIMEOUT_SEC,
    ) -> None:
        self._base_url = base_url or settings.twin_base
        self._timeout = timeout_sec
        self._queue: deque[SyncPayload] = deque(maxlen=MAX_QUEUE)
        self._lock = asyncio.Lock()
        self._client: httpx.AsyncClient | None = None
        self.stats = TwinSyncStats()

    async def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self._base_url,
                timeout=self._timeout,
                headers={
                    "X-Inter-Service-Key": settings.inter_service_key,
                    "X-Tenant-Id": settings.default_tenant_id,
                },
            )
        return self._client

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def sync(self, payload: SyncPayload) -> bool:
        """Try to POST; on failure, queue. Returns True if delivered."""
        ok = await self._do_post(payload)
        if ok:
            self.stats.posted += 1
            await self._replay_queue()
        else:
            await self._enqueue(payload)
        return ok

    async def _do_post(self, payload: SyncPayload) -> bool:
        try:
            await self._post_with_retry(payload)
            return True
        except CircuitBreakerError:
            self.stats.breaker_open_count += 1
            logger.bind(process="ingest").warning(
                "twin sync breaker open", device=payload.device,
                queue_depth=len(self._queue),
            )
            return False
        except RetryError:
            return False
        except Exception:
            logger.bind(process="ingest").exception(
                "twin sync unexpected error", device=payload.device,
            )
            return False

    async def _post_with_retry(self, payload: SyncPayload) -> None:
        async for attempt in AsyncRetrying(
            stop=stop_after_attempt(RETRY_ATTEMPTS),
            wait=wait_exponential(multiplier=1, min=1, max=30),
            retry=retry_if_exception_type(httpx.HTTPError),
            reraise=True,
        ):
            with attempt:
                payload.attempts += 1
                await self._raw_post(payload)

    @circuit(  # type: ignore[untyped-decorator]
        failure_threshold=BREAKER_FAIL_THRESHOLD,
        recovery_timeout=BREAKER_RECOVERY_SEC,
        expected_exception=httpx.HTTPError,
    )
    async def _raw_post(self, payload: SyncPayload) -> None:
        client = await self._http()
        body = {
            "device": payload.device,
            "property": payload.property,
            "value": payload.value,
            "observed_at": payload.observed_at.isoformat(),
            "source_alarm_id": payload.source_alarm_id,
        }
        resp = await client.post(
            "/twin/sync",
            json=body,
            headers={"Idempotency-Key": payload.source_alarm_id},
        )
        resp.raise_for_status()

    async def _enqueue(self, payload: SyncPayload) -> None:
        async with self._lock:
            if len(self._queue) == MAX_QUEUE:
                # Drop oldest per "Buffering and durability" rule.
                self._queue.popleft()
                self.stats.dropped += 1
            self._queue.append(payload)
            self.stats.queued += 1

    async def _replay_queue(self) -> None:
        # Replay opportunistically; bail on first failure (breaker may be open).
        while self._queue:
            async with self._lock:
                if not self._queue:
                    return
                queued = self._queue.popleft()
            try:
                await self._post_with_retry(queued)
                self.stats.replayed += 1
            except (httpx.HTTPError, RetryError, CircuitBreakerError):
                # Push it back to the front and stop replaying — but only if
                # the queue isn't full; if full, drop the replayed item to
                # prevent appendleft from evicting a newer item (maxlen evicts
                # from the right/newest end).
                async with self._lock:
                    if len(self._queue) < MAX_QUEUE:
                        self._queue.appendleft(queued)
                    else:
                        self.stats.dropped += 1
                        logger.bind(process="ingest").warning(
                            "replay queue full — replayed payload dropped",
                            device=queued.device,
                            queue_depth=MAX_QUEUE,
                        )
                return

    @property
    def queue_depth(self) -> int:
        return len(self._queue)

    async def reset(self) -> None:
        async with self._lock:
            self._queue.clear()
            self.stats.reset()


def make_payload(
    *,
    device: str,
    property: str,    # noqa: A002 — match TMF wire schema
    value: Any,
    source_alarm_id: str,
    tenant_id: str | None = None,
    observed_at: datetime | None = None,
) -> SyncPayload:
    return SyncPayload(
        device=device,
        property=property,
        value=value,
        observed_at=observed_at or datetime.now(tz=UTC),
        source_alarm_id=source_alarm_id,
        tenant_id=tenant_id or settings.default_tenant_id,
    )


_CLIENT: TwinSyncClient | None = None


def get_twin_sync() -> TwinSyncClient:
    global _CLIENT
    if _CLIENT is None:
        _CLIENT = TwinSyncClient()
    return _CLIENT


async def reset_twin_sync() -> None:
    global _CLIENT
    if _CLIENT is not None:
        with contextlib.suppress(Exception):
            await _CLIENT.aclose()
        await _CLIENT.reset()
    _CLIENT = None


_ = field    # appease ruff when dataclass uses no factory


__all__ = [
    "SyncPayload",
    "TwinSyncClient",
    "TwinSyncStats",
    "get_twin_sync",
    "make_payload",
    "reset_twin_sync",
]
