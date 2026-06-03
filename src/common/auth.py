"""Inter-service + tenant FastAPI middleware.

Every process registers these via `register_common_middleware(app, process_name)`.
Public paths (see `src.common.config.PUBLIC_PATHS`) skip both checks so
`/health` and `/metrics` remain reachable for orchestration.

Iter 8.2 (2026-06-01) — session-cookie → inter-service-key bridge so the
browser-side Operator UI can hit live backends (HTTP + WebSocket) without
storing the inter-service shared key client-side. The browser sends an
opaque session cookie; the middleware maps it to the inter-service key
for the rest of the pipeline. Per F6.11 in `00-project_requirements.md`.

Single-tenant simplification: the session value itself is the operator
identity string (e.g. `operator-charu`). When OIDC lands (NR3), this
becomes a JWT validation hop instead.
"""

from __future__ import annotations

import hashlib
import hmac
import time
from collections.abc import Awaitable, Callable
from secrets import compare_digest
from uuid import UUID

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

from src.common.config import is_public_path, settings
from src.common.logging import logger
from src.common.metrics import ProcessMetrics

RequestHandler = Callable[[Request], Awaitable[Response]]

# F6.11 — browser-set cookie that proxies to the inter-service key.
SESSION_COOKIE_NAME = "netgraph_session"

# Placeholders that MUST never be accepted in production. Treat as
# "no key configured" so empty/default deploys fail closed.
_AUTH_PLACEHOLDERS: frozenset[str] = frozenset({"", "replace-me", "local-dev-shared-key"})


def _key_configured() -> bool:
    """True iff the inter-service key is set to a real value."""
    return settings.inter_service_key not in _AUTH_PLACEHOLDERS


def _verify_inter_service_key(request: Request) -> Response | None:
    """Accept either an explicit `X-Inter-Service-Key` header (process-to-
    process callers) OR a valid signed session cookie (browser callers).

    The cookie path is what makes WebSocket subscriptions from the
    Operator Console work — browsers can't set custom WS headers but they
    DO send cookies on the upgrade request.

    Fails closed if neither the configured key nor a valid cookie is
    present, even when the configured key itself is a placeholder.
    """
    expected = settings.inter_service_key
    received = request.headers.get("X-Inter-Service-Key", "")
    # Require BOTH sides non-empty so an attacker can't replay an empty
    # header against an empty-default config.
    if received and expected and compare_digest(expected, received):
        return None
    # F6.11 — signed session cookie bridge.
    cookie = request.cookies.get(SESSION_COOKIE_NAME, "")
    if cookie and parse_session_cookie(cookie) is not None:
        return None
    return JSONResponse({"error": "inter_service_auth_failed"}, status_code=401)


def _cookie_secret() -> bytes:
    """HMAC key for session cookies. Derived from inter_service_key so a
    single secret in `.env` covers both inter-service auth and cookie
    signing. Domain-separated via the "session-cookie-v1" label.
    """
    return hmac.new(
        settings.inter_service_key.encode("utf-8"),
        b"session-cookie-v1",
        hashlib.sha256,
    ).digest()


def _sign(payload: str) -> str:
    return hmac.new(_cookie_secret(), payload.encode("utf-8"), hashlib.sha256).hexdigest()


def make_session_cookie(operator: str, ttl_seconds: int | None = None) -> str:
    """Mint a signed session cookie binding `operator` to an expiry.

    Format: `<operator>.<expiry_epoch>.<hex_sig>` — the signature covers
    `<operator>.<expiry_epoch>` so the operator identity is tamper-evident.
    """
    if not operator or "." in operator or len(operator) > 64:
        raise ValueError("operator must be 1-64 chars and contain no '.'")
    ttl = ttl_seconds if ttl_seconds is not None else settings.session_ttl_hours * 3600
    expiry = int(time.time()) + int(ttl)
    payload = f"{operator}.{expiry}"
    return f"{payload}.{_sign(payload)}"


def parse_session_cookie(value: str) -> str | None:
    """Verify signature + expiry. Returns the operator on success, None
    otherwise. Requires the inter-service key to be configured — falls
    closed if not, so an empty-key deploy can't accept any cookie.
    """
    if not value or len(value) > 320:
        return None
    if not _key_configured():
        return None
    parts = value.split(".")
    if len(parts) != 3:
        return None
    operator, expiry_str, sig = parts
    if not operator or not expiry_str.isdigit():
        return None
    expected_sig = _sign(f"{operator}.{expiry_str}")
    if not compare_digest(expected_sig, sig):
        return None
    if int(expiry_str) < int(time.time()):
        return None
    return operator


def session_operator(request: Request) -> str | None:
    """Convenience for routes that need the verified operator identity."""
    cookie = request.cookies.get(SESSION_COOKIE_NAME, "")
    return parse_session_cookie(cookie) if cookie else None


class _TenantError(Exception):
    def __init__(self, response: Response) -> None:
        self.response = response


def _resolve_tenant(request: Request) -> str:
    tid_header = request.headers.get("X-Tenant-Id")
    if not tid_header:
        if settings.single_tenant_mode:
            return settings.default_tenant_id
        raise _TenantError(JSONResponse({"error": "tenant_required"}, status_code=400))

    try:
        UUID(tid_header)
    except ValueError as e:
        raise _TenantError(JSONResponse({"error": "invalid_tenant"}, status_code=400)) from e

    return tid_header


def register_common_middleware(
    app: FastAPI, process_name: str, metrics: ProcessMetrics
) -> None:
    """Attach standard middlewares to a FastAPI process.

    - Inter-service auth (skipped for PUBLIC_PATHS)
    - Tenant resolution (default fill-in for single-tenant mode)
    - Request metrics + structured access log
    """

    @app.middleware("http")
    async def common_middleware(request: Request, call_next: RequestHandler) -> Response:
        path = request.url.path
        start = time.perf_counter()

        # CORS preflight (OPTIONS) requests carry no auth cookie or
        # inter-service header — browsers don't include credentials on
        # preflight. Let them through; CORSMiddleware (registered
        # earlier in app_factory) handles the actual policy response.
        is_preflight = request.method == "OPTIONS"

        if not is_public_path(path) and not is_preflight:
            auth_err = _verify_inter_service_key(request)
            if auth_err is not None:
                return auth_err

            try:
                tid = _resolve_tenant(request)
            except _TenantError as e:
                return e.response
            request.state.tenant_id = tid
        elif is_public_path(path):
            request.state.tenant_id = settings.default_tenant_id
        # is_preflight: leave request.state.tenant_id unset so downstream
        # handlers can detect a preflight and not attempt tenant operations.

        try:
            response = await call_next(request)
        except Exception:
            metrics.observe_request(
                request.method, path, 500, time.perf_counter() - start
            )
            logger.bind(process=process_name).exception("unhandled error", path=path)
            return JSONResponse({"error": "internal_error"}, status_code=500)

        duration = time.perf_counter() - start
        metrics.observe_request(request.method, path, response.status_code, duration)
        logger.bind(process=process_name).debug(
            "request handled",
            method=request.method,
            path=path,
            status=response.status_code,
            ms=round(duration * 1000, 2),
        )
        return response


__all__ = [
    "SESSION_COOKIE_NAME",
    "make_session_cookie",
    "parse_session_cookie",
    "register_common_middleware",
    "session_operator",
]
