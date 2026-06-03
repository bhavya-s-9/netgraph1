"""Unit-level checks for the aggregate `/topology/links` endpoint.

Doesn't require live Neo4j. Asserts the Cypher shape (canonical edge
direction + filter assembly) by exercising ``Neo4jStore.list_all_links``
+ ``count_all_links`` against a recording fake session.

Iter 10 backlog (2026-06-01).
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any

import pytest

from src.twin.store.neo4j_client import Neo4jStore


class _RecordingResult:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows

    def __aiter__(self) -> "_RecordingResult":
        self._iter = iter(self._rows)
        return self

    async def __anext__(self) -> dict[str, Any]:
        try:
            return next(self._iter)
        except StopIteration as e:
            raise StopAsyncIteration from e

    async def single(self) -> dict[str, Any] | None:
        return self._rows[0] if self._rows else None


class _RecordingSession:
    def __init__(self, calls: list[tuple[str, dict[str, Any]]]) -> None:
        self._calls = calls

    async def run(self, query: str, **kwargs: Any) -> _RecordingResult:
        self._calls.append((query, kwargs))
        if "count(r)" in query:
            return _RecordingResult([{"n": 42}])
        return _RecordingResult([])


@asynccontextmanager
async def _fake_session_ctx(
    calls: list[tuple[str, dict[str, Any]]],
):
    yield _RecordingSession(calls)


@pytest.fixture()
def store_with_recording_session(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[Neo4jStore, list[tuple[str, dict[str, Any]]]]:
    store = Neo4jStore.__new__(Neo4jStore)  # bypass __init__ (no driver)
    calls: list[tuple[str, dict[str, Any]]] = []

    def _session(self: Neo4jStore) -> Any:
        return _fake_session_ctx(calls)

    monkeypatch.setattr(Neo4jStore, "session", _session)
    return store, calls


@pytest.mark.fast
async def test_list_all_links_uses_canonical_edge_direction(
    store_with_recording_session: tuple[
        Neo4jStore, list[tuple[str, dict[str, Any]]],
    ],
) -> None:
    store, calls = store_with_recording_session
    await store.list_all_links(limit=10, offset=0)
    assert len(calls) == 1
    query, params = calls[0]
    # Canonical edge direction — exactly-once per undirected edge.
    assert "a.hostname < b.hostname" in query
    assert "MATCH (a:Device)-[r:CONNECTED_TO]->(b:Device)" in query
    assert params["limit"] == 10
    assert params["offset"] == 0


@pytest.mark.fast
async def test_list_all_links_adds_link_type_filter(
    store_with_recording_session: tuple[
        Neo4jStore, list[tuple[str, dict[str, Any]]],
    ],
) -> None:
    store, calls = store_with_recording_session
    await store.list_all_links(link_type="backbone")
    query, params = calls[0]
    assert "r.link_type = $link_type" in query
    assert params["link_type"] == "backbone"


@pytest.mark.fast
async def test_list_all_links_adds_flex_algo_filter(
    store_with_recording_session: tuple[
        Neo4jStore, list[tuple[str, dict[str, Any]]],
    ],
) -> None:
    store, calls = store_with_recording_session
    await store.list_all_links(flex_algo_id=129)
    query, params = calls[0]
    assert "r.flex_algo_id = $flex_algo_id" in query
    assert params["flex_algo_id"] == 129


@pytest.mark.fast
async def test_list_all_links_combines_site_and_sr_policy_filters(
    store_with_recording_session: tuple[
        Neo4jStore, list[tuple[str, dict[str, Any]]],
    ],
) -> None:
    store, calls = store_with_recording_session
    await store.list_all_links(site="PAR", sr_policy_id="srp-PAR-LON-001")
    query, params = calls[0]
    assert "(a.site = $site OR b.site = $site)" in query
    assert "r.sr_policy_id = $sr_policy_id" in query
    assert params["site"] == "PAR"
    assert params["sr_policy_id"] == "srp-PAR-LON-001"


@pytest.mark.fast
async def test_count_all_links_returns_record_value(
    store_with_recording_session: tuple[
        Neo4jStore, list[tuple[str, dict[str, Any]]],
    ],
) -> None:
    store, _ = store_with_recording_session
    total = await store.count_all_links()
    assert total == 42
