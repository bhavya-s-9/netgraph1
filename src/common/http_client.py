"""Shared HTTPX async client with inter-service auth + tenant headers + retries.

Use `get_client(service_name)` in agents/twin/napi/etc. when calling another
NetGraph process. Public consumers (e.g. UI) bypass this and use `httpx.AsyncClient`
directly with their own auth.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
from tenacity import (
    AsyncRetrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from src.common.config import settings

_DEFAULT_TIMEOUT = httpx.Timeout(connect=2.0, read=30.0, write=5.0, pool=10.0)


def _default_headers(tenant_id: str | None) -> dict[str, str]:
    headers = {"X-Inter-Service-Key": settings.inter_service_key}
    tid = tenant_id or settings.default_tenant_id
    headers["X-Tenant-Id"] = tid
    return headers


@asynccontextmanager
async def get_client(
    base_url: str | None = None,
    *,
    tenant_id: str | None = None,
    timeout: httpx.Timeout = _DEFAULT_TIMEOUT,
) -> AsyncIterator[httpx.AsyncClient]:
    """Yield an httpx AsyncClient pre-configured with inter-service + tenant headers."""
    async with httpx.AsyncClient(
        base_url=base_url or "",
        headers=_default_headers(tenant_id),
        timeout=timeout,
    ) as client:
        yield client


async def post_with_retry(
    base_url: str,
    path: str,
    *,
    json: Any | None = None,
    tenant_id: str | None = None,
    idempotency_key: str | None = None,
    attempts: int = 3,
) -> httpx.Response:
    """POST with exponential backoff on transport errors and 5xx.

    Retrying a POST is only safe when the server treats it as
    idempotent — typically because the caller supplied an
    `Idempotency-Key`. We refuse to retry on 5xx without one so a
    create-side-effect doesn't fire twice when the server returned 500
    AFTER persisting (the most common ambiguous-5xx case).

    Transport errors (no response made it to the server) are always
    safe to retry, with or without an idempotency key.
    """
    extra_headers: dict[str, str] = {}
    if idempotency_key is not None:
        extra_headers["Idempotency-Key"] = idempotency_key

    if idempotency_key is not None:
        retry_predicate = retry_if_exception_type(
            (httpx.TransportError, httpx.HTTPStatusError)
        )
    else:
        retry_predicate = retry_if_exception_type(httpx.TransportError)

    async for attempt in AsyncRetrying(
        stop=stop_after_attempt(attempts),
        wait=wait_exponential(multiplier=0.5, min=0.5, max=8.0),
        retry=retry_predicate,
        reraise=True,
    ):
        with attempt:
            async with get_client(base_url, tenant_id=tenant_id) as client:
                resp = await client.post(path, json=json, headers=extra_headers)
                if (
                    idempotency_key is not None
                    and 500 <= resp.status_code < 600
                ):
                    raise httpx.HTTPStatusError(
                        f"{resp.status_code}", request=resp.request, response=resp
                    )
                return resp
    # Unreachable; AsyncRetrying always returns or raises
    raise RuntimeError("retry loop fell through")  # pragma: no cover


async def get_with_retry(
    base_url: str,
    path: str,
    *,
    params: dict[str, Any] | None = None,
    tenant_id: str | None = None,
    attempts: int = 3,
) -> httpx.Response:
    """GET with exponential backoff on transport errors and 5xx."""
    async for attempt in AsyncRetrying(
        stop=stop_after_attempt(attempts),
        wait=wait_exponential(multiplier=0.5, min=0.5, max=8.0),
        retry=retry_if_exception_type((httpx.TransportError, httpx.HTTPStatusError)),
        reraise=True,
    ):
        with attempt:
            async with get_client(base_url, tenant_id=tenant_id) as client:
                resp = await client.get(path, params=params)
                if 500 <= resp.status_code < 600:
                    raise httpx.HTTPStatusError(
                        f"{resp.status_code}", request=resp.request, response=resp
                    )
                return resp
    raise RuntimeError("retry loop fell through")  # pragma: no cover


async def post_idempotent(
    base_url: str,
    path: str,
    idempotency_key: str,
    *,
    json: Any | None = None,
    tenant_id: str | None = None,
    attempts: int = 3,
) -> httpx.Response:
    """H52: POST that retries on 5xx; idempotency_key is REQUIRED (positional).

    Use this instead of `post_with_retry` when the server is idempotent on the
    key. The key is required so callers can't accidentally retry side-effecting
    POSTs without opting in.
    """
    return await post_with_retry(
        base_url, path,
        json=json,
        tenant_id=tenant_id,
        idempotency_key=idempotency_key,
        attempts=attempts,
    )


__all__ = ["get_client", "get_with_retry", "post_idempotent", "post_with_retry"]
