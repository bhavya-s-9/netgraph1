"""Service classes + overlays sanity tests."""

from __future__ import annotations

import pytest

from src.sim.bss.service_classes import (
    all_base_classes,
    all_overlays,
    base_class,
    overlay,
)


def test_four_base_classes_present() -> None:
    ids = {b.id for b in all_base_classes()}
    assert ids == {"real_time", "critical_data", "standard", "best_effort"}


def test_four_overlays_present() -> None:
    ids = {o.id for o in all_overlays()}
    assert ids == {
        "cloud_connect_premium",
        "business_talk_voice",
        "iot_telemetry",
        "regulatory_sovereign",
    }


def test_real_time_strict_thresholds() -> None:
    rt = base_class("real_time")
    assert rt.dscp_mark == "EF"
    assert rt.dscp_value == 46
    assert rt.latency_breach_ms is not None and rt.latency_breach_ms <= 30


def test_best_effort_has_no_thresholds() -> None:
    be = base_class("best_effort")
    assert be.latency_breach_ms is None
    assert be.loss_breach_pct is None


def test_overlay_references_real_base() -> None:
    bases = {b.id for b in all_base_classes()}
    for o in all_overlays():
        assert o.on_top_of in bases


def test_base_class_missing_raises() -> None:
    with pytest.raises(KeyError):
        base_class("nope")  # type: ignore[arg-type]


def test_overlay_missing_raises() -> None:
    with pytest.raises(KeyError):
        overlay("nope")  # type: ignore[arg-type]
