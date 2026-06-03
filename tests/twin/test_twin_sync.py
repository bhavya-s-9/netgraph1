"""`/twin/sync` integration: write to Neo4j + verify WS event."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import pytest

from src.twin.store import get_store
from src.twin.sync import apply_sync
from src.twin.ws_hub import get_hub, reset_hub


@pytest.mark.fast
async def test_apply_sync_updates_device(neo4j_available: bool) -> None:
    reset_hub()
    store = get_store()
    devs = await store.list_devices(role="PE", limit=1)
    if not devs:
        pytest.skip("no PE device available")
    host = devs[0]["hostname"]
    # First save current value so we can restore.
    original = devs[0].get("oper_status") or "UP"

    res = await apply_sync(
        device=host,
        property="oper_status",
        value="DOWN",
        observed_at=datetime.now(tz=UTC),
        source_alarm_id="alarm_test_0001",
    )
    assert res["status"] == "applied"
    after = await store.get_device(host)
    assert after is not None
    assert after["oper_status"] == "DOWN"

    # Restore.
    await apply_sync(
        device=host,
        property="oper_status",
        value=original,
        observed_at=datetime.now(tz=UTC),
        source_alarm_id="alarm_test_restore",
    )
    restored = await store.get_device(host)
    assert restored is not None
    assert restored["oper_status"] == original


@pytest.mark.fast
async def test_apply_sync_publishes_ws_event(neo4j_available: bool) -> None:
    reset_hub()
    hub = get_hub()
    received: list[dict[str, object]] = []

    async def _subscriber() -> None:
        async for event in hub.subscribe():
            received.append(event)
            if event["event"] == "twin.state_changed":
                return

    listener = asyncio.create_task(_subscriber())
    await asyncio.sleep(0.05)

    devs = await get_store().list_devices(role="PE", limit=1)
    if not devs:
        pytest.skip("no PE device available")
    host = devs[0]["hostname"]
    original = devs[0].get("oper_status") or "UP"

    await apply_sync(
        device=host,
        property="oper_status",
        value="DOWN",
        observed_at=datetime.now(tz=UTC),
        source_alarm_id="alarm_ws_test",
    )

    try:
        await asyncio.wait_for(listener, timeout=2.0)
    except TimeoutError:
        listener.cancel()
        pytest.fail("no WS event received within 2 s")

    assert any(
        e.get("event") == "twin.state_changed"
        and e.get("data", {}).get("device") == host
        for e in received
    )

    # Restore.
    await apply_sync(
        device=host, property="oper_status", value=original,
        observed_at=datetime.now(tz=UTC),
        source_alarm_id="alarm_ws_restore",
    )


@pytest.mark.fast
async def test_apply_sync_unknown_device_returns_unknown(
    neo4j_available: bool,
) -> None:
    res = await apply_sync(
        device="DOES-NOT-EXIST-ZZZZ",
        property="oper_status",
        value="DOWN",
        observed_at=datetime.now(tz=UTC),
        source_alarm_id="alarm_unknown",
    )
    assert res["status"] == "unknown_device"


@pytest.mark.fast
async def test_apply_sync_rejects_unsafe_property(
    neo4j_available: bool,
) -> None:
    res = await apply_sync(
        device="PE-FRA-03",
        property="hostname",        # not in the safelist
        value="EVIL",
        observed_at=datetime.now(tz=UTC),
        source_alarm_id="alarm_unsafe",
    )
    assert res["status"] == "rejected"
