"""Canonical 50-site catalogue.

Verbatim from `docs_netgraph/01-sites_full_list.md`. Lat/lon are real city
centroids. Weather zones use Köppen classification. `SITES_HASH` lets
reproducibility tests detect any drift in the catalogue.

NEVER reorder or rename entries without an ADR — `SITES_HASH` changes break
recorded audit references.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Final, Literal

Region = Literal["EMEA", "Americas", "APAC"]
Tier = Literal[1, 2, "5g_core"]
CoverageClass = Literal["urban", "suburban", "rural"]


@dataclass(frozen=True, slots=True)
class Site:
    """One physical site in the simulated network.

    `coverage_class` per `01-network_plan.md:186` (urban / suburban / rural).
    Iter 4 addition. Excluded from `sites_hash()` so audit refs stay stable.
    """

    id: str
    city: str
    country: str
    region: Region
    lat: float
    lon: float
    weather_zone: str
    tier: Tier
    timezone: str
    co_located_with: str | None = None
    coverage_class: CoverageClass = "urban"


_URB: CoverageClass = "urban"
_SUB: CoverageClass = "suburban"

TIER1_SITES: Final[tuple[Site, ...]] = (
    # Tier-1 backbone POPs — all national capitals / financial hubs → urban.
    Site("PAR", "Paris", "FR", "EMEA", 48.8566, 2.3522, "Cfb", 1,
         "Europe/Paris", coverage_class=_URB),
    Site("LON", "London", "UK", "EMEA", 51.5074, -0.1278, "Cfb", 1,
         "Europe/London", coverage_class=_URB),
    Site("FRA", "Frankfurt", "DE", "EMEA", 50.1109, 8.6821, "Cfb", 1,
         "Europe/Berlin", coverage_class=_URB),
    Site("AMS", "Amsterdam", "NL", "EMEA", 52.3676, 4.9041, "Cfb", 1,
         "Europe/Amsterdam", coverage_class=_URB),
    Site("MAD", "Madrid", "ES", "EMEA", 40.4168, -3.7038, "Csa", 1,
         "Europe/Madrid", coverage_class=_URB),
    Site("STO", "Stockholm", "SE", "EMEA", 59.3293, 18.0686, "Dfb", 1,
         "Europe/Stockholm", coverage_class=_URB),
    Site("NYC", "New York", "US", "Americas", 40.7128, -74.0060, "Cfa", 1,
         "America/New_York", coverage_class=_URB),
    Site("SFO", "San Francisco", "US", "Americas", 37.7749, -122.4194, "Csb", 1,
         "America/Los_Angeles", coverage_class=_URB),
    Site("TYO", "Tokyo", "JP", "APAC", 35.6762, 139.6503, "Cfa", 1,
         "Asia/Tokyo", coverage_class=_URB),
    Site("SIN", "Singapore", "SG", "APAC", 1.3521, 103.8198, "Af", 1,
         "Asia/Singapore", coverage_class=_URB),
)

TIER2_SITES: Final[tuple[Site, ...]] = (
    # Tier-2 metros. coverage_class derived from population + density:
    # urban  = > 2 M metro population
    # suburban = ~ 0.5 M–2 M metro or sprawl-pattern metros
    # rural  = none in our fleet (all sites are major metros; rural maps to
    #          SD-WAN branches, which aren't first-class sites here)
    # EMEA
    Site("MIL", "Milan", "IT", "EMEA", 45.4642, 9.1900, "Cfa", 2,
         "Europe/Rome", coverage_class=_URB),
    Site("ROM", "Rome", "IT", "EMEA", 41.9028, 12.4964, "Csa", 2,
         "Europe/Rome", coverage_class=_URB),
    Site("BAR", "Barcelona", "ES", "EMEA", 41.3851, 2.1734, "Csa", 2,
         "Europe/Madrid", coverage_class=_URB),
    Site("DUB", "Dublin", "IE", "EMEA", 53.3498, -6.2603, "Cfb", 2,
         "Europe/Dublin", coverage_class=_SUB),
    Site("MAN", "Manchester", "UK", "EMEA", 53.4808, -2.2426, "Cfb", 2,
         "Europe/London", coverage_class=_SUB),
    Site("MUN", "Munich", "DE", "EMEA", 48.1351, 11.5820, "Cfb", 2,
         "Europe/Berlin", coverage_class=_URB),
    Site("HAM", "Hamburg", "DE", "EMEA", 53.5511, 9.9937, "Cfb", 2,
         "Europe/Berlin", coverage_class=_URB),
    Site("WAW", "Warsaw", "PL", "EMEA", 52.2297, 21.0122, "Dfb", 2,
         "Europe/Warsaw", coverage_class=_URB),
    Site("VIE", "Vienna", "AT", "EMEA", 48.2082, 16.3738, "Cfb", 2,
         "Europe/Vienna", coverage_class=_URB),
    Site("BRU", "Brussels", "BE", "EMEA", 50.8503, 4.3517, "Cfb", 2,
         "Europe/Brussels", coverage_class=_URB),
    Site("ZUR", "Zurich", "CH", "EMEA", 47.3769, 8.5417, "Cfb", 2,
         "Europe/Zurich", coverage_class=_SUB),
    Site("LIS", "Lisbon", "PT", "EMEA", 38.7223, -9.1393, "Csa", 2,
         "Europe/Lisbon", coverage_class=_SUB),
    Site("IST", "Istanbul", "TR", "EMEA", 41.0082, 28.9784, "Csa", 2,
         "Europe/Istanbul", coverage_class=_URB),
    Site("DXB", "Dubai", "AE", "EMEA", 25.2048, 55.2708, "BWh", 2,
         "Asia/Dubai", coverage_class=_URB),
    Site("JNB", "Johannesburg", "ZA", "EMEA", -26.2041, 28.0473, "Cwb", 2,
         "Africa/Johannesburg", coverage_class=_SUB),
    Site("CAI", "Cairo", "EG", "EMEA", 30.0444, 31.2357, "BWh", 2,
         "Africa/Cairo", coverage_class=_URB),
    # Americas
    Site("TOR", "Toronto", "CA", "Americas", 43.6532, -79.3832, "Dfb", 2,
         "America/Toronto", coverage_class=_URB),
    Site("MTL", "Montreal", "CA", "Americas", 45.5017, -73.5673, "Dfb", 2,
         "America/Montreal", coverage_class=_SUB),
    Site("CHI", "Chicago", "US", "Americas", 41.8781, -87.6298, "Dfa", 2,
         "America/Chicago", coverage_class=_URB),
    Site("LAX", "Los Angeles", "US", "Americas", 34.0522, -118.2437, "Csb", 2,
         "America/Los_Angeles", coverage_class=_URB),
    Site("MIA", "Miami", "US", "Americas", 25.7617, -80.1918, "Am", 2,
         "America/New_York", coverage_class=_URB),
    Site("ATL", "Atlanta", "US", "Americas", 33.7490, -84.3880, "Cfa", 2,
         "America/New_York", coverage_class=_URB),
    Site("SAO", "São Paulo", "BR", "Americas", -23.5505, -46.6333, "Cfa", 2,
         "America/Sao_Paulo", coverage_class=_URB),
    # APAC
    Site("HKG", "Hong Kong", "HK", "APAC", 22.3193, 114.1694, "Cwa", 2,
         "Asia/Hong_Kong", coverage_class=_URB),
    Site("SEL", "Seoul", "KR", "APAC", 37.5665, 126.9780, "Dwa", 2,
         "Asia/Seoul", coverage_class=_URB),
    Site("SHA", "Shanghai", "CN", "APAC", 31.2304, 121.4737, "Cfa", 2,
         "Asia/Shanghai", coverage_class=_URB),
    Site("BJG", "Beijing", "CN", "APAC", 39.9042, 116.4074, "Dwa", 2,
         "Asia/Shanghai", coverage_class=_URB),
    Site("OSA", "Osaka", "JP", "APAC", 34.6937, 135.5023, "Cfa", 2,
         "Asia/Tokyo", coverage_class=_URB),
    Site("BOM", "Mumbai", "IN", "APAC", 19.0760, 72.8777, "Am", 2,
         "Asia/Kolkata", coverage_class=_URB),
    Site("DEL", "Delhi", "IN", "APAC", 28.6139, 77.2090, "BSh", 2,
         "Asia/Kolkata", coverage_class=_URB),
    Site("BKK", "Bangkok", "TH", "APAC", 13.7563, 100.5018, "Aw", 2,
         "Asia/Bangkok", coverage_class=_URB),
    Site("MEL", "Melbourne", "AU", "APAC", -37.8136, 144.9631, "Cfb", 2,
         "Australia/Melbourne", coverage_class=_SUB),
)

FIVEG_CORE_SITES: Final[tuple[Site, ...]] = (
    # All 5G core sites co-located with Tier-1 capitals → inherit urban.
    Site("5G-PAR", "Paris", "FR", "EMEA", 48.8566, 2.3522, "Cfb", "5g_core",
         "Europe/Paris", co_located_with="PAR", coverage_class=_URB),
    Site("5G-LON", "London", "UK", "EMEA", 51.5074, -0.1278, "Cfb", "5g_core",
         "Europe/London", co_located_with="LON", coverage_class=_URB),
    Site("5G-FRA", "Frankfurt", "DE", "EMEA", 50.1109, 8.6821, "Cfb", "5g_core",
         "Europe/Berlin", co_located_with="FRA", coverage_class=_URB),
    Site("5G-AMS", "Amsterdam", "NL", "EMEA", 52.3676, 4.9041, "Cfb", "5g_core",
         "Europe/Amsterdam", co_located_with="AMS", coverage_class=_URB),
    Site("5G-MAD", "Madrid", "ES", "EMEA", 40.4168, -3.7038, "Csa", "5g_core",
         "Europe/Madrid", co_located_with="MAD", coverage_class=_URB),
    Site("5G-NYC", "New York", "US", "Americas", 40.7128, -74.0060, "Cfa", "5g_core",
         "America/New_York", co_located_with="NYC", coverage_class=_URB),
    Site("5G-TYO", "Tokyo", "JP", "APAC", 35.6762, 139.6503, "Cfa", "5g_core",
         "Asia/Tokyo", co_located_with="TYO", coverage_class=_URB),
    Site("5G-SIN", "Singapore", "SG", "APAC", 1.3521, 103.8198, "Af", "5g_core",
         "Asia/Singapore", co_located_with="SIN", coverage_class=_URB),
)

ALL_SITES: Final[tuple[Site, ...]] = TIER1_SITES + TIER2_SITES + FIVEG_CORE_SITES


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
            "co_located_with": s.co_located_with,
        }
        for s in ALL_SITES
    ]
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def by_id(site_id: str) -> Site:
    """Lookup a Site by id; raises KeyError if absent."""
    for s in ALL_SITES:
        if s.id == site_id:
            return s
    raise KeyError(f"unknown site id: {site_id!r}")


def by_region(region: Region) -> tuple[Site, ...]:
    return tuple(s for s in ALL_SITES if s.region == region)


def by_tier(tier: Tier) -> tuple[Site, ...]:
    return tuple(s for s in ALL_SITES if s.tier == tier)


# Quick counts for distribution checks in tests.
SITE_COUNT_TIER1: Final[int] = len(TIER1_SITES)
SITE_COUNT_TIER2: Final[int] = len(TIER2_SITES)
SITE_COUNT_5G: Final[int] = len(FIVEG_CORE_SITES)
SITE_COUNT_TOTAL: Final[int] = len(ALL_SITES)


__all__ = [
    "ALL_SITES",
    "CoverageClass",
    "FIVEG_CORE_SITES",
    "Region",
    "SITE_COUNT_5G",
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
