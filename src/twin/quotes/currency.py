"""Multi-currency display layer.

Pricing values are synthetic placeholders (real Orange tariff engine deferred
to v3 per critique item #1). This module handles conversion at quote-display
time only.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Final

import yaml

_FX_YAML: Final[Path] = Path(__file__).resolve().parents[3] / "data" / "fx_rates.yaml"

TAX_PLACEHOLDER_PCT: Final[float] = 5.0  # §0.4.4 — real per-jurisdiction tax in v3


@dataclass(frozen=True, slots=True)
class FxRates:
    base: str
    snapshot_date: str
    rates: dict[str, float]


@lru_cache(maxsize=1)
def rates() -> FxRates:
    raw = yaml.safe_load(_FX_YAML.read_text(encoding="utf-8"))
    return FxRates(
        base=raw["base"],
        snapshot_date=str(raw["snapshot_date"]),
        rates={k: float(v) for k, v in raw["rates"].items()},
    )


def convert_eur_to(amount_eur: float, target_currency: str) -> float:
    table = rates().rates
    if target_currency not in table:
        raise KeyError(f"unknown currency: {target_currency!r}")
    return round(amount_eur * table[target_currency], 2)


def apply_tax(subtotal: float) -> tuple[float, float]:
    tax = round(subtotal * (TAX_PLACEHOLDER_PCT / 100.0), 2)
    return tax, round(subtotal + tax, 2)


__all__ = [
    "FxRates",
    "TAX_PLACEHOLDER_PCT",
    "apply_tax",
    "convert_eur_to",
    "rates",
]
