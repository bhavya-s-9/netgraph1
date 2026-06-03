"""Correlator unit tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from src.ingest.correlator import Correlator
from src.ingest.topology_view import (
    reset_topology_view,
    set_topology_view_loader,
)
from src.ingest.types import NormalizedAlarm


def _alarm(
    *,
    device: str,
    alarm_type: str,
    primacy: int,
    interface: str | None = None,
    ts: datetime | None = None,
) -> NormalizedAlarm:
    return NormalizedAlarm.new(
        device=device,
        alarm_type=alarm_type,
        severity="high",
        primacy=primacy,
        interface=interface,
        detected_at=ts or datetime.now(tz=UTC),
    )


@pytest.fixture(autouse=True)
def _topology() -> None:
    # FRA-P-01 — MUC-P-01 — NYC-P-01 are graph-adjacent (within 2 hops).
    # ASN-X is standalone.
    reset_topology_view()
    set_topology_view_loader(lambda: [
        ("FRA-P-01", "MUC-P-01"),
        ("MUC-P-01", "NYC-P-01"),
    ])


@pytest.mark.fast
def test_first_alarm_opens_new_cluster() -> None:
    c = Correlator()
    r = c.correlate(_alarm(device="FRA-P-01", alarm_type="interface_down", primacy=90))
    assert r.is_new_cluster is True
    assert r.situation.headline_alarm == "interface_down"


@pytest.mark.fast
def test_same_device_joins_existing_cluster() -> None:
    c = Correlator()
    c.correlate(_alarm(device="FRA-P-01", alarm_type="interface_down", primacy=90))
    r = c.correlate(_alarm(device="FRA-P-01", alarm_type="bgp_lost", primacy=30))
    assert r.is_new_cluster is False
    assert r.situation.alarm_count == 2
    assert r.situation.headline_alarm == "interface_down"  # higher primacy wins


@pytest.mark.fast
def test_neighbour_alarm_joins_cluster_no_site_requirement() -> None:
    c = Correlator()
    c.correlate(_alarm(device="FRA-P-01", alarm_type="interface_down", primacy=90))
    # MUC-P-01 is 1 hop away — same cluster regardless of site.
    r = c.correlate(_alarm(device="MUC-P-01", alarm_type="bgp_lost", primacy=30))
    assert r.is_new_cluster is False
    assert r.situation.headline_alarm == "interface_down"


@pytest.mark.fast
def test_distant_device_starts_new_cluster() -> None:
    c = Correlator()
    c.correlate(_alarm(device="FRA-P-01", alarm_type="interface_down", primacy=90))
    # ASN-X is unconnected.
    r = c.correlate(_alarm(device="ASN-X", alarm_type="interface_down", primacy=90))
    assert r.is_new_cluster is True


@pytest.mark.fast
def test_higher_primacy_takes_headline_on_arrival() -> None:
    c = Correlator()
    r1 = c.correlate(_alarm(device="FRA-P-01", alarm_type="bgp_lost", primacy=30))
    assert r1.situation.headline_alarm == "bgp_lost"
    r2 = c.correlate(_alarm(device="FRA-P-01", alarm_type="interface_down", primacy=90))
    assert r2.situation.headline_alarm == "interface_down"
    assert r2.headline_changed is True


@pytest.mark.fast
def test_transceiver_low_power_whitelist_yields_to_interface_down() -> None:
    c = Correlator()
    c.correlate(_alarm(device="FRA-P-01", alarm_type="transceiver_low_power", primacy=95))
    r = c.correlate(_alarm(device="FRA-P-01", alarm_type="interface_down", primacy=90))
    assert r.situation.headline_alarm == "interface_down"  # whitelist dropped 95


@pytest.mark.fast
def test_stale_cluster_swept_after_window() -> None:
    c = Correlator(time_window_sec=10)
    t0 = datetime.now(tz=UTC)
    c.correlate(_alarm(
        device="FRA-P-01", alarm_type="interface_down", primacy=90, ts=t0,
    ))
    r = c.correlate(_alarm(
        device="FRA-P-01", alarm_type="interface_down", primacy=90,
        ts=t0 + timedelta(seconds=15),
    ))
    # Second alarm should open a *new* cluster because the first was swept.
    assert r.is_new_cluster is True
