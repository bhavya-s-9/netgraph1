"""Iter 14 F5 — agent-metrics tile data endpoint.

Pin the response shape so the Iter 13 UI tile can map straight into
<AgentMetricsTile> props without re-typing. Uses a fake PG cursor so
no live Postgres is needed.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any
from unittest.mock import patch

import pytest

from src.agents.routes import health_metrics as f5_module


class _FakeCursor:
    def __init__(self, rows: list[tuple[Any, ...]]) -> None:
        self._rows = rows

    async def execute(self, *_a: Any, **_kw: Any) -> None:
        return None

    async def __aenter__(self) -> "_FakeCursor":
        return self

    async def __aexit__(self, *_a: Any) -> None:
        return None

    def __aiter__(self) -> "_FakeCursor":
        self._iter = iter(self._rows)
        return self

    async def __anext__(self) -> tuple[Any, ...]:
        try:
            return next(self._iter)
        except StopIteration as e:
            raise StopAsyncIteration from e


class _FakeConn:
    def __init__(self, rows: list[tuple[Any, ...]]) -> None:
        self._rows = rows

    def cursor(self) -> _FakeCursor:
        return _FakeCursor(self._rows)

    async def __aenter__(self) -> "_FakeConn":
        return self

    async def __aexit__(self, *_a: Any) -> None:
        return None


class _FakePg:
    def __init__(self, rows: list[tuple[Any, ...]]) -> None:
        self._rows = rows

    @asynccontextmanager
    async def conn(self):
        yield _FakeConn(self._rows)


class _FakeRequest:
    def __init__(self) -> None:
        class _S:
            tenant_id = "00000000-0000-0000-0000-000000000001"
        self.state = _S()


def _run(coro):
    return asyncio.get_event_loop().run_until_complete(coro)


@pytest.mark.fast
async def test_empty_table_returns_zero_state() -> None:
    fake = _FakePg(rows=[])
    with patch.object(f5_module, "get_pg", return_value=fake):
        out = await f5_module.agent_health_metrics(_FakeRequest())
    assert out == {
        "agents": [],
        "totals": {
            "total_runs_last_5min": 0,
            "total_errors_last_5min": 0,
            "agent_class_count": 0,
            "newest_update_at": None,
        },
    }


@pytest.mark.fast
async def test_response_shape_matches_ui_tile_contract() -> None:
    """Pin the field names so the Iter 13 tile can render directly."""
    now = datetime(2026, 6, 1, 15, 0, tzinfo=UTC)
    rows = [
        (
            "troubleshooting",
            14, 0, 6.4, 3, None,
            [],  # trending_topics already-decoded list
            now,
        ),
        (
            "planning",
            8, 1, 9.1, 2, 4.6,
            ["sla_breach", "sr_policy"],
            now,
        ),
    ]
    fake = _FakePg(rows=rows)
    with patch.object(f5_module, "get_pg", return_value=fake):
        out = await f5_module.agent_health_metrics(_FakeRequest())

    assert len(out["agents"]) == 2
    first = out["agents"][0]
    assert set(first.keys()) == {
        "agent_class", "runs_last_5min", "errors_last_5min",
        "avg_runtime_sec", "active_situations", "csat_score_avg",
        "trending_topics", "updated_at",
    }
    # Totals roll up correctly.
    assert out["totals"]["total_runs_last_5min"] == 22
    assert out["totals"]["total_errors_last_5min"] == 1
    assert out["totals"]["agent_class_count"] == 2
    assert out["totals"]["newest_update_at"] == now.isoformat()


@pytest.mark.fast
async def test_postgres_failure_degrades_to_zero_state() -> None:
    """An unreachable PG must not 500 the endpoint — the UI tile renders
    "no data" rather than breaking the whole Health tab."""

    class _BrokenPg:
        @asynccontextmanager
        async def conn(self):
            raise RuntimeError("postgres down")
            yield  # unreachable; satisfies typing

    with patch.object(f5_module, "get_pg", return_value=_BrokenPg()):
        out = await f5_module.agent_health_metrics(_FakeRequest())
    assert out["agents"] == []
    assert out["totals"]["agent_class_count"] == 0
