"""Per-site enrichment: weather + coverage.

Weather pulled from Open-Meteo (free, no API key) with retry + cache +
offline fallback. Coverage derived from the site catalogue
(`src/sim/topology/cities.py`).
"""

from __future__ import annotations

from src.twin.enrichment.coverage import coverage_class_for
from src.twin.enrichment.weather import (
    WeatherSnapshot,
    fetch_weather,
    reset_weather_cache,
)

__all__ = [
    "WeatherSnapshot",
    "coverage_class_for",
    "fetch_weather",
    "reset_weather_cache",
]
