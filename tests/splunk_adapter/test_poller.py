"""Saved-search poller — safety-net behaviour."""

from __future__ import annotations

import pytest

from src.splunk_adapter.poller import SavedSearchPoller, _content_signature


@pytest.mark.asyncio
async def test_poller_forwards_only_new_events() -> None:
    """Audit gap #8: signature must be content-based, not time-based, so the
    same logical event arriving via webhook AND via poller dedups across paths."""
    submitted: list[dict] = []

    def submit(payload: dict) -> bool:
        submitted.append(payload)
        return True

    # Same content twice (different `time` values — webhook vs poll-batch) must
    # collapse; a new event with a distinct code must pass.
    rounds = iter(
        [
            [{"host": "A", "sourcetype": "x", "time": 1, "event": {"code": "X"}}],
            [
                {"host": "A", "sourcetype": "x", "time": 1, "event": {"code": "X"}},   # seen
                {"host": "A", "sourcetype": "x", "time": 99, "event": {"code": "X"}},  # seen — content identical
                {"host": "A", "sourcetype": "x", "time": 2, "event": {"code": "Y"}},   # new content
            ],
        ]
    )

    async def fetch(n: int) -> list[dict]:
        return next(rounds, [])

    poller = SavedSearchPoller(submit=submit, fetch=fetch, interval_seconds=10)
    await poller.tick_once()
    await poller.tick_once()
    assert poller.stats.events_polled == 4
    assert poller.stats.events_forwarded == 2  # 1 first-tick + 1 new code on second tick
    assert poller.stats.events_seen_skipped == 2
    assert len(submitted) == 2


@pytest.mark.asyncio
async def test_poller_counts_overflow() -> None:
    def submit(payload: dict) -> bool:
        return False  # always reject (simulate queue full)

    async def fetch(n: int) -> list[dict]:
        # Distinct content to bypass the LRU.
        return [
            {"host": f"A{i}", "sourcetype": "x", "time": i, "event": {"code": f"Y{i}"}}
            for i in range(3)
        ]

    poller = SavedSearchPoller(submit=submit, fetch=fetch, interval_seconds=10)
    await poller.tick_once()
    assert poller.stats.events_overflow == 3
    assert poller.stats.events_forwarded == 0


@pytest.mark.asyncio
async def test_poller_swallows_fetch_exception() -> None:
    async def fetch(n: int) -> list[dict]:
        raise RuntimeError("upstream down")

    def submit(payload: dict) -> bool:
        return True

    poller = SavedSearchPoller(submit=submit, fetch=fetch, interval_seconds=10)
    await poller.tick_once()  # must not raise
    assert poller.stats.ticks == 1
    assert poller.stats.events_polled == 0
    assert poller.stats.fetch_failures == 1


@pytest.mark.asyncio
async def test_poller_lru_eviction() -> None:
    async def fetch(n: int) -> list[dict]:
        return []

    poller = SavedSearchPoller(submit=lambda p: True, fetch=fetch, lru_size=4)
    for i in range(10):
        poller.mark_seen(f"sig-{i}")
    assert len(poller._seen) == 4


def test_content_signature_ignores_time() -> None:
    a = {"host": "A", "sourcetype": "x", "time": 1, "event": {"code": "X"}}
    b = {"host": "A", "sourcetype": "x", "time": 999, "event": {"code": "X"}}
    assert _content_signature(a) == _content_signature(b)


def test_content_signature_differs_on_message() -> None:
    a = {"host": "A", "sourcetype": "x", "event": {"code": "X", "message": "one"}}
    b = {"host": "A", "sourcetype": "x", "event": {"code": "X", "message": "two"}}
    assert _content_signature(a) != _content_signature(b)
