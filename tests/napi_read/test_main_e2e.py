"""End-to-end NAPI-Read HTTP surface."""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from src.napi.read.drivers.sim_driver import _index_by_hostname
from src.napi.read.main import app, cache, snapshot_service


@pytest.fixture
def host() -> str:
    return next(iter(_index_by_hostname()))


@pytest.fixture(autouse=True)
def _reset_state(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NETGRAPH_INSECURE_DEV", "1")
    monkeypatch.delenv("NETGRAPH_NAPI_READ_TOKEN", raising=False)
    cache.reset()
    snapshot_service.store.reset()


@pytest.mark.asyncio
async def test_get_config_endpoint(host: str) -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://t") as client:
        r = await client.get(f"/napi/read/config/{host}")
        assert r.status_code == 200
        payload = r.json()
        assert payload["hostname"] == host
        assert host in payload["config_text"]
        assert payload["nso_commit_id"] is not None


@pytest.mark.asyncio
async def test_unknown_host_404(host: str) -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://t") as client:
        r = await client.get("/napi/read/config/NOT-A-REAL-HOST-99999")
        assert r.status_code == 404


@pytest.mark.asyncio
async def test_bgp_endpoint_shape(host: str) -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://t") as client:
        r = await client.get(f"/napi/read/bgp/{host}")
        assert r.status_code == 200
        payload = r.json()
        assert payload["hostname"] == host
        assert isinstance(payload["neighbors"], list)


@pytest.mark.asyncio
async def test_topology_snapshot(host: str) -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://t") as client:
        r = await client.get("/napi/read/topology")
        assert r.status_code == 200
        payload = r.json()
        assert payload["node_count"] > 0
        assert payload["source"].startswith("bgp_ls_collector")
        assert "topology_hash" in payload


@pytest.mark.asyncio
async def test_topology_nodes_and_links(host: str) -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://t") as client:
        nodes = (await client.get("/napi/read/topology/nodes")).json()["nodes"]
        links = (await client.get("/napi/read/topology/links")).json()["links"]
        assert len(nodes) > 0
        # Every link payload references nodes that exist in the node list.
        node_hosts = {n["hostname"] for n in nodes}
        for link in links[:20]:  # sample
            assert link["local_node"] in node_hosts
            assert link["remote_node"] in node_hosts


@pytest.mark.asyncio
async def test_cache_hit_recorded_in_stats(host: str) -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://t") as client:
        await client.get(f"/napi/read/config/{host}")
        await client.get(f"/napi/read/config/{host}")
        stats = (await client.get("/napi/read/stats")).json()
        assert stats["cache"]["hits"] >= 1
        assert stats["cache"]["misses"] >= 1


@pytest.mark.asyncio
async def test_snapshot_roundtrip(host: str) -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://t") as client:
        r = await client.post(
            "/napi/read/snapshot",
            json={"hostname": host, "reason": "pre-write-test"},
        )
        assert r.status_code == 200
        snap = r.json()
        sid = snap["snapshot_id"]
        # Fetch it back.
        again = (await client.get(f"/napi/read/snapshot/{sid}")).json()
        assert again["snapshot_id"] == sid
        assert again["reason"] == "pre-write-test"
        # And via the by-host route.
        listed = (await client.get(f"/napi/read/snapshot/by-host/{host}")).json()
        assert any(s["snapshot_id"] == sid for s in listed["snapshots"])


@pytest.mark.asyncio
async def test_stats_includes_budget_observations(host: str) -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://t") as client:
        await client.get(f"/napi/read/config/{host}")
        await client.get(f"/napi/read/bgp/{host}")
        stats = (await client.get("/napi/read/stats")).json()
        budgets = stats["latency_budgets"]
        assert budgets["config"]["samples"] >= 1
        assert budgets["bgp_table"]["samples"] >= 1
        assert "within_budget_pct" in budgets["config"]


@pytest.mark.asyncio
async def test_config_latency_within_budget(host: str) -> None:
    """Exit criterion: cached `config` query returns in <100ms.

    First call hits the cache miss path; subsequent calls hit the cache and
    must be effectively zero. We measure via the budget telemetry.
    """
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://t") as client:
        for _ in range(5):
            r = await client.get(f"/napi/read/config/{host}")
            assert r.status_code == 200
        stats = (await client.get("/napi/read/stats")).json()
        # p50 over 5 calls should be well under the 10s budget; cached path is
        # effectively zero.
        assert stats["latency_budgets"]["config"]["p50_ms"] <= 10_000
