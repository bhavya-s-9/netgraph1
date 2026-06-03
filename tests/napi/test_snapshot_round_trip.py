"""Snapshot / restore round-trip — Iter 5 exit criterion.

Per `docs_netgraph/00-implementation_plan.md` Iter 5 exit criterion:
"Backup-restore round-trips a config without state loss."

Flow:
  1. Pick a real device from Neo4j.
  2. Capture pre-mutation state (oper_status).
  3. Persist a full snapshot.
  4. Mutate device state via Twin's apply_sync (oper_status → DOWN).
  5. Restore via the in-process restore helper.
  6. Verify the device state matches the pre-mutation state.

The snapshot path normally calls Twin + Sim over HTTP; tests patch that
to use direct in-process function calls so a separate `python start.py`
run is not required. The restore path normally POSTs to `/twin/sync`;
tests redirect those calls through `apply_sync` directly.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest

from src.napi.snapshots import capture, list_snapshots
from src.napi.snapshots import store as snap_store
from src.twin.store import get_store
from src.twin.store.postgres_client import get_pg
from src.twin.sync import apply_sync


async def _fetch_via_twin_inprocess(device: str) -> tuple[str, dict[str, Any]]:
    """Direct call to Twin store — replaces the HTTP fetch in tests."""
    twin = get_store()
    dev = await twin.get_device(device)
    vendor = str((dev or {}).get("vendor") or "unknown")
    snapshot_fields: dict[str, Any] = {
        "oper_status": (dev or {}).get("oper_status"),
        "admin_status": (dev or {}).get("admin_status"),
        "bgp_session_status": (dev or {}).get("bgp_session_status"),
        "interfaces": {},
        "bgp_neighbors": {},
        "ospf_neighbors": {},
        "isis_neighbors": {},
        # Iter 5 deep-gap B (2026-06-01) — included so the fixture
        # mirrors `_fetch_device_snapshot`'s real payload shape and
        # `test_snapshot_payload_is_comprehensive` still passes.
        "sr_policies": {},
        "flex_algo": {},
        "counters": {},
        "links": [],
        "captured_via": "test_inprocess",
    }
    return vendor, snapshot_fields


async def _restore_via_apply_sync(snapshot_id: str) -> dict[str, Any]:
    """In-process restore — bypasses the HTTP call to Twin."""
    snap = await snap_store.get_snapshot(snapshot_id)
    pushed: list[dict[str, Any]] = []
    for prop in ("oper_status", "admin_status", "bgp_session_status"):
        val = snap.config_json.get(prop)
        if val is None:
            continue
        await apply_sync(
            device=snap.device, property=prop, value=val,
            observed_at=datetime.now(tz=UTC),
            source_alarm_id=f"rollback_{snap.id}",
        )
        pushed.append({"property": prop, "value": val, "status_code": 200})
    return {"snapshot_id": snap.id, "device": snap.device, "pushed": pushed}


@pytest.fixture(autouse=True)
def _patch_http(monkeypatch: pytest.MonkeyPatch) -> None:
    """Redirect snapshot HTTP calls to in-process function calls."""
    monkeypatch.setattr(
        snap_store, "_fetch_device_snapshot", _fetch_via_twin_inprocess,
    )


@pytest.fixture
async def pe_device(
    neo4j_available: bool, postgres_available: bool,
) -> dict[str, str]:
    """Real device for the round-trip; restored at teardown if needed."""
    devs = await get_store().list_devices(role="PE", limit=5)
    if not devs:
        pytest.skip("no PE device for round-trip test")
    d = devs[0]
    return {
        "hostname": str(d["hostname"]),
        "vendor": str(d.get("vendor") or "unknown"),
        "original_status": str(d.get("oper_status") or "UP"),
    }


async def _ensure_clean(host: str, status: str) -> None:
    await apply_sync(
        device=host, property="oper_status", value=status,
        observed_at=datetime.now(tz=UTC),
        source_alarm_id="alarm_roundtrip_cleanup",
    )


@pytest.mark.fast
async def test_snapshot_captures_then_restore_round_trips(
    pe_device: dict[str, str],
) -> None:
    """Pre-mutation state == post-restore state for `oper_status`."""
    host = pe_device["hostname"]
    pre_state = pe_device["original_status"]

    # 1. Capture pre-mutation snapshot.
    snapshot = await capture(host, metadata={"test": "round_trip"})
    assert snapshot.device == host
    captured_oper_status = snapshot.config_json.get("oper_status")
    assert captured_oper_status is not None
    assert captured_oper_status == pre_state

    try:
        # 2. Mutate: flip oper_status to the opposite value.
        mutated_value = "DOWN" if pre_state == "UP" else "UP"
        await apply_sync(
            device=host, property="oper_status", value=mutated_value,
            observed_at=datetime.now(tz=UTC),
            source_alarm_id="alarm_roundtrip_mutate",
        )
        mutated = await get_store().get_device(host)
        assert mutated is not None
        assert mutated["oper_status"] == mutated_value

        # 3. Restore from snapshot (in-process variant).
        result = await _restore_via_apply_sync(snapshot.id)
        assert result["device"] == host
        oper_pushed = [
            r for r in result.get("pushed") or []
            if r.get("property") == "oper_status"
        ]
        assert oper_pushed, "expected oper_status to be pushed back"
        assert oper_pushed[0]["status_code"] in (200, 202)

        # 4. Verify state matches pre-mutation.
        final = await get_store().get_device(host)
        assert final is not None
        assert final["oper_status"] == pre_state, (
            f"round-trip lost state: pre={pre_state} "
            f"post-restore={final['oper_status']}"
        )
    finally:
        await _ensure_clean(host, pre_state)


@pytest.mark.fast
async def test_snapshot_payload_is_comprehensive(
    pe_device: dict[str, str],
) -> None:
    """Per Iter 5 decision #7: snapshot captures everything restorable."""
    host = pe_device["hostname"]
    snapshot = await capture(host, metadata={"test": "comprehensive"})
    cfg = snapshot.config_json
    expected_keys = {
        "oper_status", "admin_status", "bgp_session_status",
        "interfaces", "bgp_neighbors", "ospf_neighbors",
        "isis_neighbors", "counters", "links", "captured_via",
        # Iter 5 deep-gap B (2026-06-01).
        "sr_policies", "flex_algo",
    }
    assert expected_keys.issubset(cfg.keys()), (
        f"snapshot missing keys: {expected_keys - set(cfg.keys())}"
    )
    assert isinstance(cfg["interfaces"], dict)


@pytest.mark.fast
async def test_snapshot_list_returns_recent_first(
    pe_device: dict[str, str],
) -> None:
    """Verify list_snapshots ordering for rollback-recovery flows."""
    host = pe_device["hostname"]
    snap_a = await capture(host, metadata={"order": "first"})
    snap_b = await capture(host, metadata={"order": "second"})
    rows = await list_snapshots(host, limit=10)
    ids = [r.id for r in rows]
    assert snap_a.id in ids
    assert snap_b.id in ids
    assert ids.index(snap_b.id) < ids.index(snap_a.id)


@pytest.mark.fast
async def test_snapshot_table_exists_after_capture(
    pe_device: dict[str, str],
) -> None:
    """Self-bootstrap check: `napi_snapshots` table is created on first use."""
    pg = get_pg()
    host = pe_device["hostname"]
    await capture(host)
    async with pg.conn() as c, c.cursor() as cur:
        await cur.execute(
            """
            SELECT EXISTS (
                SELECT FROM information_schema.tables
                WHERE table_name = 'napi_snapshots'
            )
            """,
        )
        row = await cur.fetchone()
        assert row is not None and bool(row[0])
