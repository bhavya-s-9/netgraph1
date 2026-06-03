"""Flap detector tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from src.ingest.flap import FLAP_TRANSITIONS, FlapDetector
from src.ingest.types import NormalizedAlarm


def _alarm(*, alarm_type: str, ts: datetime) -> NormalizedAlarm:
    return NormalizedAlarm.new(
        device="PE-FRA-03",
        alarm_type=alarm_type,
        severity="medium",
        primacy=90 if alarm_type == "interface_down" else 5,
        interface="Gig0/0/1",
        detected_at=ts,
    )


@pytest.mark.fast
def test_steady_state_not_flapping() -> None:
    fd = FlapDetector()
    t0 = datetime.now(tz=UTC)
    assert fd.record(_alarm(alarm_type="interface_down", ts=t0)) is False
    assert fd.is_flapping("PE-FRA-03", "Gig0/0/1") is False


@pytest.mark.fast
def test_five_transitions_marks_flapping() -> None:
    fd = FlapDetector()
    t0 = datetime.now(tz=UTC)
    sequence = ["interface_down", "interface_up"] * (FLAP_TRANSITIONS + 1)
    flapping = False
    for i, atype in enumerate(sequence):
        flapping = fd.record(_alarm(
            alarm_type=atype, ts=t0 + timedelta(seconds=i),
        ))
    assert flapping is True
    assert fd.is_flapping("PE-FRA-03", "Gig0/0/1") is True


@pytest.mark.fast
def test_same_direction_alarms_do_not_count_as_transitions() -> None:
    fd = FlapDetector()
    t0 = datetime.now(tz=UTC)
    for i in range(10):
        fd.record(_alarm(
            alarm_type="interface_down", ts=t0 + timedelta(seconds=i),
        ))
    assert fd.is_flapping("PE-FRA-03", "Gig0/0/1") is False


@pytest.mark.fast
def test_old_transitions_age_out_of_window() -> None:
    fd = FlapDetector()
    base = datetime.now(tz=UTC)
    # Three transitions far apart.
    for i, atype in enumerate(["interface_down", "interface_up", "interface_down"]):
        fd.record(_alarm(alarm_type=atype, ts=base + timedelta(seconds=i * 200)))
    assert fd.is_flapping("PE-FRA-03", "Gig0/0/1") is False
