"""Twin test fixtures.

These tests hit the user's local Neo4j + Postgres. Sim's bootstrap is
expected to have already populated both stores (verified by Iter 1).
Tests that read-only against the live state are safe; tests that write
must restore state in a teardown step.

`AsyncDriver` binds to whichever event loop creates it. pytest-asyncio
spawns a fresh loop per test, so we reset the driver before every test
to get a clean connection on the active loop.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest

from src.twin.store import get_store, reset_store
from src.twin.store.postgres_client import get_pg, reset_pg


@pytest.fixture(autouse=True)
async def _reset_stores() -> AsyncIterator[None]:
    """Tear down the singleton driver before each test so the new loop
    gets a fresh AsyncDriver."""
    await reset_store()
    await reset_pg()
    yield
    await reset_store()
    await reset_pg()


@pytest.fixture
async def neo4j_available() -> bool:
    store = get_store()
    health = await store.health()
    if not health.reachable:
        pytest.skip(f"neo4j unreachable: {health.error}")
    return True


@pytest.fixture
async def postgres_available() -> bool:
    pg = get_pg()
    health = await pg.health()
    if not health.reachable:
        pytest.skip(f"postgres unreachable: {health.error}")
    return True
