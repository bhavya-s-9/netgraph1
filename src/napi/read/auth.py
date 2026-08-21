"""NAPI-Read authentication hook (audit gap #15).

The contract: every protected route depends on `require_auth`. In v2 we
accept a static bearer token from `NETGRAPH_NAPI_READ_TOKEN` or — if
`NETGRAPH_INSECURE_DEV=1` — let unauthenticated calls through. v3 swaps
`require_auth` for an OAuth/Entra-ID dependency without touching the route
signatures.

This is a hook, not a fortification — the goal is to ensure there is
exactly one place to swap, so adding real auth later doesn't ripple through
the codebase.
"""

from __future__ import annotations

import os
from typing import Final

from fastapi import HTTPException, Request

ENV_TOKEN: Final[str] = "NETGRAPH_NAPI_READ_TOKEN"
ENV_INSECURE_DEV: Final[str] = "NETGRAPH_INSECURE_DEV"


def _current_token() -> str | None:
    val = os.environ.get(ENV_TOKEN)
    return val if val else None


def _insecure_dev_opt_in() -> bool:
    return (os.environ.get(ENV_INSECURE_DEV) or "").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def require_auth(request: Request) -> str:
    """FastAPI dependency. Returns the resolved tenant_id from the request.

    Tenancy: `X-Tenant-Id` header overrides; default is `"default"`. v3 will
    derive the tenant from the validated JWT instead.
    """
    tenant_id = request.headers.get("x-tenant-id") or "default"
    expected = _current_token()
    if expected is None:
        if _insecure_dev_opt_in():
            return tenant_id
        raise HTTPException(
            status_code=503,
            detail=(
                f"NAPI-Read auth not configured: set {ENV_TOKEN} or "
                f"{ENV_INSECURE_DEV}=1 for dev"
            ),
        )
    auth_header = request.headers.get("authorization", "")
    if not auth_header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="missing bearer token")
    presented = auth_header.removeprefix("Bearer ").strip()
    if presented != expected:
        raise HTTPException(status_code=401, detail="invalid bearer token")
    return tenant_id
