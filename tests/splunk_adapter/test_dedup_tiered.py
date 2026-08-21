"""Tiered dedup behaviour — port / device / site-until-clear."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from src.splunk_adapter import dedup as dedup_mod
from src.splunk_adapter.dedup import TieredDedup
from src.splunk_adapter.models import TwinEvent


def _event(
    device: str = "PAR-PE_VPN-01",
    code: str = "INTERFACE_DOWN",
    interface: str | None = "GigabitEthernet0/0/1",
    category: str = "interface",
    severity: str = "error",
    site: str | None = "PAR",
) -> TwinEvent:
    return TwinEvent(
        occurred_at=datetime.now(UTC),
        source="splunk_webhook",
        sourcetype="cisco:ios:syslog",
        device=device,
        site=site,
        interface=interface,
        severity=severity,  # type: ignore[arg-type]
        code=code,
        category=category,  # type: ignore[arg-type]
        message="x",
    )


@pytest.fixture
def fake_clock(monkeypatch: pytest.MonkeyPatch) -> dict[str, float]:
    state = {"now": 1000.0}

    def now() -> float:
        return state["now"]

    monkeypatch.setattr(dedup_mod.time, "monotonic", now)
    return state


def test_port_tier_collapses_within_5min(fake_clock: dict[str, float]) -> None:
    d = TieredDedup()
    first = d.submit(_event())
    assert first.duplicate is False

    fake_clock["now"] += 60  # 1 min later
    second = d.submit(_event())
    assert second.duplicate is True
    assert second.tier == "port"


def test_port_tier_expires_after_5min(fake_clock: dict[str, float]) -> None:
    d = TieredDedup()
    d.submit(_event())
    fake_clock["now"] += 5 * 60 + 1
    # Same port, but more than 5 min later. Tier-1 expired. But Tier-2 (1h
    # device) is still open → expect drop at device tier.
    v = d.submit(_event())
    assert v.duplicate is True
    assert v.tier == "device"


def test_device_tier_catches_different_interface(fake_clock: dict[str, float]) -> None:
    d = TieredDedup()
    d.submit(_event(interface="GigabitEthernet0/0/1"))
    fake_clock["now"] += 5 * 60 + 1  # past port-window
    v = d.submit(_event(interface="GigabitEthernet0/0/2"))
    # Different interface but same (device, code) → device-tier hit.
    assert v.duplicate is True
    assert v.tier == "device"


def test_device_tier_expires_after_1h(fake_clock: dict[str, float]) -> None:
    d = TieredDedup()
    d.submit(_event())
    fake_clock["now"] += 60 * 60 + 1  # > 1 hour
    # Past device tier. But site tier still open → site drop.
    v = d.submit(_event())
    assert v.duplicate is True
    assert v.tier == "site"


def test_site_tier_until_clear(fake_clock: dict[str, float]) -> None:
    d = TieredDedup()
    # Open the site with a different device same site/category.
    d.submit(_event(device="PAR-PE_VPN-01"))
    fake_clock["now"] += 10
    v_other_dev = d.submit(_event(device="PAR-PE_VPN-02"))
    assert v_other_dev.duplicate is True
    assert v_other_dev.tier == "site"

    # Send a "clear" event (INTERFACE_UP, notice severity).
    clear = _event(code="INTERFACE_UP", severity="notice")
    v_clear = d.submit(clear)
    assert v_clear.duplicate is False

    # Now a fresh down event on the same site/category should be accepted.
    fake_clock["now"] += 10
    v_fresh = d.submit(_event(device="PAR-PE_VPN-03", interface="GigabitEthernet0/0/9"))
    assert v_fresh.duplicate is False


def test_site_tier_hard_cap_at_24h(fake_clock: dict[str, float]) -> None:
    d = TieredDedup()
    d.submit(_event(device="PAR-PE_VPN-01"))
    fake_clock["now"] += 24 * 60 * 60 + 1  # 24h+ later
    v = d.submit(_event(device="PAR-PE_VPN-99", interface="GigabitEthernet0/0/99"))
    assert v.duplicate is False  # 24h hard cap reopened the site.


def test_clear_event_always_passes(fake_clock: dict[str, float]) -> None:
    d = TieredDedup()
    d.submit(_event(code="ISIS_ADJACENCY_DOWN"))
    fake_clock["now"] += 60
    clear = _event(code="ISIS_ADJACENCY_UP", severity="notice")
    v = d.submit(clear)
    assert v.duplicate is False
    assert d.stats.site_clears == 1


def test_stats_counts_accurately(fake_clock: dict[str, float]) -> None:
    d = TieredDedup()
    d.submit(_event())                                   # accepted
    fake_clock["now"] += 30
    d.submit(_event())                                   # port drop
    fake_clock["now"] += 30
    d.submit(_event(device="PAR-PE_VPN-99"))             # site drop
    assert d.stats.accepted == 1
    assert d.stats.dropped_port == 1
    assert d.stats.dropped_site == 1
