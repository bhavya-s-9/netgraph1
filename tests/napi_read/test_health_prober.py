"""Health prober — DSCP mapping, probe types, state-machine, hold-down,
multi-vantage correlation, per-POP rate limiting.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from src.napi.read.health_prober import (
    DSCP_BY_CLASS,
    PROBE_TYPE_BY_CLASS,
    dscp_for,
    fault_injector,
    probe,
    probe_type_for,
)
from src.napi.read.probe_scheduler import (
    ProbeScheduler,
    ServiceProbeTarget,
    pick_vantages,
)
from src.twin.store.service_health import (
    RT_HOLDDOWN_MINUTES,
    THREE_STRIKE,
    ServiceHealth,
    ServiceHealthStore,
    hold_down_minutes_for,
)


def _now(offset_min: int = 0) -> datetime:
    return datetime(2026, 6, 12, 9, 0, tzinfo=UTC) + timedelta(minutes=offset_min)


# ─────────────────────────── DSCP + probe-type mapping ──────────────────────────


def test_dscp_mapping_covers_all_known_classes() -> None:
    for cls, dscp in DSCP_BY_CLASS.items():
        assert dscp in ("EF", "AF11", "AF21", "AF31", "DF")
        assert dscp_for(cls) == dscp


def test_real_time_marked_ef() -> None:
    assert dscp_for("real_time") == "EF"
    assert dscp_for("business_talk_voice") == "EF"


def test_standard_marked_df() -> None:
    assert dscp_for("standard") == "DF"
    assert dscp_for("best_effort") == "DF"


def test_unknown_class_falls_to_df() -> None:
    assert dscp_for("fictional_class") == "DF"


def test_cloud_connect_uses_dx_visibility_when_cloud_endpoint() -> None:
    """Round-5 criterion: Cloud Connect must not be probed via TWAMP/ICMP."""
    assert probe_type_for("standard", has_cloud_endpoint=True) == "DX_VISIBILITY"
    assert probe_type_for("real_time", has_cloud_endpoint=True) == "DX_VISIBILITY"


def test_probe_type_per_class_matrix() -> None:
    assert PROBE_TYPE_BY_CLASS["real_time"] == "TWAMP"
    assert PROBE_TYPE_BY_CLASS["business_talk_voice"] == "TWAMP"
    assert PROBE_TYPE_BY_CLASS["standard"] == "ICMP"
    assert PROBE_TYPE_BY_CLASS["iot_telemetry"] == "ICMP"
    assert PROBE_TYPE_BY_CLASS["cloud_connect_premium"] == "DX_VISIBILITY"


# ─────────────────────────── single-probe behaviour ─────────────────────────────


def test_probe_returns_dscp_matching_class() -> None:
    p = probe(
        service_id="svc-100",
        service_class="real_time",
        vantage_pop="LON",
        measured_at=_now(),
    )
    assert p.dscp == "EF"
    assert p.probe_type == "TWAMP"
    assert p.verdict == "green"


def test_fault_injector_drives_verdict() -> None:
    fault_injector().reset()
    fault_injector().down_service("svc-down")
    fault_injector().degrade_service("svc-deg")
    p_red = probe(service_id="svc-down", service_class="standard", vantage_pop="LON")
    p_yel = probe(service_id="svc-deg", service_class="standard", vantage_pop="LON")
    p_grn = probe(service_id="svc-ok", service_class="standard", vantage_pop="LON")
    fault_injector().reset()
    assert p_red.verdict == "red"
    assert p_yel.verdict == "yellow"
    assert p_grn.verdict == "green"


# ─────────────────────────── 3-strike state machine ─────────────────────────────


def test_three_consecutive_green_becomes_healthy() -> None:
    h = ServiceHealth(service_id="svc-1", service_class="standard")
    for i in range(THREE_STRIKE):
        h.apply_probe_results({"LON": "green", "FRA": "green"}, now=_now(i))
    assert h.status == "HEALTHY"


def test_two_green_not_yet_healthy() -> None:
    h = ServiceHealth(service_id="svc-1", service_class="standard")
    h.apply_probe_results({"LON": "green"}, now=_now(0))
    h.apply_probe_results({"LON": "green"}, now=_now(1))
    assert h.status == "UNKNOWN"


def test_three_consecutive_red_becomes_down() -> None:
    h = ServiceHealth(service_id="svc-1", service_class="standard")
    for i in range(THREE_STRIKE):
        h.apply_probe_results({"LON": "red", "FRA": "red"}, now=_now(i))
    assert h.status == "DOWN"


def test_mixed_vantages_immediate_degraded() -> None:
    h = ServiceHealth(service_id="svc-1", service_class="standard")
    h.apply_probe_results({"LON": "green", "FRA": "red"}, now=_now(0))
    assert h.status == "DEGRADED"
    # Mixed result also resets consecutive counters.
    assert h.consecutive_green == 0
    assert h.consecutive_red == 0


# ──────────────────────────────── Hold-down ─────────────────────────────────────


def test_hold_down_15min_for_standard_class() -> None:
    assert hold_down_minutes_for("standard") == 15
    assert hold_down_minutes_for("best_effort") == 15


def test_hold_down_30min_for_realtime_classes() -> None:
    assert hold_down_minutes_for("real_time") == RT_HOLDDOWN_MINUTES
    assert hold_down_minutes_for("critical_data") == RT_HOLDDOWN_MINUTES
    assert hold_down_minutes_for("cloud_connect_premium") == RT_HOLDDOWN_MINUTES


def test_recovery_enters_hold_down_blocks_healthy() -> None:
    """After DOWN→green, the service must wait out hold-down before HEALTHY."""
    h = ServiceHealth(service_id="svc-rt", service_class="real_time")
    # Go DOWN.
    for i in range(3):
        h.apply_probe_results({"LON": "red", "FRA": "red"}, now=_now(i))
    assert h.status == "DOWN"
    # Three green probes immediately after — must NOT flip to HEALTHY yet.
    for i in range(3, 6):
        h.apply_probe_results({"LON": "green", "FRA": "green"}, now=_now(i))
    assert h.status == "DOWN"  # blocked by hold-down. State change happens only later.


def test_hold_down_expires_after_class_minutes() -> None:
    h = ServiceHealth(service_id="svc-std", service_class="standard")
    # DOWN → green → DEGRADED transition first so hold-down kicks in.
    for i in range(3):
        h.apply_probe_results({"LON": "red"}, now=_now(i))
    h.apply_probe_results({"LON": "yellow"}, now=_now(3))
    # Now feed 3 green AFTER the standard 15min window.
    for t in range(20, 23):
        h.apply_probe_results({"LON": "green"}, now=_now(t))
    assert h.status == "HEALTHY"


# ──────────────────────────────── Scheduler ─────────────────────────────────────


def test_pick_vantages_excludes_endpoints() -> None:
    pops = ["PAR", "LON", "FRA", "AMS", "MIL"]
    chosen = pick_vantages(pops, exclude={"PAR", "LON"}, k=2, seed_token="svc-1")
    assert "PAR" not in chosen and "LON" not in chosen
    assert len(chosen) == 2


def test_pick_vantages_deterministic() -> None:
    pops = ["PAR", "LON", "FRA", "AMS", "MIL"]
    a = pick_vantages(pops, exclude={"PAR"}, k=2, seed_token="svc-1")
    b = pick_vantages(pops, exclude={"PAR"}, k=2, seed_token="svc-1")
    assert a == b


@pytest.mark.asyncio
async def test_scheduler_tick_records_probes_and_updates_store() -> None:
    fault_injector().reset()
    store = ServiceHealthStore()
    sched = ProbeScheduler(health_store=store)
    sched.add_target(
        ServiceProbeTarget(
            service_id="svc-T1",
            service_class="standard",
            endpoint_a_pop="PAR",
            endpoint_b_pop="LON",
            has_cloud_endpoint=False,
            vantage_pops=("FRA", "AMS"),
        )
    )
    results = await sched.tick_once(now=_now(0))
    assert len(results) == 2
    health = store.get("svc-T1")
    assert health is not None
    assert health.last_verdict == "green"
    assert health.last_vantage_results == {"FRA": "green", "AMS": "green"}


@pytest.mark.asyncio
async def test_scheduler_three_cadences_lift_to_healthy() -> None:
    fault_injector().reset()
    store = ServiceHealthStore()
    sched = ProbeScheduler(health_store=store)
    sched.add_target(
        ServiceProbeTarget(
            service_id="svc-up",
            service_class="standard",
            endpoint_a_pop="PAR",
            endpoint_b_pop="LON",
            has_cloud_endpoint=False,
            vantage_pops=("FRA", "AMS"),
        )
    )
    for i in range(3):
        await sched.tick_once(now=_now(i))
    h = store.get("svc-up")
    assert h is not None and h.status == "HEALTHY"


@pytest.mark.asyncio
async def test_scheduler_rate_limit_drops_excess_probes() -> None:
    fault_injector().reset()
    store = ServiceHealthStore()
    sched = ProbeScheduler(
        health_store=store, probes_per_pop_per_second=2  # very low cap to force drops
    )
    # 10 services all probing from the same vantage POP.
    for i in range(10):
        sched.add_target(
            ServiceProbeTarget(
                service_id=f"svc-{i}",
                service_class="standard",
                endpoint_a_pop="PAR",
                endpoint_b_pop="LON",
                has_cloud_endpoint=False,
                vantage_pops=("FRA",),
            )
        )
    await sched.tick_once(now=_now(0))
    assert sched.stats.probes_issued == 2
    assert sched.stats.probes_rate_limited == 8
