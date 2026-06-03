"""NAPI test fixtures.

Mirrors `tests/twin/conftest.py` but scoped to napi tests. Resets
Neo4j + Postgres pool before each test (AsyncDriver hot-swap for
pytest-asyncio fresh event loops).

Windows note: psycopg's async pool refuses to run on the default
`ProactorEventLoop`. Tests that exercise the Postgres path need
`SelectorEventLoop` instead. We set the policy globally at module
import so pytest-asyncio's auto loop creation uses the selector.
"""

from __future__ import annotations

import asyncio
import sys
from collections.abc import AsyncIterator

import pytest

from src.twin.store import get_store, reset_store
from src.twin.store.postgres_client import get_pg, reset_pg

# Set the event-loop policy at import time so every test in this
# package (and every fixture pytest-asyncio creates) lands on a
# SelectorEventLoop. Required by `psycopg` async on Windows.
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


@pytest.fixture(autouse=True)
async def _reset_stores() -> AsyncIterator[None]:
    await reset_store()
    await reset_pg()
    yield
    await reset_store()
    await reset_pg()


@pytest.fixture
async def neo4j_available() -> bool:
    health = await get_store().health()
    if not health.reachable:
        pytest.skip(f"neo4j unreachable: {health.error}")
    return True


@pytest.fixture
async def postgres_available() -> bool:
    health = await get_pg().health()
    if not health.reachable:
        pytest.skip(f"postgres unreachable: {health.error}")
    return True
