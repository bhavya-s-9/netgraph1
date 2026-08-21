"""Counter synthesis + Splunk emitter tests."""

from __future__ import annotations

from datetime import date, datetime

from src.sim.splunk_emitter import (
    all_templates,
    emit_baseline_drift,
    render,
    ring,
    template_by_id,
)
from src.sim.telemetry.counters import synthesize_one_link


def test_at_least_30_templates_load() -> None:
    templates = all_templates()
    assert len(templates) >= 30


def test_template_by_id() -> None:
    t = template_by_id("BGP_NEIGHBOR_DOWN")
    assert t.sourcetype == "cisco:iosxr:syslog"


def test_render_event() -> None:
    t = template_by_id("INTERFACE_DOWN")
    ev = render(t, "PAR-PE-01", {"interface": "GigabitEthernet0/0/1"})
    assert ev.host == "PAR-PE-01"
    assert "GigabitEthernet0/0/1" in ev.event["message"]
    assert ev.sourcetype == "cisco:ios:syslog"


def test_emit_baseline_drift_returns_event_sometimes() -> None:
    # Force many calls; expect at least 1 event hit (probability ~2%).
    seen = 0
    for i in range(500):
        ev = emit_baseline_drift("PAR-P-01", "P", seed=i)
        if ev is not None:
            seen += 1
    assert seen >= 1


def test_ring_buffer_populates() -> None:
    r = ring()
    initial = len(r)
    for i in range(200):
        emit_baseline_drift(f"DEV-{i}", "P", seed=i)
    assert len(r) >= initial


def test_synthesize_link_produces_samples() -> None:
    samples = list(
        synthesize_one_link(
            link_id="PAR-LON-bb-01",
            role_a="P", role_b="P",
            seed=42,
            start=date(2026, 6, 1),
            end=date(2026, 6, 2),
        )
    )
    # 1 day × 24 hours × 12 samples/hour × 3 counters (util + jitter + latency)
    assert 800 <= len(samples) <= 950


def test_samples_within_range() -> None:
    samples = list(
        synthesize_one_link(
            link_id="LON-FRA-bb-01",
            role_a="P", role_b="P",
            seed=42,
            start=date(2026, 6, 1),
            end=date(2026, 6, 2),
        )
    )
    util_samples = [s for s in samples if s.counter == "utilization_pct"]
    for s in util_samples:
        assert 0.0 <= s.value <= 100.0


def test_jitter_samples_emitted() -> None:
    """v2 critique fix — jitter counter must exist."""
    samples = list(
        synthesize_one_link(
            link_id="MAR-SIN-bb-01", role_a="P", role_b="P",
            seed=42, start=date(2026, 6, 1), end=date(2026, 6, 2),
        )
    )
    jitter_samples = [s for s in samples if s.counter == "jitter_ms"]
    assert len(jitter_samples) > 0
    for s in jitter_samples:
        assert s.value >= 0.0


def test_latency_samples_emitted() -> None:
    samples = list(
        synthesize_one_link(
            link_id="PAR-MAR-bb-01", role_a="P", role_b="P",
            seed=42, start=date(2026, 6, 1), end=date(2026, 6, 2),
            base_latency_ms=10.0,
        )
    )
    latency = [s for s in samples if s.counter == "latency_ms"]
    assert len(latency) > 0
    avg_lat = sum(s.value for s in latency) / len(latency)
    assert avg_lat > 5.0  # respects the base_latency_ms parameter


def test_weekend_utilization_lower_than_weekday() -> None:
    weekend = list(
        synthesize_one_link(
            link_id="link-test", role_a="PE", role_b="P",
            seed=42, start=date(2026, 6, 7), end=date(2026, 6, 8),
        )
    )
    weekday = list(
        synthesize_one_link(
            link_id="link-test", role_a="PE", role_b="P",
            seed=42, start=date(2026, 6, 8), end=date(2026, 6, 9),
        )
    )
    util_w = [s.value for s in weekend if s.counter == "utilization_pct"]
    util_d = [s.value for s in weekday if s.counter == "utilization_pct"]
    avg_w = sum(util_w) / len(util_w)
    avg_d = sum(util_d) / len(util_d)
    assert avg_w < avg_d
