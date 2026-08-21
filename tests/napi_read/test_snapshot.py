"""Snapshot service — pre-write capture with NSO commit-id."""

from __future__ import annotations

import pytest

from src.napi.read.drivers import build_default_registry
from src.napi.read.drivers.sim_driver import _index_by_hostname
from src.napi.read.snapshot import SnapshotService


@pytest.fixture
def host() -> str:
    return next(iter(_index_by_hostname()))


@pytest.mark.asyncio
async def test_capture_returns_snapshot_with_commit_id(host: str) -> None:
    registry = build_default_registry()
    service = SnapshotService(registry=registry)
    vendor = _index_by_hostname()[host]["vendor"]
    snap = await service.capture(host, vendor, reason="pre-write-intent-test")
    assert snap.hostname == host
    assert snap.nso_commit_id is not None
    assert snap.reason == "pre-write-intent-test"
    assert host in snap.config_text


@pytest.mark.asyncio
async def test_store_returns_latest(host: str) -> None:
    registry = build_default_registry()
    service = SnapshotService(registry=registry)
    vendor = _index_by_hostname()[host]["vendor"]
    s1 = await service.capture(host, vendor, reason="first")
    s2 = await service.capture(host, vendor, reason="second")
    latest = service.store.latest(host)
    assert latest is not None
    assert latest.snapshot_id == s2.snapshot_id
    assert s1.snapshot_id != s2.snapshot_id


@pytest.mark.asyncio
async def test_list_by_host(host: str) -> None:
    registry = build_default_registry()
    service = SnapshotService(registry=registry)
    vendor = _index_by_hostname()[host]["vendor"]
    await service.capture(host, vendor)
    await service.capture(host, vendor)
    snaps = service.store.list(host)
    assert len(snaps) == 2
