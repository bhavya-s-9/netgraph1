"""EP catalog adapter HTTP surface."""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from src.ep.main import app


@pytest.mark.asyncio
async def test_health_endpoint() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        r = await c.get("/health")
        assert r.status_code == 200
        assert r.json()["service"] == "ep-adapter"


@pytest.mark.asyncio
async def test_list_products() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        r = await c.get("/ep/catalog/products")
        assert r.status_code == 200
        products = r.json()
        assert isinstance(products, list)
        assert products  # catalog seeded by twin store
        sample = products[0]
        assert {"id", "kind", "family", "pop_eligibility"} <= set(sample)


@pytest.mark.asyncio
async def test_get_product_404_when_unknown() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        r = await c.get("/ep/catalog/products/does-not-exist")
        assert r.status_code == 404


@pytest.mark.asyncio
async def test_list_pops_carriers_bundles_jurisdictions() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        for path, required in (
            ("/ep/catalog/pops", {"id", "tier", "products_available"}),
            ("/ep/catalog/carriers", {"id", "name", "transit_quality"}),
            ("/ep/catalog/bundles", {"id", "name", "contents"}),
            ("/ep/catalog/jurisdictions", {"id", "name", "countries"}),
        ):
            r = await c.get(path)
            assert r.status_code == 200, path
            body = r.json()
            assert isinstance(body, list)
            if body:
                assert required <= set(body[0]), f"{path}: missing keys"
