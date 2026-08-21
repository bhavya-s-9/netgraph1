"""Local-incumbent telco loader.

Real Orange Business uses different last-mile + in-country providers in each
country. This module loads that mapping and is consumed by the BSS service-path
generator + future Mitigation Agent (so it can finger the right local provider
when a fault is in the last-mile segment).

Distinct from international wholesale carriers (see `catalog.py`).
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Final

import yaml

_YAML: Final[Path] = (
    Path(__file__).resolve().parents[3] / "data" / "local_incumbents_v2.yaml"
)


@dataclass(frozen=True, slots=True)
class LocalIncumbent:
    country: str
    country_name: str
    providers: tuple[str, ...]
    dominant: str


@lru_cache(maxsize=1)
def all_incumbents() -> tuple[LocalIncumbent, ...]:
    raw = yaml.safe_load(_YAML.read_text(encoding="utf-8"))
    return tuple(
        LocalIncumbent(
            country=r["country"],
            country_name=r["country_name"],
            providers=tuple(r["providers"]),
            dominant=r["dominant"],
        )
        for r in raw["incumbents"]
    )


def for_country(country_iso: str) -> LocalIncumbent | None:
    for i in all_incumbents():
        if i.country == country_iso:
            return i
    return None


def dominant_provider(country_iso: str) -> str | None:
    inc = for_country(country_iso)
    return inc.dominant if inc else None


__all__ = [
    "LocalIncumbent",
    "all_incumbents",
    "dominant_provider",
    "for_country",
]
