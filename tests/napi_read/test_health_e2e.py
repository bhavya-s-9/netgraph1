"""End-to-end: bootstrap → cadence → inject → 3 cadences red → DOWN → Twin read."""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from src.napi.read.health_prober import fault_injector
from src.napi.read.main import app as napi_app
from src.napi.read.main import scheduler
from src.twin.main import app as twin_app
from src.twin.store.service_health import store


@pytest.fixture(autouse=True)
def _reset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NETGRAPH_INSECURE_DEV", "1")
    monkeypatch.delenv("NETGRAPH_NAPI_READ_TOKEN", raising=False)
    fault_injector().reset()
    store().reset()
    scheduler.targets.clear()
    scheduler.stats.probes_issued = 0
    scheduler.stats.probes_rate_limited = 0
    scheduler.stats.cadences = 0
    scheduler.stats.pool_too_small = 0
    scheduler.stats.vantage_rotations = 0


@pytest.mark.asyncio
async def test_bootstrap_loads_targets() -> None:
    transport = ASGITransport(app=napi_app)
    async with AsyncClient(transport=transport, base_url="http://t") as client:
        r = await client.post(
            "/napi/read/health/bootstrap",
            json={"limit": 50, "k_vantages": 2},
        )
        assert r.status_code == 200
        payload = r.json()
        assert payload["services_loaded"] == 50
        assert payload["targets_built"] > 0
        assert payload["candidate_vantage_pops"] > 0


@pytest.mark.asyncio
async def test_cadence_and_summary() -> None:
    transport = ASGITransport(app=napi_app)
    async with AsyncClient(transport=transport, base_url="http://t") as client:
        await client.post("/napi/read/health/bootstrap", json={"limit": 10})
        r = await client.post("/napi/read/health/cadence")
        assert r.status_code == 200
        body = r.json()
        assert body["probes_issued"] > 0
        assert body["verdicts"]["green"] > 0

        stats = (await client.get("/napi/read/health/stats")).json()
        assert stats["services_tracked"] == 10
        assert stats["summary"]["UNKNOWN"] >= 0


@pytest.mark.asyncio
async def test_inject_red_then_three_cadences_makes_down() -> None:
    transport = ASGITransport(app=napi_app)
    async with AsyncClient(transport=transport, base_url="http://t") as client:
        await client.post("/napi/read/health/bootstrap", json={"limit": 5})
        # Pick the first tracked service.
        tracked = scheduler.targets[0]
        await client.post(
            "/napi/read/health/inject",
            json={"service_id": tracked.service_id, "state": "red"},
        )
        for _ in range(3):
            await client.post("/napi/read/health/cadence")
        stats = (await client.get("/napi/read/health/stats")).json()
        assert stats["summary"]["DOWN"] >= 1


@pytest.mark.asyncio
async def test_twin_read_endpoint_returns_health() -> None:
    transport_napi = ASGITransport(app=napi_app)
    async with AsyncClient(transport=transport_napi, base_url="http://n") as napi:
        await napi.post("/napi/read/health/bootstrap", json={"limit": 5})
        await napi.post("/napi/read/health/cadence")
        tracked = scheduler.targets[0]
        transport_twin = ASGITransport(app=twin_app)
        async with AsyncClient(transport=transport_twin, base_url="http://t") as twin:
            r = await twin.get(f"/twin/services/{tracked.service_id}/health")
            assert r.status_code == 200
            payload = r.json()
            assert payload["service_id"] == tracked.service_id
            assert payload["last_verdict"] == "green"
            assert payload["last_vantage_results"]  # at least one vantage


@pytest.mark.asyncio
async def test_twin_summary_endpoint() -> None:
    transport_napi = ASGITransport(app=napi_app)
    async with AsyncClient(transport=transport_napi, base_url="http://n") as napi:
        await napi.post("/napi/read/health/bootstrap", json={"limit": 5})
        await napi.post("/napi/read/health/cadence")
        transport_twin = ASGITransport(app=twin_app)
        async with AsyncClient(transport=transport_twin, base_url="http://t") as twin:
            payload = (await twin.get("/twin/services/health/summary")).json()
            assert payload["tracked_total"] == 5
            assert payload["by_status"]["UNKNOWN"] + payload["by_status"]["HEALTHY"] == 5


@pytest.mark.asyncio
async def test_heal_returns_service_to_green_track() -> None:
    transport = ASGITransport(app=napi_app)
    async with AsyncClient(transport=transport, base_url="http://t") as client:
        await client.post("/napi/read/health/bootstrap", json={"limit": 3})
        sid = scheduler.targets[0].service_id
        await client.post(
            "/napi/read/health/inject", json={"service_id": sid, "state": "red"}
        )
        await client.post("/napi/read/health/cadence")
        await client.post("/napi/read/health/heal", json={"service_id": sid})
        # Heal alone doesn't change status; the next green cadence does.
        await client.post("/napi/read/health/cadence")
        h = store().get(sid)
        assert h is not None
        assert h.last_verdict == "green"
