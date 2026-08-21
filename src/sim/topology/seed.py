"""Topology seed YAML loader — declarative overrides on the procedural builder."""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

_YAML = Path(__file__).resolve().parents[3] / "data" / "topology_seed_v2.yaml"


@dataclass(frozen=True, slots=True)
class ExtraBackbonePair:
    a: str
    b: str
    carrier_hint: str | None = None
    cable_hint: str | None = None


@dataclass(frozen=True, slots=True)
class TopologySeed:
    device_count_overrides: dict[str, dict[str, int]] = field(default_factory=dict)
    extra_backbone_pairs: tuple[ExtraBackbonePair, ...] = ()
    link_maintenance_hints: dict[str, Any] = field(default_factory=dict)


@lru_cache(maxsize=1)
def load_seed() -> TopologySeed:
    raw = yaml.safe_load(_YAML.read_text(encoding="utf-8")) or {}
    extras = tuple(
        ExtraBackbonePair(
            a=e["a"],
            b=e["b"],
            carrier_hint=e.get("carrier_hint"),
            cable_hint=e.get("cable_hint"),
        )
        for e in (raw.get("extra_backbone_pairs") or [])
    )
    return TopologySeed(
        device_count_overrides=raw.get("device_count_overrides") or {},
        extra_backbone_pairs=extras,
        link_maintenance_hints=raw.get("link_maintenance_hints") or {},
    )


__all__ = ["ExtraBackbonePair", "TopologySeed", "load_seed"]
