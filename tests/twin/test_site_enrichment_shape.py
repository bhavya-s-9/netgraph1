"""Explicit shape assertions for `/topology/site/{id}` enrichment.

Calls the topology route handlers directly so the AsyncDriver runs on
the same event loop as the test — avoids the pytest-asyncio loop split
that TestClient triggers.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import HTTPException

from src.twin.routes.topology import list_sites, site_detail


def _is_urban_or_known(value: Any) -> bool:
    return value in {"urban", "suburban", "rural", None}


async def _known_site_id() -> str:
    payload = await list_sites()
    items = payload.get("items") or []
    if not items:
        pytest.skip("no sites returned")
    for s in items:
        if s.get("id") == "PAR":
            return "PAR"
    return str(items[0]["id"])


@pytest.mark.fast
async def test_site_response_carries_all_documented_keys(
    neo4j_available: bool,
) -> None:
    """Per `09-api_reference.md` /topology/site/{id} returns site row
    enriched with weather + coverage_class."""
    site_id = await _known_site_id()
    body = await site_detail(site_id)
    # Site fields from Neo4j.
    for key in ("id", "city", "country", "region", "tier", "timezone"):
        assert key in body, f"missing site field {key!r}"
    assert body["id"] == site_id
    # Enrichment fields.
    assert "coverage_class" in body
    assert _is_urban_or_known(body["coverage_class"])
    assert "weather" in body
    weather = body["weather"]
    if weather is None:
        pytest.skip("weather fetch returned None (likely unknown site)")
    # Weather shape per `src/twin/enrichment/weather.py:WeatherSnapshot`.
    for key in (
        "site_id", "temperature_c", "wind_speed_kmh",
        "precipitation_mm_h", "cloud_cover_pct",
        "severe_weather_risk", "source", "fetched_at",
    ):
        assert key in weather, f"missing weather field {key!r}"
    assert weather["site_id"] == site_id
    assert weather["severe_weather_risk"] in {"low", "moderate", "elevated", "high"}
    assert weather["source"] in {"open-meteo", "fallback"}
    assert isinstance(weather["temperature_c"], int | float)
    assert isinstance(weather["wind_speed_kmh"], int | float)
    assert isinstance(weather["precipitation_mm_h"], int | float)
    assert isinstance(weather["cloud_cover_pct"], int | float)


@pytest.mark.fast
async def test_site_response_coverage_matches_catalogue(
    neo4j_available: bool,
) -> None:
    """Coverage_class must align with what `src/sim/topology/cities.py`
    declares — guards against drift between layers."""
    par = await site_detail("PAR")
    assert par["coverage_class"] == "urban"

    try:
        dub = await site_detail("DUB")
    except HTTPException:
        pytest.skip("DUB site not present in Neo4j")
    # DUB is one of the 7 suburban sites per Iter 4 catalogue update.
    assert dub["coverage_class"] == "suburban"


@pytest.mark.fast
async def test_unknown_site_raises_404(neo4j_available: bool) -> None:
    with pytest.raises(HTTPException) as exc:
        await site_detail("NOT-A-REAL-SITE")
    assert exc.value.status_code == 404
