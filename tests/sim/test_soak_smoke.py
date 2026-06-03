"""Soak-harness smoke test.

Runs a 6-second slice (3 ticks @ 2s interval) of the steady-state soak so
regressions in counter drift / gNMI snapshotting fail CI fast. The full
1-hour run is operator-driven via `python scripts/soak_steady_state.py`.
"""

from __future__ import annotations

import asyncio

import pytest

from scripts.soak_steady_state import run


@pytest.mark.fast
def test_soak_smoke() -> None:
    report = asyncio.run(run(seconds=6.0, tick_interval=2.0, gnmi_every=2))
    assert not report.exceptions, report.exceptions
    assert report.actual_ticks >= 2
    assert report.total_samples > 0
    assert report.gnmi_snapshots >= 1
    assert report.passed
