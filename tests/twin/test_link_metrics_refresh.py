"""Unit tests for the live A2/A3/A4 link-metrics refresh job.

No live Postgres / Neo4j. Tests focus on the pure logic:
  - downtime interval summation across the rolling windows
  - per-link aggregation (worst-of-endpoints)
  - provisioning_class classification + reliability % math
  - transition classifier for interface alarms
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from src.ingest.link_state_events import classify_transition
from src.twin.jobs.link_metrics_refresh import (
    PROVISIONING_BOTTLENECK_PCT,
    PROVISIONING_OVER_PROVISIONED_PCT,
    WINDOW_30D_SEC,
    WINDOW_90D_SEC,
    WINDOW_180D_SEC,
    _classify_provisioning,
    _link_rollup,
    _reliability_pct,
    _rollup_downtimes,
    _sum_downtime_in_window,
)


# ===========================================================================
# Transition classifier
# ===========================================================================


@pytest.mark.fast
def test_classify_transition_known_types() -> None:
    assert classify_transition("interface_down") == "down"
    assert classify_transition("interface_up") == "up"
    assert classify_transition("link_down") == "down"
    assert classify_transition("link_restored") == "up"
    assert classify_transition("oper_status_up") == "up"


@pytest.mark.fast
def test_classify_transition_returns_none_for_unrelated() -> None:
    assert classify_transition("bgp_neighbor_down") is None
    assert classify_transition("amf_overload") is None
    assert classify_transition("") is None


# ===========================================================================
# Provisioning class + reliability math
# ===========================================================================


@pytest.mark.fast
def test_provisioning_class_thresholds() -> None:
    assert _classify_provisioning(80.0) == "bottleneck"
    assert _classify_provisioning(PROVISIONING_BOTTLENECK_PCT) == "bottleneck"
    assert _classify_provisioning(50.0) == "healthy"
    assert _classify_provisioning(PROVISIONING_OVER_PROVISIONED_PCT) == "healthy"
    assert _classify_provisioning(5.0) == "over_provisioned"


@pytest.mark.fast
def test_reliability_pct_zero_downtime_is_100() -> None:
    assert _reliability_pct(0.0) == 100.0


@pytest.mark.fast
def test_reliability_pct_full_window_downtime_is_0() -> None:
    assert _reliability_pct(WINDOW_90D_SEC) == 0.0


@pytest.mark.fast
def test_reliability_pct_one_hour_outage() -> None:
    # 1h outage in a 90d window ≈ 99.954%.
    rel = _reliability_pct(3600.0)
    assert 99.95 < rel < 100.0


# ===========================================================================
# Downtime interval summation
# ===========================================================================


def _t(minutes: int) -> datetime:
    """Helper: build a UTC timestamp `minutes` minutes after a fixed base."""
    base = datetime(2026, 6, 1, 12, 0, 0, tzinfo=UTC)
    return base + timedelta(minutes=minutes)


@pytest.mark.fast
def test_downtime_clean_paired_intervals() -> None:
    """Two clean down→up pairs inside the window: sum of both."""
    events = [
        (_t(0), "down"),
        (_t(5), "up"),       # 5 min outage
        (_t(60), "down"),
        (_t(70), "up"),      # 10 min outage
    ]
    now = _t(120)
    total = _sum_downtime_in_window(
        events, window_start=_t(-10), now=now,
    )
    # 5*60 + 10*60 = 900 seconds.
    assert total == 900.0


@pytest.mark.fast
def test_downtime_trailing_down_counts_to_now() -> None:
    """A `down` with no following `up`: count from down_ts to `now`."""
    events = [(_t(0), "down")]
    now = _t(30)  # 30 minutes after the down event
    total = _sum_downtime_in_window(
        events, window_start=_t(-10), now=now,
    )
    assert total == 30 * 60


@pytest.mark.fast
def test_downtime_leading_up_implies_pre_window_down() -> None:
    """First in-window event is `up`, and the most-recent pre-window
    event was `down` → interface was down from window_start until that
    `up`."""
    window_start = _t(0)
    events = [
        (_t(-15), "down"),   # pre-window down
        (_t(5), "up"),       # in-window up
    ]
    total = _sum_downtime_in_window(
        events, window_start=window_start, now=_t(60),
    )
    # Counted from window_start (0) to up at +5 = 5 min.
    assert total == 5 * 60


@pytest.mark.fast
def test_downtime_no_prior_signal_assumes_up() -> None:
    """No pre-window events + first in-window is `up`: no downtime
    inside the window (we don't attribute downtime without evidence)."""
    events = [(_t(5), "up")]
    total = _sum_downtime_in_window(
        events, window_start=_t(0), now=_t(60),
    )
    assert total == 0.0


@pytest.mark.fast
def test_downtime_duplicate_same_direction_ignored() -> None:
    """Two consecutive `down` events without an intervening `up`: only
    the first one starts the interval."""
    events = [
        (_t(0), "down"),
        (_t(2), "down"),     # duplicate — ignored
        (_t(10), "up"),
    ]
    total = _sum_downtime_in_window(
        events, window_start=_t(-5), now=_t(30),
    )
    assert total == 10 * 60


@pytest.mark.fast
def test_downtime_empty_events_returns_zero() -> None:
    assert _sum_downtime_in_window([], window_start=_t(0), now=_t(60)) == 0.0


# ===========================================================================
# Rollup table (30/90/180d windows)
# ===========================================================================


@pytest.mark.fast
def test_rollup_three_windows_share_a_recent_outage() -> None:
    """A 10-minute outage 1 hour ago must appear in all three windows."""
    now = _t(60)
    events_by_key = {
        ("PE-1", "Gig0/0/1"): [
            (_t(-50), "down"),
            (_t(-40), "up"),  # 10 min outage 50 min before `now`
        ],
    }
    rollup = _rollup_downtimes(events_by_key, now=now)
    sample = rollup[("PE-1", "Gig0/0/1")]
    assert sample["downtime_30d_sec"] == 600.0
    assert sample["downtime_90d_sec"] == 600.0
    assert sample["downtime_180d_sec"] == 600.0


@pytest.mark.fast
def test_rollup_older_outage_only_in_longer_window() -> None:
    """An outage 60 days ago is inside 90d/180d but outside 30d."""
    now = _t(0)
    old_outage_start = now - timedelta(days=60)
    old_outage_end = old_outage_start + timedelta(minutes=30)
    events_by_key = {
        ("PE-1", "Gig0/0/1"): [
            (old_outage_start, "down"),
            (old_outage_end, "up"),
        ],
    }
    rollup = _rollup_downtimes(events_by_key, now=now)
    sample = rollup[("PE-1", "Gig0/0/1")]
    assert sample["downtime_30d_sec"] == 0.0
    assert sample["downtime_90d_sec"] == 30 * 60
    assert sample["downtime_180d_sec"] == 30 * 60


# ===========================================================================
# Per-link aggregation (worst-of-endpoints)
# ===========================================================================


@pytest.mark.fast
def test_link_rollup_takes_worst_downtime_across_endpoints() -> None:
    downtime_by_key = {
        ("PE-A", "Gig0/0/1"): {
            "downtime_30d_sec": 60.0,
            "downtime_90d_sec": 300.0,
            "downtime_180d_sec": 600.0,
        },
        ("PE-B", "1/1/c1/1"): {
            "downtime_30d_sec": 120.0,   # worse on B
            "downtime_90d_sec": 200.0,
            "downtime_180d_sec": 400.0,
        },
    }
    util_by_key = {
        ("PE-A", "Gig0/0/1"): 30.0,
        ("PE-B", "1/1/c1/1"): 75.0,      # bottleneck on B side
    }
    rollup = _link_rollup(
        device_a="PE-A", interface_a="Gig0/0/1",
        device_b="PE-B", interface_b="1/1/c1/1",
        downtime_by_key=downtime_by_key,
        utilization_by_key=util_by_key,
    )
    assert rollup["interface_downtime_seconds_30d"] == 120.0
    assert rollup["interface_downtime_seconds_180d"] == 600.0
    assert rollup["utilization_pct"] == 75.0
    assert rollup["provisioning_class"] == "bottleneck"
    # 300 sec / (90d * 86400 sec) ≈ 99.996% — high availability.
    assert rollup["reliability_3m_pct"] > 99.99


@pytest.mark.fast
def test_link_rollup_missing_endpoint_data_is_zero() -> None:
    """When neither endpoint has telemetry, fields default to zero
    downtime + 0% utilization → over_provisioned, 100% reliability."""
    rollup = _link_rollup(
        device_a="PE-A", interface_a="ge-0/0/1",
        device_b="PE-B", interface_b="ge-0/0/2",
        downtime_by_key={},
        utilization_by_key={},
    )
    assert rollup["interface_downtime_seconds_30d"] == 0.0
    assert rollup["interface_downtime_seconds_180d"] == 0.0
    assert rollup["utilization_pct"] == 0.0
    assert rollup["provisioning_class"] == "over_provisioned"
    assert rollup["reliability_3m_pct"] == 100.0
