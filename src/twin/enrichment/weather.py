"""Weather enrichment via Open-Meteo.

Per Iter 4 decision #3: real free weather API. Open-Meteo
(https://open-meteo.com/) — no API key required, generous limits
(10 000 requests / day non-commercial).

Robustness:
- Per-site 15-minute cache keyed by `site_id` (saves API calls).
- Exponential-backoff retry via `tenacity` (3 attempts: 1s, 2s, 4s).
- Circuit breaker via `circuitbreaker`: after 5 consecutive failures
  in 60 s the breaker opens and `fetch_weather` returns the synthetic
  fallback for 60 s before retrying upstream.
- Offline fallback derives a `WeatherSnapshot` from the Köppen zone
  + day-of-year so callers always get a usable answer.

We deliberately keep the call surface tiny: one async function
returning a `WeatherSnapshot`. The Twin sites endpoint awaits it
on read; the cache layer absorbs the latency.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from typing import Final, Literal

import httpx
from circuitbreaker import CircuitBreakerError, circuit
from tenacity import (
    AsyncRetrying,
    RetryError,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from src.common.logging import logger
from src.sim.topology.cities import ALL_SITES, Site

OPEN_METEO_URL: Final[str] = "https://api.open-meteo.com/v1/forecast"
CACHE_TTL = timedelta(minutes=15)
BREAKER_FAIL_THRESHOLD = 5
BREAKER_RECOVERY_SEC = 60
HTTP_TIMEOUT_SEC = 4.0
RETRY_ATTEMPTS = 3

Risk = Literal["low", "moderate", "elevated", "high"]


@dataclass(slots=True, frozen=True)
class WeatherSnapshot:
    """Current-conditions reading at a site."""

    site_id: str
    temperature_c: float
    wind_speed_kmh: float
    precipitation_mm_h: float
    cloud_cover_pct: float
    severe_weather_risk: Risk
    source: Literal["open-meteo", "fallback"]
    fetched_at: datetime

    def to_dict(self) -> dict[str, object]:
        out = asdict(self)
        out["fetched_at"] = self.fetched_at.isoformat()
        return out


_CACHE: dict[str, WeatherSnapshot] = {}


def reset_weather_cache() -> None:
    _CACHE.clear()


def _site_by_id(site_id: str) -> Site | None:
    for s in ALL_SITES:
        if s.id == site_id:
            return s
    return None


def _risk_from_conditions(
    *,
    wind_speed_kmh: float,
    precipitation_mm_h: float,
    cloud_cover_pct: float,
) -> Risk:
    """Telecom-relevant risk: wind + precipitation drive outages."""
    if wind_speed_kmh >= 80 or precipitation_mm_h >= 20:
        return "high"
    if wind_speed_kmh >= 50 or precipitation_mm_h >= 8:
        return "elevated"
    if wind_speed_kmh >= 30 or precipitation_mm_h >= 2 or cloud_cover_pct >= 80:
        return "moderate"
    return "low"


def _synthetic_from_koppen(site: Site, now: datetime) -> WeatherSnapshot:
    """Offline fallback: derive current conditions from Köppen zone +
    day-of-year using a deterministic seasonal model. Real data when
    Open-Meteo is reachable; this only fires after retries + breaker
    + cache miss.
    """
    doy = now.timetuple().tm_yday
    season_phase = math.sin(2 * math.pi * doy / 365.0)

    base = _KOPPEN_PROFILE.get(site.weather_zone, (15.0, 10.0, 2.0, 50.0))
    base_t, daily_amp, base_precip, base_cloud = base
    is_southern = site.lat < 0
    temperature_c = base_t + (-season_phase if is_southern else season_phase) * daily_amp
    precipitation_mm_h = max(0.0, base_precip + season_phase * 0.5)
    cloud_cover_pct = max(0.0, min(100.0, base_cloud + season_phase * 10.0))
    wind_speed_kmh = 15.0 + max(0.0, season_phase) * 10.0
    return WeatherSnapshot(
        site_id=site.id,
        temperature_c=round(temperature_c, 1),
        wind_speed_kmh=round(wind_speed_kmh, 1),
        precipitation_mm_h=round(precipitation_mm_h, 2),
        cloud_cover_pct=round(cloud_cover_pct, 1),
        severe_weather_risk=_risk_from_conditions(
            wind_speed_kmh=wind_speed_kmh,
            precipitation_mm_h=precipitation_mm_h,
            cloud_cover_pct=cloud_cover_pct,
        ),
        source="fallback",
        fetched_at=now,
    )


# Köppen zone → (baseline °C, daily amplitude °C, baseline precip mm/h, baseline cloud %).
_KOPPEN_PROFILE: Final[dict[str, tuple[float, float, float, float]]] = {
    "Af":  (27.0, 1.0, 8.0, 80.0),
    "Am":  (26.0, 2.0, 6.0, 70.0),
    "Aw":  (28.0, 3.0, 4.0, 50.0),
    "BWh": (30.0, 8.0, 0.1, 20.0),
    "BSh": (28.0, 8.0, 0.5, 30.0),
    "Cfa": (18.0, 10.0, 3.0, 60.0),
    "Cfb": (12.0, 8.0, 2.0, 65.0),
    "Csa": (18.0, 9.0, 1.0, 40.0),
    "Csb": (15.0, 8.0, 1.0, 45.0),
    "Cwa": (22.0, 9.0, 5.0, 65.0),
    "Cwb": (16.0, 6.0, 4.0, 60.0),
    "Dfa": (10.0, 14.0, 2.5, 60.0),
    "Dfb": (8.0, 12.0, 2.0, 60.0),
    "Dwa": (12.0, 14.0, 2.0, 55.0),
}


def _is_cache_fresh(snapshot: WeatherSnapshot, now: datetime) -> bool:
    return (now - snapshot.fetched_at) < CACHE_TTL


@circuit(  # type: ignore[untyped-decorator]
    failure_threshold=BREAKER_FAIL_THRESHOLD,
    recovery_timeout=BREAKER_RECOVERY_SEC,
    expected_exception=(httpx.HTTPError, RetryError, TimeoutError),
)
async def _fetch_remote(site: Site) -> dict[str, float]:
    """One HTTP round-trip to Open-Meteo with tenacity retry."""
    async for attempt in AsyncRetrying(
        stop=stop_after_attempt(RETRY_ATTEMPTS),
        wait=wait_exponential(multiplier=1, min=1, max=4),
        retry=retry_if_exception_type((httpx.HTTPError, TimeoutError)),
        reraise=True,
    ):
        with attempt:
            return await _do_get(site)
    raise RuntimeError("unreachable")  # tenacity always raises or returns


async def _do_get(site: Site) -> dict[str, float]:
    params: dict[str, str | float] = {
        "latitude": site.lat,
        "longitude": site.lon,
        "current": "temperature_2m,wind_speed_10m,precipitation,cloud_cover",
        "timezone": "UTC",
    }
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT_SEC) as client:
        resp = await client.get(OPEN_METEO_URL, params=params)
        resp.raise_for_status()
        data = resp.json()
        current = data.get("current") or {}
        if not current:
            raise httpx.HTTPError("open-meteo: empty `current` block")
        return {
            "temperature_c": float(current.get("temperature_2m", 0.0)),
            "wind_speed_kmh": float(current.get("wind_speed_10m", 0.0)),
            "precipitation_mm_h": float(current.get("precipitation", 0.0)),
            "cloud_cover_pct": float(current.get("cloud_cover", 0.0)),
        }


async def fetch_weather(
    site_id: str, *, force_refresh: bool = False,
) -> WeatherSnapshot | None:
    """Fetch current conditions for one site. None ⇒ unknown site id."""
    site = _site_by_id(site_id)
    if site is None:
        return None
    now = datetime.now(tz=UTC)
    if not force_refresh:
        cached = _CACHE.get(site_id)
        if cached is not None and _is_cache_fresh(cached, now):
            return cached

    try:
        remote = await _fetch_remote(site)
        snapshot = WeatherSnapshot(
            site_id=site.id,
            temperature_c=round(remote["temperature_c"], 1),
            wind_speed_kmh=round(remote["wind_speed_kmh"], 1),
            precipitation_mm_h=round(remote["precipitation_mm_h"], 2),
            cloud_cover_pct=round(remote["cloud_cover_pct"], 1),
            severe_weather_risk=_risk_from_conditions(
                wind_speed_kmh=remote["wind_speed_kmh"],
                precipitation_mm_h=remote["precipitation_mm_h"],
                cloud_cover_pct=remote["cloud_cover_pct"],
            ),
            source="open-meteo",
            fetched_at=now,
        )
    except (httpx.HTTPError, RetryError, CircuitBreakerError, TimeoutError) as e:
        logger.bind(process="twin").warning(
            "open-meteo unreachable, using fallback",
            site_id=site_id, error=str(e),
        )
        snapshot = _synthetic_from_koppen(site, now)
    except Exception as e:
        logger.bind(process="twin").exception(
            "weather fetch unexpected error", site_id=site_id, error=str(e),
        )
        snapshot = _synthetic_from_koppen(site, now)

    _CACHE[site_id] = snapshot
    return snapshot


__all__ = [
    "OPEN_METEO_URL",
    "Risk",
    "WeatherSnapshot",
    "fetch_weather",
    "reset_weather_cache",
]
