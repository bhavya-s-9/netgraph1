"""Service class registry — loaded from data/service_classes_v2.yaml.

Orange 4-class commercial model + 4 product overlays.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml

BaseClassId = Literal["real_time", "critical_data", "standard", "best_effort"]
OverlayId = Literal["cloud_connect_premium", "business_talk_voice",
                    "iot_telemetry", "regulatory_sovereign"]

_YAML = Path(__file__).resolve().parents[3] / "data" / "service_classes_v2.yaml"


@dataclass(frozen=True, slots=True)
class BaseClass:
    id: BaseClassId
    name: str
    dscp_mark: str
    dscp_value: int
    typical_use: str
    latency_warn_ms: float | None
    latency_breach_ms: float | None
    loss_warn_pct: float | None
    loss_breach_pct: float | None
    jitter_warn_ms: float | None
    jitter_breach_ms: float | None
    priority_weight: float


@dataclass(frozen=True, slots=True)
class Overlay:
    id: OverlayId
    on_top_of: BaseClassId
    extra_constraints: dict[str, object]


@lru_cache(maxsize=1)
def _load() -> tuple[tuple[BaseClass, ...], tuple[Overlay, ...]]:
    raw = yaml.safe_load(_YAML.read_text(encoding="utf-8"))
    bases = tuple(
        BaseClass(
            id=r["id"],
            name=r["name"],
            dscp_mark=r["dscp_mark"],
            dscp_value=r["dscp_value"],
            typical_use=r["typical_use"],
            latency_warn_ms=r["latency_warn_ms"],
            latency_breach_ms=r["latency_breach_ms"],
            loss_warn_pct=r["loss_warn_pct"],
            loss_breach_pct=r["loss_breach_pct"],
            jitter_warn_ms=r["jitter_warn_ms"],
            jitter_breach_ms=r["jitter_breach_ms"],
            priority_weight=r["priority_weight"],
        )
        for r in raw["base_classes"]
    )
    overlays = tuple(
        Overlay(
            id=r["id"],
            on_top_of=r["on_top_of"],
            extra_constraints=dict(r.get("extra_constraints", {})),
        )
        for r in raw["overlays"]
    )
    return bases, overlays


def all_base_classes() -> tuple[BaseClass, ...]:
    return _load()[0]


def all_overlays() -> tuple[Overlay, ...]:
    return _load()[1]


def base_class(class_id: BaseClassId) -> BaseClass:
    for b in all_base_classes():
        if b.id == class_id:
            return b
    raise KeyError(f"unknown base class: {class_id!r}")


def overlay(overlay_id: OverlayId) -> Overlay:
    for o in all_overlays():
        if o.id == overlay_id:
            return o
    raise KeyError(f"unknown overlay: {overlay_id!r}")


__all__ = [
    "BaseClass",
    "BaseClassId",
    "Overlay",
    "OverlayId",
    "all_base_classes",
    "all_overlays",
    "base_class",
    "overlay",
]
