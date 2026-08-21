"""Bundles loader."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

_YAML = Path(__file__).resolve().parents[3] / "data" / "bundles_v2.yaml"


@dataclass(frozen=True, slots=True)
class Bundle:
    id: str
    name: str
    contents: tuple[str, ...]
    discount_pct: float
    min_contract_months: int


@lru_cache(maxsize=1)
def all_bundles() -> tuple[Bundle, ...]:
    raw = yaml.safe_load(_YAML.read_text(encoding="utf-8"))
    return tuple(
        Bundle(
            id=r["id"],
            name=r["name"],
            contents=tuple(r["contents"]),
            discount_pct=float(r["discount_pct"]),
            min_contract_months=int(r["min_contract_months"]),
        )
        for r in raw["bundles"]
    )


def bundle_by_id(bundle_id: str) -> Bundle:
    for b in all_bundles():
        if b.id == bundle_id:
            return b
    raise KeyError(f"unknown bundle: {bundle_id!r}")


def bundles_containing(product_id: str) -> tuple[Bundle, ...]:
    return tuple(b for b in all_bundles() if product_id in b.contents)


__all__ = ["Bundle", "all_bundles", "bundle_by_id", "bundles_containing"]
