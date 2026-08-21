"""Dashboard tile endpoints — shape + content sanity."""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from src.twin.main import app


@pytest.mark.asyncio
async def test_presales_dashboard_has_tiles() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        r = await c.get("/twin/dashboard/presales")
        assert r.status_code == 200
        body = r.json()
        ids = {t["id"] for t in body["tiles"]}
        assert {"catalog_summary", "services_by_tier", "top_customers",
                "bandwidth_by_class", "presales_quick_actions"} <= ids


@pytest.mark.asyncio
async def test_whatif_dashboard_has_tiles() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        r = await c.get("/twin/dashboard/whatif")
        assert r.status_code == 200
        ids = {t["id"] for t in r.json()["tiles"]}
        assert {"bottlenecks", "sellable_per_pop", "upcoming_maintenance",
                "reliability_hotspots", "upgrade_roadmap",
                "recent_whatif_queries"} <= ids


@pytest.mark.asyncio
async def test_postsales_dashboard_has_tiles() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        r = await c.get("/twin/dashboard/postsales")
        assert r.status_code == 200
        ids = {t["id"] for t in r.json()["tiles"]}
        assert {"active_incidents", "service_health", "active_maintenance",
                "sla_exposure", "recent_pushes"} <= ids


@pytest.mark.asyncio
async def test_cadences_endpoint() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        r = await c.get("/twin/dashboard/cadences")
        assert r.status_code == 200
        body = r.json()
        assert set(body) == {"presales", "whatif", "postsales"}
        # Sanity: post-sales is the most-frequent refresh (incidents matter).
        assert body["postsales"] <= body["presales"] <= body["whatif"]


@pytest.mark.asyncio
async def test_tile_payload_shape() -> None:
    """Every tile must expose id/title/subtitle and lists for metrics + items."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        r = await c.get("/twin/dashboard/presales")
        for t in r.json()["tiles"]:
            assert {"id", "title", "subtitle", "metrics", "items"} <= set(t)
            assert isinstance(t["metrics"], list)
            assert isinstance(t["items"], list)
