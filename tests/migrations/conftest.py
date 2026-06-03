"""Migration test fixtures.

Re-exposes the `neo4j_available` + driver-reset fixtures from `tests/twin/`
so migration tests can share the same Neo4j connection pattern without
duplicating logic.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest

from src.twin.store import get_store, reset_store
from src.twin.store.postgres_client import reset_pg


@pytest.fixture(autouse=True)
async def _reset_stores() -> AsyncIterator[None]:
    """Reset the singleton driver before each test so the new loop gets a
    fresh AsyncDriver. Mirrors tests/twin/conftest.py."""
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
