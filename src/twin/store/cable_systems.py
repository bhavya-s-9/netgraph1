"""Cable systems loader — subsea + terrestrial fibre routes."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

_YAML = Path(__file__).resolve().parents[3] / "data" / "cable_systems_v2.yaml"


@dataclass(frozen=True, slots=True)
class CableSystem:
    id: str
    name: str
    endpoints: tuple[str, ...]
    intermediate_pops: tuple[str, ...]
    carriers: tuple[str, ...]
    capacity_tbps: float

    def lands_at(self, pop_id: str) -> bool:
        return pop_id in self.endpoints or pop_id in self.intermediate_pops


@lru_cache(maxsize=1)
def all_cables() -> tuple[CableSystem, ...]:
    raw = yaml.safe_load(_YAML.read_text(encoding="utf-8"))
    return tuple(
        CableSystem(
            id=r["id"],
            name=r["name"],
            endpoints=tuple(r["endpoints"]),
            intermediate_pops=tuple(r.get("intermediate_pops") or ()),
            carriers=tuple(r["carriers"]),
            capacity_tbps=float(r["capacity_tbps"]),
        )
        for r in raw["cables"]
    )


def cable_by_id(cable_id: str) -> CableSystem:
    for c in all_cables():
        if c.id == cable_id:
            return c
    raise KeyError(f"unknown cable: {cable_id!r}")


def cables_between(pop_a: str, pop_b: str) -> tuple[CableSystem, ...]:
    """Cables that connect two POPs (either as endpoints or both as intermediate)."""
    out: list[CableSystem] = []
    for c in all_cables():
        if c.lands_at(pop_a) and c.lands_at(pop_b):
            out.append(c)
    return tuple(out)


def cables_landing_at(pop_id: str) -> tuple[CableSystem, ...]:
    return tuple(c for c in all_cables() if c.lands_at(pop_id))


__all__ = [
    "CableSystem",
    "all_cables",
    "cable_by_id",
    "cables_between",
    "cables_landing_at",
]
