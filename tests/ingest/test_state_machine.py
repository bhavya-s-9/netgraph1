"""Situation state machine tests."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from src.ingest.correlator import Correlator
from src.ingest.state_machine import StateMachine
from src.ingest.topology_view import reset_topology_view, set_topology_view_loader
from src.ingest.types import NormalizedAlarm


def _alarm(*, alarm_type: str, primacy: int,
           interface: str | None = "Gig0/0/1") -> NormalizedAlarm:
    return NormalizedAlarm.new(
        device="PE-FRA-03",
        alarm_type=alarm_type,
        severity="high",
        primacy=primacy,
        interface=interface,
        detected_at=datetime.now(tz=UTC),
    )


@pytest.fixture(autouse=True)
def _topology() -> None:
    reset_topology_view()
    set_topology_view_loader(lambda: [])


@pytest.mark.fast
def test_new_cluster_starts_at_new() -> None:
    sm = StateMachine()
    c = Correlator()
    a = _alarm(alarm_type="bgp_lost", primacy=30)
    res = c.correlate(a)
    situation, transitioned = sm.on_correlated(
        res.situation, a, is_new_cluster=True,
    )
    assert situation.status == "ENRICHING"
    assert transitioned == "ENRICHING"


@pytest.mark.fast
def test_high_primacy_alarm_promotes() -> None:
    sm = StateMachine()
    c = Correlator()
    a = _alarm(alarm_type="interface_down", primacy=90)
    res = c.correlate(a)
    situation, transitioned = sm.on_correlated(
        res.situation, a, is_new_cluster=True,
    )
    assert transitioned == "PROMOTED"
    assert situation.status == "PROMOTED"
    assert situation.promoted_at is not None


@pytest.mark.fast
def test_recovery_alarm_closes_matching_situation() -> None:
    sm = StateMachine()
    c = Correlator()
    a1 = _alarm(alarm_type="interface_down", primacy=90)
    res = c.correlate(a1)
    sm.on_correlated(res.situation, a1, is_new_cluster=True)

    a2 = _alarm(alarm_type="interface_up", primacy=5)
    res2 = c.correlate(a2)
    situation, transitioned = sm.on_correlated(
        res2.situation, a2, is_new_cluster=False,
    )
    assert transitioned == "CLOSED"
    assert situation.status == "CLOSED"
    assert situation.closed_at is not None


@pytest.mark.fast
def test_recovery_does_not_close_mismatched_situation() -> None:
    sm = StateMachine()
    c = Correlator()
    a1 = _alarm(alarm_type="bgp_session_drop", primacy=55)
    res = c.correlate(a1)
    sm.on_correlated(res.situation, a1, is_new_cluster=True)

    a2 = _alarm(alarm_type="interface_up", primacy=5)
    # bgp recovery wouldn't be `interface_up` — should not close.
    res2 = c.correlate(a2)
    _, transitioned = sm.on_correlated(
        res2.situation, a2, is_new_cluster=False,
    )
    assert transitioned != "CLOSED"
