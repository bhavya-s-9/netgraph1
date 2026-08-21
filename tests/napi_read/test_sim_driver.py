"""SimDriver — synthesises driver responses from the topology manifest."""

from __future__ import annotations

import pytest

from src.napi.read.drivers.sim_driver import SimDriver, _index_by_hostname


@pytest.fixture
def sample_device() -> str:
    """Pick a real device from the manifest so tests are stable."""
    return next(iter(_index_by_hostname()))


@pytest.mark.asyncio
async def test_get_config_returns_text(sample_device: str) -> None:
    driver = SimDriver()
    cfg = await driver.get_config(sample_device)
    assert cfg.hostname == sample_device
    assert sample_device in cfg.config_text
    assert cfg.config_hash  # non-empty
    assert cfg.captured_at is not None


@pytest.mark.asyncio
async def test_get_config_carries_nso_commit_id_for_managed(sample_device: str) -> None:
    driver = SimDriver()
    cfg = await driver.get_config(sample_device)
    # The seeded topology uses vendor_controller="nso" for in-scope devices.
    assert cfg.nso_commit_id is not None
    assert cfg.nso_commit_id.startswith("sim-")


@pytest.mark.asyncio
async def test_bgp_neighbors_consistent_shape(sample_device: str) -> None:
    driver = SimDriver()
    bgp = await driver.get_bgp_table(sample_device)
    assert bgp.hostname == sample_device
    if bgp.neighbors:
        n = bgp.neighbors[0]
        assert n.state == "Established"
        assert n.remote_as == 5511
        assert n.address_family in (
            "ipv4_unicast",
            "ipv6_unicast",
            "vpnv4",
            "vpnv6",
        )


@pytest.mark.asyncio
async def test_isis_state_only_data_plane(sample_device: str) -> None:
    driver = SimDriver()
    state = await driver.get_isis_state(sample_device)
    assert state.area_id.startswith("49.")
    for adj in state.adjacencies:
        assert adj.state == "Up"
        assert adj.level == "L2"


@pytest.mark.asyncio
async def test_interface_counters_stable(sample_device: str) -> None:
    """Determinism: same device returns same counter snapshot value-wise."""
    driver = SimDriver()
    a = await driver.get_interface_counters(sample_device)
    b = await driver.get_interface_counters(sample_device)
    a_map = {i.interface: i.in_octets for i in a.interfaces}
    b_map = {i.interface: i.in_octets for i in b.interfaces}
    assert a_map == b_map


@pytest.mark.asyncio
async def test_unknown_hostname_raises() -> None:
    driver = SimDriver()
    with pytest.raises(Exception):  # noqa: B017 — DriverError is a frozen dataclass + Exception
        await driver.get_config("DOES-NOT-EXIST-9999")


@pytest.mark.asyncio
async def test_stream_yields_snapshots(sample_device: str) -> None:
    driver = SimDriver()
    gen = driver.stream_interface_counters(sample_device, interval_seconds=0)
    first = await anext(gen)
    second = await anext(gen)
    assert first.hostname == sample_device == second.hostname
