"""What-if engine tests."""

from __future__ import annotations

import pytest

from src.twin.store import get_store
from src.twin.whatif import Mutation, get_engine


@pytest.mark.fast
async def test_device_down_mutation_marks_affected(
    neo4j_available: bool,
) -> None:
    engine = get_engine()
    devs = await get_store().list_devices(role="P", limit=1)
    if not devs:
        pytest.skip("no P device")
    host = devs[0]["hostname"]
    report = await engine.evaluate(
        [Mutation(kind="device_down", device=host)],
    )
    assert host in report.affected_devices
    assert report.summary["devices_down"] >= 1


@pytest.mark.fast
async def test_service_provisioning_query(neo4j_available: bool) -> None:
    engine = get_engine()
    pes = await get_store().list_devices(role="PE", limit=10)
    if len(pes) < 2:
        pytest.skip("need >=2 PE devices")
    a, b = pes[0]["hostname"], pes[-1]["hostname"]
    report = await engine.evaluate([
        Mutation(
            kind="service_provisioning",
            service_src=a,
            service_dst=b,
            requested_bandwidth_gbps=1.0,
        ),
    ])
    assert report.summary["rerouted_paths"] >= 1 or report.summary["broken_paths"] >= 1


@pytest.mark.fast
async def test_link_metric_change(neo4j_available: bool) -> None:
    engine = get_engine()
    devs = await get_store().list_devices(role="P", limit=2)
    if len(devs) < 2:
        pytest.skip("need 2 P devices")
    report = await engine.evaluate([
        Mutation(
            kind="link_metric_change",
            link_a=devs[0]["hostname"],
            link_b=devs[1]["hostname"],
            metric=9000,
        ),
    ])
    # Mutation just edits the snapshot; no crash, summary returned.
    assert "broken_paths" in report.summary


@pytest.mark.fast
async def test_add_device_is_recorded(neo4j_available: bool) -> None:
    engine = get_engine()
    report = await engine.evaluate([
        Mutation(
            kind="add_device",
            device="WHATIF-NEW-001",
            site="PAR",
            new_role="PE",
        ),
    ])
    assert "WHATIF-NEW-001" in report.affected_devices
