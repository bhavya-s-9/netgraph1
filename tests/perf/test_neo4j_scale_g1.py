"""Iter 14 G1 — Neo4j scale benchmark.

Builds a synthetic 10K-node Neo4j fixture, then asserts
`alternate_paths` p95 latency stays under 200 ms across a sample of
random src/dst pairs. Runs against the user's local Neo4j instance —
NOT in the fast lane; tagged `perf` and skipped when Neo4j is
unreachable.

Run with:
    pytest tests/perf/test_neo4j_scale_g1.py -m perf -q
"""

from __future__ import annotations

import asyncio
import random
import time

import pytest

from src.common.config import settings
from src.twin.store import get_store

# Scale fixture parameters per Iter 14 G1 spec.
FIXTURE_NODES: int = 10_000
FIXTURE_EDGES_PER_NODE: int = 3        # ≈ 30K undirected edges
FIXTURE_TENANT_ID: str = "00000000-0000-0000-0000-00000000fix1"
SAMPLE_PAIRS: int = 50                 # path queries to time
P95_BUDGET_SEC: float = 0.200          # 200 ms SLO


pytestmark = pytest.mark.perf


async def _neo4j_reachable() -> bool:
    health = await get_store().health()
    return health.reachable


async def _build_fixture(driver) -> None:
    """Idempotent — wipes the fixture tenant + writes a fresh fleet."""
    async with driver.session(database=settings.neo4j_database) as session:
        # Clean prior fixture by tenant — leave non-fixture data alone.
        await session.run(
            "MATCH (n {tenant_id: $t}) DETACH DELETE n",
            t=FIXTURE_TENANT_ID,
        )
        # Devices in batches of 1000.
        for batch_start in range(0, FIXTURE_NODES, 1000):
            rows = [
                {
                    "hostname": f"PERF-{batch_start + i:05d}",
                    "site": f"PERF-SITE-{(batch_start + i) % 50:02d}",
                    "region": f"R{(batch_start + i) % 5}",
                    "role": "P",
                    "oper_status": "UP",
                    "admin_status": "UP",
                    "tenant_id": FIXTURE_TENANT_ID,
                }
                for i in range(min(1000, FIXTURE_NODES - batch_start))
            ]
            await session.run(
                """
                UNWIND $rows AS row
                CREATE (d:Device)
                SET d += row
                """,
                rows=rows,
            )
        # Edges: each node connects to K random other nodes.
        rng = random.Random(1337)
        edge_rows: list[dict] = []
        for i in range(FIXTURE_NODES):
            for _ in range(FIXTURE_EDGES_PER_NODE):
                j = rng.randrange(FIXTURE_NODES)
                if j == i:
                    continue
                a = f"PERF-{i:05d}"
                b = f"PERF-{j:05d}"
                a, b = (a, b) if a < b else (b, a)
                edge_rows.append({
                    "a": a, "b": b,
                    "link_type": "backbone",
                    "bandwidth_gbps": 100.0,
                    "isis_metric": rng.randint(10, 500),
                    "local_interface": f"ge-0/0/{rng.randint(0, 7)}",
                    "remote_interface": f"ge-0/0/{rng.randint(0, 7)}",
                    "oper_status": "UP",
                    "tenant_id": FIXTURE_TENANT_ID,
                })
            if len(edge_rows) >= 5000:
                await session.run(
                    """
                    UNWIND $rows AS row
                    MATCH (a:Device {hostname: row.a, tenant_id: $t})
                    MATCH (b:Device {hostname: row.b, tenant_id: $t})
                    MERGE (a)-[r:CONNECTED_TO {
                        link_type: row.link_type,
                        local_interface: row.local_interface,
                        remote_interface: row.remote_interface
                    }]->(b)
                    SET r.bandwidth_gbps = row.bandwidth_gbps,
                        r.isis_metric = row.isis_metric,
                        r.oper_status = row.oper_status,
                        r.tenant_id = row.tenant_id
                    """,
                    rows=edge_rows, t=FIXTURE_TENANT_ID,
                )
                edge_rows = []
        if edge_rows:
            await session.run(
                """
                UNWIND $rows AS row
                MATCH (a:Device {hostname: row.a, tenant_id: $t})
                MATCH (b:Device {hostname: row.b, tenant_id: $t})
                MERGE (a)-[r:CONNECTED_TO {
                    link_type: row.link_type,
                    local_interface: row.local_interface,
                    remote_interface: row.remote_interface
                }]->(b)
                SET r.bandwidth_gbps = row.bandwidth_gbps,
                    r.isis_metric = row.isis_metric,
                    r.oper_status = row.oper_status,
                    r.tenant_id = row.tenant_id
                """,
                rows=edge_rows, t=FIXTURE_TENANT_ID,
            )


@pytest.fixture(scope="module")
async def scale_fixture() -> str:
    """Build (or reuse) the 10K-node fixture; skip the test module
    cleanly when Neo4j isn't reachable."""
    if not await _neo4j_reachable():
        pytest.skip("Neo4j unreachable; skipping perf benchmark")
    store = get_store()
    await store.connect()
    async with store.driver.session(database=settings.neo4j_database) as s:  # type: ignore[attr-defined]
        count_row = await (await s.run(
            "MATCH (d:Device {tenant_id: $t}) RETURN count(d) AS n",
            t=FIXTURE_TENANT_ID,
        )).single()
        existing = int(count_row["n"]) if count_row else 0
    if existing < FIXTURE_NODES:
        # Cold build — slow (one-time per test session).
        assert store.driver is not None  # type: ignore[attr-defined]
        await _build_fixture(store.driver)  # type: ignore[attr-defined]
    return FIXTURE_TENANT_ID


@pytest.mark.perf
async def test_alternate_paths_p95_under_200ms(
    scale_fixture: str,
) -> None:
    """G1 SLO: p95 `alternate_paths` < 200 ms on a 10K-node fleet."""
    store = get_store()
    rng = random.Random(42)
    pairs = [
        (
            f"PERF-{rng.randrange(FIXTURE_NODES):05d}",
            f"PERF-{rng.randrange(FIXTURE_NODES):05d}",
        )
        for _ in range(SAMPLE_PAIRS)
    ]
    durations: list[float] = []
    for src, dst in pairs:
        if src == dst:
            continue
        start = time.perf_counter()
        await store.alternate_paths(
            src, dst, k=3, tenant_id=scale_fixture,
        )
        durations.append(time.perf_counter() - start)
    durations.sort()
    assert durations, "no measurements taken"
    p95_idx = int(len(durations) * 0.95) - 1
    p95 = durations[max(0, p95_idx)]
    p99_idx = int(len(durations) * 0.99) - 1
    p99 = durations[max(0, p99_idx)]
    print(
        f"\nalternate_paths over {len(durations)} samples: "
        f"p50={durations[len(durations)//2]*1000:.1f}ms "
        f"p95={p95*1000:.1f}ms p99={p99*1000:.1f}ms"
    )
    assert p95 < P95_BUDGET_SEC, (
        f"p95 {p95*1000:.1f}ms exceeds G1 budget {P95_BUDGET_SEC*1000:.0f}ms"
    )


@pytest.mark.perf
async def test_list_all_links_scales(scale_fixture: str) -> None:
    """The aggregate links endpoint should walk a ~30K-edge fleet in
    < 2s — the Map tab depends on it for first-paint."""
    store = get_store()
    start = time.perf_counter()
    items = await store.list_all_links(limit=50_000, tenant_id=scale_fixture)
    duration = time.perf_counter() - start
    print(f"\nlist_all_links({len(items)} edges) took {duration*1000:.0f}ms")
    assert duration < 2.0, (
        f"list_all_links took {duration:.2f}s; > 2s breaks UI responsiveness"
    )
    assert len(items) > 5_000, "expected the fixture's edge set"
