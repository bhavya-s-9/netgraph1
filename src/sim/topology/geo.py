"""Great-circle geometry for site placement.

Used by backbone partial-mesh builder to find the K nearest siblings of each
Tier-1 site (`docs_netgraph/01-topology_algorithms.md`).
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from typing import TypeVar

T = TypeVar("T")

EARTH_RADIUS_KM: float = 6371.0


def great_circle_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Haversine great-circle distance between two lat/lon points (km)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlam / 2) ** 2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return EARTH_RADIUS_KM * c


def nearest_k(
    origin_lat: float,
    origin_lon: float,
    candidates: Iterable[T],
    *,
    lat_attr: str = "lat",
    lon_attr: str = "lon",
    k: int = 3,
    exclude: T | None = None,
) -> list[T]:
    """Return the K candidates nearest to (origin_lat, origin_lon).

    Ties broken by stable sort on candidate identity (string attr `id` if
    present, else `repr`), so reproducibility is preserved.
    """
    scored: list[tuple[float, str, T]] = []
    for c in candidates:
        if c is exclude:
            continue
        clat = float(getattr(c, lat_attr))
        clon = float(getattr(c, lon_attr))
        d = great_circle_km(origin_lat, origin_lon, clat, clon)
        ident = getattr(c, "id", None) or repr(c)
        scored.append((d, str(ident), c))
    scored.sort()
    return [item[2] for item in scored[:k]]


__all__ = ["EARTH_RADIUS_KM", "great_circle_km", "nearest_k"]
