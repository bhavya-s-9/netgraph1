"""Site catalogue loader for v2.

Loads 56 sites (12 Tier-1 + 44 Tier-2) from `data/sites_v2.yaml`. Lat/lon
harvested from Ng-v1; 5G core sites dropped per EP-centric pivot.

`sites_hash()` returns a deterministic hash over the canonical site list —
used as a reproducibility check so any drift in the catalogue is detectable
in audit references.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal

import yaml

Region = Literal["EMEA", "Americas", "APAC"]
Tier = Literal[1, 2]
CoverageClass = Literal["urban", "suburban", "rural"]

_SITES_YAML: Final[Path] = (
    Path(__file__).resolve().parents[3] / "data" / "sites_v2.yaml"
)


@dataclass(frozen=True, slots=True)
class Site:
    """One physical site (POP) in the simulated network."""

    id: str
    city: str
    country: str
    region: Region
    lat: float
    lon: float
    weather_zone: str
    tier: Tier
    timezone: str
    coverage_class: CoverageClass


def _load() -> tuple[tuple[Site, ...], tuple[Site, ...]]:
    raw = yaml.safe_load(_SITES_YAML.read_text(encoding="utf-8"))
    tier1 = tuple(
        Site(
            id=r["id"],
            city=r["city"],
            country=r["country"],
            region=r["region"],
            lat=float(r["lat"]),
            lon=float(r["lon"]),
            weather_zone=r["weather_zone"],
            tier=1,
            timezone=r["timezone"],
            coverage_class=r["coverage_class"],
        )
        for r in raw["tier1"]
    )
    tier2 = tuple(
        Site(
            id=r["id"],
            city=r["city"],
            country=r["country"],
            region=r["region"],
            lat=float(r["lat"]),
            lon=float(r["lon"]),
            weather_zone=r["weather_zone"],
            tier=2,
            timezone=r["timezone"],
            coverage_class=r["coverage_class"],
        )
        for r in raw["tier2"]
    )
    return tier1, tier2


TIER1_SITES: Final[tuple[Site, ...]]
TIER2_SITES: Final[tuple[Site, ...]]
TIER1_SITES, TIER2_SITES = _load()
ALL_SITES: Final[tuple[Site, ...]] = TIER1_SITES + TIER2_SITES

SITE_COUNT_TIER1: Final[int] = len(TIER1_SITES)
SITE_COUNT_TIER2: Final[int] = len(TIER2_SITES)
SITE_COUNT_TOTAL: Final[int] = len(ALL_SITES)


def sites_hash() -> str:
    """SHA-256 over the canonical site list. Stable across runs."""
    payload = [
        {
            "id": s.id,
            "city": s.city,
            "country": s.country,
            "region": s.region,
            "lat": s.lat,
            "lon": s.lon,
            "weather_zone": s.weather_zone,
            "tier": s.tier,
            "timezone": s.timezone,
        }
        for s in ALL_SITES
    ]
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def by_id(site_id: str) -> Site:
    for s in ALL_SITES:
        if s.id == site_id:
            return s
    raise KeyError(f"unknown site id: {site_id!r}")


def by_region(region: Region) -> tuple[Site, ...]:
    return tuple(s for s in ALL_SITES if s.region == region)


def by_tier(tier: Tier) -> tuple[Site, ...]:
    return tuple(s for s in ALL_SITES if s.tier == tier)


__all__ = [
    "ALL_SITES",
    "CoverageClass",
    "Region",
    "SITE_COUNT_TIER1",
    "SITE_COUNT_TIER2",
    "SITE_COUNT_TOTAL",
    "Site",
    "TIER1_SITES",
    "TIER2_SITES",
    "Tier",
    "by_id",
    "by_region",
    "by_tier",
    "sites_hash",
]
