"""Solver FastAPI E2E — each public endpoint returns result + proof."""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from src.solver.graph import topology
from src.solver.main import app


def _pick_two_pe_devices() -> tuple[str, str] | None:
    view = topology()
    pe = [
        n for n, d in view.graph.nodes(data=True) if d.get("role") == "PE_VPN"
    ]
    if len(pe) < 2:
        return None
    return pe[0], pe[1]


@pytest.mark.asyncio
async def test_paths_endpoint_returns_proof() -> None:
    pair = _pick_two_pe_devices()
    if pair is None:
        pytest.skip("not enough PE_VPN devices")
    src, dst = pair
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://t") as client:
        r = await client.get(f"/solver/paths?src={src}&dst={dst}&k=3")
        assert r.status_code == 200
        body = r.json()
        assert "result" in body and "proof" in body
        assert body["proof"]["function"] == "solve_paths"
        assert body["proof"]["topology_hash"]
        assert "latency_ms" in body["proof"]["metrics"]


@pytest.mark.asyncio
async def test_diverse_pairs_endpoint() -> None:
    pair = _pick_two_pe_devices()
    if pair is None:
        pytest.skip("not enough PE_VPN devices")
    src, dst = pair
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://t") as client:
        r = await client.get(f"/solver/diverse-pairs?src={src}&dst={dst}&mode=srlg")
        assert r.status_code == 200
        body = r.json()
        assert body["proof"]["function"] == "solve_disjoint_pairs"


@pytest.mark.asyncio
async def test_flow_endpoint() -> None:
    pair = _pick_two_pe_devices()
    if pair is None:
        pytest.skip("not enough PE_VPN devices")
    src, dst = pair
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://t") as client:
        r = await client.get(f"/solver/flow?src={src}&dst={dst}")
        assert r.status_code == 200
        body = r.json()
        assert body["result"]["max_flow_gbps"] >= 0


@pytest.mark.asyncio
async def test_impact_endpoint() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://t") as client:
        r = await client.post(
            "/solver/impact",
            json={"service_class": "real_time", "latency_ms": 18},
        )
        assert r.status_code == 200
        body = r.json()
        assert body["severity"] in ("MEDIUM", "HIGH", "BREACH")


@pytest.mark.asyncio
async def test_sla_burn_endpoint() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://t") as client:
        r = await client.post(
            "/solver/sla-burn",
            json={"tier": "enterprise", "outages_this_month": []},
        )
        assert r.status_code == 200
        assert r.json()["severity"] == "OK"


@pytest.mark.asyncio
async def test_stats_endpoint() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://t") as client:
        r = await client.get("/solver/stats")
        assert r.status_code == 200
        body = r.json()
        assert body["devices"] > 0


@pytest.mark.asyncio
async def test_subgraph_stats_endpoint() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://t") as client:
        r = await client.post(
            "/solver/subgraph-stats",
            json={"link_role_in": ["data_plane"], "min_capacity_gbps": 10},
        )
        assert r.status_code == 200
        body = r.json()
        assert body["edges"] >= 0


@pytest.mark.asyncio
async def test_bgp_best_path_endpoint() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://t") as client:
        r = await client.post(
            "/solver/bgp-best-path",
            json={
                "routes": [
                    {"prefix": "10/8", "next_hop": "a", "local_pref": 100,
                     "as_path_length": 2, "med": 0, "igp_cost": 10, "router_id": "9.9"},
                    {"prefix": "10/8", "next_hop": "b", "local_pref": 200,
                     "as_path_length": 2, "med": 0, "igp_cost": 10, "router_id": "1.1"},
                ]
            },
        )
        assert r.status_code == 200
        body = r.json()
        assert body["winner"]["next_hop"] == "b"
