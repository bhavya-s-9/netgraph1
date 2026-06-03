"""FastAPI app factory shared by every NetGraph process.

Wires the standard middleware, `/health`, `/ready`, `/metrics`, and graceful
shutdown handlers. Each process consumes this and registers its domain
routers on top.

Windows note: psycopg's async pool (used by Twin + NAPI) refuses to run on
the default `ProactorEventLoop`. Setting `WindowsSelectorEventLoopPolicy`
at module import time fixes both processes — every backend imports
`create_app` from here before its lifespan starts, so the policy is in
place before any event loop spins up.
"""

from __future__ import annotations

import asyncio
import sys
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware

from src.common.auth import register_common_middleware
from src.common.config import settings
from src.common.logging import configure_logging, logger
from src.common.metrics import make_registry, render_metrics

# Fix Iter-0 health 503 on Windows: psycopg async needs Selector loop.
# Set before any process imports its app or spins up a lifespan loop.
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

ReadinessFn = Callable[[], Awaitable[bool] | bool]


def create_app(
    *,
    process_name: str,
    title: str,
    readiness: ReadinessFn | None = None,
    description: str | None = None,
    lifespan: Any = None,
) -> FastAPI:
    """Build a base FastAPI app with NetGraph standard plumbing.

    Args:
        process_name: short name (`sim`, `ingest`, etc.) for logs + metrics labels.
        title: OpenAPI title.
        readiness: optional async/sync probe returning True when ready. Defaults
            to "always ready" for early-iteration shells.
        description: optional OpenAPI description.
        lifespan: optional async context manager `(FastAPI) -> AsyncIterator[None]`
            that runs **inside** the default startup/shutdown logging. Used by
            the agents process (Iter 6) to bootstrap the EventBus + register
            all seven agents.

    The caller adds domain routers via `app.include_router(...)` after construction.
    """
    configure_logging(process_name)
    registry, metrics = make_registry(process_name)
    extra_lifespan = lifespan

    @asynccontextmanager
    async def default_lifespan(app_: FastAPI) -> AsyncIterator[None]:
        logger.bind(process=process_name).info("process startup complete")
        if extra_lifespan is not None:
            async with extra_lifespan(app_):
                try:
                    yield
                finally:
                    logger.bind(process=process_name).info("process shutdown")
            return
        try:
            yield
        finally:
            logger.bind(process=process_name).info("process shutdown")

    lifespan = default_lifespan  # noqa: F841 — keeps the original name used below

    app = FastAPI(
        title=title,
        description=description or "",
        version="0.0.1",
        lifespan=lifespan,
    )
    app.state.process_name = process_name
    app.state.registry = registry
    app.state.metrics = metrics

    # Register auth FIRST, then CORS. Starlette's middleware stack is
    # LIFO — the LAST-added middleware is the OUTERMOST one, so it
    # wraps every response (including 401s and 500s) and gets to add
    # `Access-Control-Allow-Origin` headers even on error paths.
    # Reversing this leaves error responses bare-headed → browser CORS
    # rejects them and the UI sees blank failures.
    register_common_middleware(app, process_name, metrics)

    # H46: Verdict Oracle must NOT include the sim UI origin — the sim UI
    # is an untrusted origin from Verdict Oracle's perspective.
    if process_name == "verdict_oracle":
        _ui_origins = [
            f"http://127.0.0.1:{settings.port_ui}",
            f"http://localhost:{settings.port_ui}",
        ]
    else:
        _ui_origins = [
            f"http://127.0.0.1:{settings.port_ui}",
            f"http://localhost:{settings.port_ui}",
            f"http://127.0.0.1:{settings.port_sim_ui}",
            f"http://localhost:{settings.port_sim_ui}",
        ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_ui_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Inter-Service-Key", "X-Tenant-Id"],
    )

    @app.get("/health", tags=["meta"])
    async def health() -> dict[str, Any]:
        return {"status": "healthy", "process": process_name}

    @app.get("/ready", tags=["meta"])
    async def ready() -> Response:
        if readiness is None:
            return Response(
                content=f'{{"status":"ready","process":"{process_name}"}}',
                media_type="application/json",
                status_code=200,
            )

        try:
            result = readiness()
            if hasattr(result, "__await__"):
                result = await result
            ok = bool(result)
        except Exception:  # pragma: no cover - readiness probes shouldn't raise
            logger.bind(process=process_name).exception("readiness probe failed")
            ok = False

        if not ok:
            return Response(
                content=f'{{"status":"not_ready","process":"{process_name}"}}',
                media_type="application/json",
                status_code=503,
            )
        return Response(
            content=f'{{"status":"ready","process":"{process_name}"}}',
            media_type="application/json",
            status_code=200,
        )

    @app.get("/metrics", tags=["meta"])
    async def metrics_endpoint() -> Response:
        body, content_type = render_metrics(registry)
        return Response(content=body, media_type=content_type)

    return app


__all__ = ["create_app"]
