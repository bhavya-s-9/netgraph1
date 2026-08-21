"""TtlCache — TTL, invalidation, and herd-coalescing."""

from __future__ import annotations

import asyncio

import pytest

from src.napi.read import cache as cache_mod
from src.napi.read.cache import TtlCache


@pytest.fixture
def fake_clock(monkeypatch: pytest.MonkeyPatch) -> dict[str, float]:
    state = {"now": 1000.0}
    monkeypatch.setattr(cache_mod.time, "monotonic", lambda: state["now"])
    return state


@pytest.mark.asyncio
async def test_cache_hit_within_ttl(fake_clock: dict[str, float]) -> None:
    cache = TtlCache()
    calls = {"n": 0}

    async def fetch() -> str:
        calls["n"] += 1
        return "config-text"

    a = await cache.get_or_fetch("config", "host-a", fetch)
    b = await cache.get_or_fetch("config", "host-a", fetch)
    assert a == b == "config-text"
    assert calls["n"] == 1
    assert cache.stats.hits == 1
    assert cache.stats.misses == 1


@pytest.mark.asyncio
async def test_cache_miss_after_ttl_expiry(fake_clock: dict[str, float]) -> None:
    cache = TtlCache()
    calls = {"n": 0}

    async def fetch() -> str:
        calls["n"] += 1
        return f"v{calls['n']}"

    a = await cache.get_or_fetch("interface_counters", "host-a", fetch)
    fake_clock["now"] += 10  # TTL for interface_counters is 5s
    b = await cache.get_or_fetch("interface_counters", "host-a", fetch)
    assert a == "v1"
    assert b == "v2"
    assert cache.stats.misses == 2


@pytest.mark.asyncio
async def test_different_query_types_independent_cache(fake_clock: dict[str, float]) -> None:
    cache = TtlCache()

    async def fetch_cfg() -> str:
        return "config"

    async def fetch_bgp() -> str:
        return "bgp"

    a = await cache.get_or_fetch("config", "h", fetch_cfg)
    b = await cache.get_or_fetch("bgp_table", "h", fetch_bgp)
    assert a == "config"
    assert b == "bgp"


@pytest.mark.asyncio
async def test_invalidate_clears_entry(fake_clock: dict[str, float]) -> None:
    cache = TtlCache()
    calls = {"n": 0}

    async def fetch() -> str:
        calls["n"] += 1
        return f"v{calls['n']}"

    await cache.get_or_fetch("config", "h", fetch)
    cache.invalidate("config", "h")
    await cache.get_or_fetch("config", "h", fetch)
    assert calls["n"] == 2
    assert cache.stats.invalidations == 1


@pytest.mark.asyncio
async def test_thundering_herd_coalesces(fake_clock: dict[str, float]) -> None:
    cache = TtlCache()
    calls = {"n": 0}
    gate = asyncio.Event()

    async def slow_fetch() -> str:
        calls["n"] += 1
        await gate.wait()
        return "v"

    async def caller() -> str:
        return await cache.get_or_fetch("config", "h", slow_fetch)

    coros = [asyncio.create_task(caller()) for _ in range(10)]
    await asyncio.sleep(0.01)  # let waiters pile up on the lock
    gate.set()
    results = await asyncio.gather(*coros)
    assert all(r == "v" for r in results)
    assert calls["n"] == 1  # only one upstream call despite 10 concurrent asks
    assert cache.stats.coalesced_waits >= 9


@pytest.mark.asyncio
async def test_invalidate_hostname_clears_all_queries(fake_clock: dict[str, float]) -> None:
    cache = TtlCache()

    async def f() -> str:
        return "x"

    await cache.get_or_fetch("config", "h", f)
    await cache.get_or_fetch("bgp_table", "h", f)
    cache.invalidate_hostname("h")
    assert cache.stats.invalidations == 2
