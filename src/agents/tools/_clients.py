"""Shared httpx clients for inter-service tool calls.

One async client per backend service (twin, napi, ingest, sim, verdict).
Process-singletons; opened on first use, closed via `reset_clients()`
at shutdown.

Each client is preconfigured with the inter-service shared key per
`docs_netgraph/04-tenant_propagation.md` § auth conventions.
"""

from __future__ import annotations

import httpx

from src.common.config import settings

_DEFAULT_TIMEOUT_SEC: float = 30.0


_twin: httpx.AsyncClient | None = None
_napi: httpx.AsyncClient | None = None
_ingest: httpx.AsyncClient | None = None


def _build_client(base_url: str) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        base_url=base_url,
        headers={
            "X-Inter-Service-Key": settings.inter_service_key,
            "Accept": "application/json",
        },
        timeout=_DEFAULT_TIMEOUT_SEC,
    )


def get_twin_client() -> httpx.AsyncClient:
    global _twin
    if _twin is None or _twin.is_closed:
        _twin = _build_client(settings.twin_base)
    return _twin


def get_napi_client() -> httpx.AsyncClient:
    global _napi
    if _napi is None or _napi.is_closed:
        _napi = _build_client(settings.napi_base)
    return _napi


def get_ingest_client() -> httpx.AsyncClient:
    global _ingest
    if _ingest is None or _ingest.is_closed:
        _ingest = _build_client(settings.ingest_base)
    return _ingest


async def reset_clients() -> None:
    """Close all open clients (process shutdown helper)."""
    global _twin, _napi, _ingest
    for c in (_twin, _napi, _ingest):
        if c is not None and not c.is_closed:
            await c.aclose()
    _twin = _napi = _ingest = None


__all__ = [
    "get_ingest_client",
    "get_napi_client",
    "get_twin_client",
    "reset_clients",
]
