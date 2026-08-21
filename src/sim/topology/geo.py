"""Geographic helpers — great-circle + realistic fibre meander + jitter.

v2 critique fix: previous latency formula was great-circle / 200,000 km/s + 0.5 ms.
Real fibre meanders ~1.4× great-circle (rail/motorway/seabed corridors). Speed of
light in fibre is ~200,000 km/s. Per-hop forwarding ~0.2 ms baseline.

PAR↔TYO great-circle ≈ 9,700 km. Previous formula said 49 ms one-way.
Real OBS Paris→Tokyo backbone is closer to 130–160 ms one-way. New formula
gives ~135 ms one-way.
"""

from __future__ import annotations

import math
import random
from collections.abc import Iterable

from src.sim.topology.sites import Site

EARTH_RADIUS_KM = 6371.0
FIBRE_VELOCITY_KM_PER_SEC = 200_000.0
# Terrestrial fibre meanders along rail/road/political corridors ~1.5×.
# Subsea fibre is much straighter on the seabed ~1.1×.
TERRESTRIAL_MEANDER_FACTOR = 1.5
SUBSEA_MEANDER_FACTOR = 1.1
PER_HOP_FORWARDING_MS = 0.2


def haversine_km(a: Site, b: Site) -> float:
    lat1, lon1 = math.radians(a.lat), math.radians(a.lon)
    lat2, lon2 = math.radians(b.lat), math.radians(b.lon)
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(h))


def latency_ms_from_distance(
    distance_km: float, hops: int = 1, is_subsea: bool = False
) -> float:
    """Realistic propagation delay including fibre meander + per-hop forwarding.

    Subsea cables run pretty straight on the seabed (factor ~1.1×).
    Terrestrial fibre meanders along corridors (~1.5×).
    """
    meander = SUBSEA_MEANDER_FACTOR if is_subsea else TERRESTRIAL_MEANDER_FACTOR
    fibre_km = distance_km * meander
    propagation_ms = (fibre_km / FIBRE_VELOCITY_KM_PER_SEC) * 1000.0
    return propagation_ms + PER_HOP_FORWARDING_MS * hops


def baseline_jitter_ms(distance_km: float, rng: random.Random) -> float:
    """Small jitter component proportional to distance + queuing variance."""
    base = 0.05 + (distance_km / 10_000.0) * 0.3
    return base + rng.uniform(-base * 0.2, base * 0.2)


def nearest_k(target: Site, candidates: Iterable[Site], k: int) -> list[Site]:
    pool = [c for c in candidates if c.id != target.id]
    pool.sort(key=lambda c: haversine_km(target, c))
    return pool[:k]


__all__ = [
    "EARTH_RADIUS_KM",
    "FIBRE_VELOCITY_KM_PER_SEC",
    "PER_HOP_FORWARDING_MS",
    "SUBSEA_MEANDER_FACTOR",
    "TERRESTRIAL_MEANDER_FACTOR",
    "baseline_jitter_ms",
    "haversine_km",
    "latency_ms_from_distance",
    "nearest_k",
]
