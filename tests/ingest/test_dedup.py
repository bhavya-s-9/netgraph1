"""Dedup engine unit tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from src.ingest.dedup import DEFAULT_WINDOW_SEC, DedupEngine, reset_dedup
from src.ingest.types import NormalizedAlarm


def _alarm(*, ts: datetime, alarm_type: str = "interface_down",
           interface: str | None = "Gig0/0/1") -> NormalizedAlarm:
    return NormalizedAlarm.new(
        device="PE-FRA-03",
        alarm_type=alarm_type,
        severity="high",
        primacy=90,
        interface=interface,
        detected_at=ts,
    )


@pytest.mark.fast
def test_first_seen_is_accepted() -> None:
    reset_dedup()
    engine = DedupEngine()
    a = _alarm(ts=datetime.now(tz=UTC))
    assert engine.should_emit(a) is True
    assert engine.stats.accepted == 1
    assert engine.stats.suppressed == 0


@pytest.mark.fast
def test_second_within_window_suppressed() -> None:
    engine = DedupEngine()
    t0 = datetime.now(tz=UTC)
    a1 = _alarm(ts=t0)
    a2 = _alarm(ts=t0 + timedelta(seconds=30))
    assert engine.should_emit(a1) is True
    assert engine.should_emit(a2) is False
    assert engine.stats.suppressed == 1


@pytest.mark.fast
def test_outside_window_accepted() -> None:
    engine = DedupEngine()
    t0 = datetime.now(tz=UTC)
    a1 = _alarm(ts=t0)
    a2 = _alarm(ts=t0 + timedelta(seconds=DEFAULT_WINDOW_SEC + 5))
    assert engine.should_emit(a1) is True
    assert engine.should_emit(a2) is True


@pytest.mark.fast
def test_different_interface_separate_key() -> None:
    engine = DedupEngine()
    t0 = datetime.now(tz=UTC)
    a1 = _alarm(ts=t0, interface="Gig0/0/1")
    a2 = _alarm(ts=t0, interface="Gig0/0/2")
    assert engine.should_emit(a1) is True
    assert engine.should_emit(a2) is True


@pytest.mark.fast
def test_recovery_alarm_shorter_window() -> None:
    engine = DedupEngine()
    t0 = datetime.now(tz=UTC)
    a1 = _alarm(ts=t0, alarm_type="interface_up")
    a2 = _alarm(ts=t0 + timedelta(seconds=15), alarm_type="interface_up")
    # Override window for recovery alarms is 10s — second alarm at +15s passes.
    assert engine.should_emit(a1) is True
    assert engine.should_emit(a2) is True
