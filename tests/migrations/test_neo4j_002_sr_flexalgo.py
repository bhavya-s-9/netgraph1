"""Verify migration 002 (SR/FlexAlgo + latency) is applied and the new
schema is queryable.

Idempotency check: migration runner records every applied version in the
`:_Migration` node. We assert version 2 is recorded, the four new
:CONNECTED_TO indexes exist, the :SR_POLICY constraint exists, and the
schema accepts an SR_POLICY node + HAS_SEGMENT relationship + the new
edge properties.

Tests are non-destructive: any node/edge created is removed in the
`finally` block.
"""

from __future__ import annotations

import pytest

from src.twin.store import get_store

MIGRATION_VERSION = 2


@pytest.mark.fast
async def test_migration_002_recorded(neo4j_available: bool) -> None:
    """Migration runner must have recorded version 2."""
    store = get_store()
    async with store.session() as session:
        result = await session.run(
            "MATCH (m:_Migration {version: $v}) RETURN m.file AS file",
            v=MIGRATION_VERSION,
        )
        record = await result.single()
    assert record is not None, (
        f"migration {MIGRATION_VERSION} not recorded. "
        f"Run `python migrations/neo4j/apply.py` to apply pending migrations."
    )
    assert "sr_flexalgo" in record["file"]


@pytest.mark.fast
async def test_sr_policy_constraint_exists(neo4j_available: bool) -> None:
    """SR_POLICY.id uniqueness constraint must be live."""
    store = get_store()
    async with store.session() as session:
        result = await session.run("SHOW CONSTRAINTS")
        names = [r["name"] async for r in result]
    assert "sr_policy_id" in names


@pytest.mark.fast
async def test_new_connected_to_indexes_exist(neo4j_available: bool) -> None:
    """Four new :CONNECTED_TO indexes (latency, sr_policy, flex_algo,
    provisioning) must be live."""
    store = get_store()
    async with store.session() as session:
        result = await session.run("SHOW INDEXES")
        names = [r["name"] async for r in result]
    for expected in (
        "connected_latency",
        "connected_sr_policy",
        "connected_flex_algo",
        "connected_provisioning",
        "sr_policy_tenant",
        "sr_policy_endpoint",
        "sr_policy_headend",
        "sr_policy_color",
        "sr_segment_order",
    ):
        assert expected in names, f"index `{expected}` missing"


@pytest.mark.fast
async def test_sr_policy_node_and_segments_writable(
    neo4j_available: bool,
) -> None:
    """Create an SR_POLICY with three HAS_SEGMENT rels, read back, clean up."""
    store = get_store()
    policy_id = "_test_sr_policy_002"
    async with store.session() as session:
        try:
            # Create policy + three Devices to act as segments + ordered rels
            await session.run(
                """
                CREATE (p:SR_POLICY {
                  id: $pid, name: 'test-policy', type: 'sr-mpls',
                  color: 100, endpoint: '_t002_d3', headend: '_t002_d1',
                  binding_sid: 9001, tenant_id: 'test', created_at: datetime()
                })
                CREATE (d1:Device {hostname: '_t002_d1', tenant_id: 'test'})
                CREATE (d2:Device {hostname: '_t002_d2', tenant_id: 'test'})
                CREATE (d3:Device {hostname: '_t002_d3', tenant_id: 'test'})
                CREATE (p)-[:HAS_SEGMENT {segment_index: 0, sid: 16001}]->(d1)
                CREATE (p)-[:HAS_SEGMENT {segment_index: 1, sid: 16002}]->(d2)
                CREATE (p)-[:HAS_SEGMENT {segment_index: 2, sid: 16003}]->(d3)
                """,
                pid=policy_id,
            )

            result = await session.run(
                """
                MATCH (p:SR_POLICY {id: $pid})-[r:HAS_SEGMENT]->(d:Device)
                RETURN d.hostname AS host, r.segment_index AS idx, r.sid AS sid
                ORDER BY r.segment_index
                """,
                pid=policy_id,
            )
            rows = [(r["host"], r["idx"], r["sid"]) async for r in result]
            assert rows == [
                ("_t002_d1", 0, 16001),
                ("_t002_d2", 1, 16002),
                ("_t002_d3", 2, 16003),
            ]
        finally:
            await session.run(
                """
                MATCH (p:SR_POLICY {id: $pid})
                DETACH DELETE p
                """,
                pid=policy_id,
            )
            await session.run(
                """
                MATCH (d:Device)
                WHERE d.hostname STARTS WITH '_t002_d'
                DETACH DELETE d
                """
            )


@pytest.mark.fast
async def test_connected_to_accepts_new_edge_properties(
    neo4j_available: bool,
) -> None:
    """A :CONNECTED_TO can carry latency_ms, sr_policy_id, flex_algo_id,
    provisioning_class. Read back, clean up."""
    store = get_store()
    async with store.session() as session:
        try:
            await session.run(
                """
                CREATE (a:Device {hostname: '_t002_edge_a', tenant_id: 'test'})
                CREATE (b:Device {hostname: '_t002_edge_b', tenant_id: 'test'})
                CREATE (a)-[:CONNECTED_TO {
                  link_type: 'backbone',
                  bandwidth_gbps: 100.0,
                  utilization_pct: 30.0,
                  latency_ms: 4.7,
                  sr_policy_id: 'policy-X',
                  flex_algo_id: 129,
                  provisioning_class: 'healthy'
                }]->(b)
                """
            )
            result = await session.run(
                """
                MATCH (:Device {hostname: '_t002_edge_a'})
                       -[r:CONNECTED_TO]->
                      (:Device {hostname: '_t002_edge_b'})
                RETURN r.latency_ms AS lat, r.sr_policy_id AS sr,
                       r.flex_algo_id AS fa, r.provisioning_class AS pc
                """
            )
            row = await result.single()
            assert row is not None
            assert row["lat"] == 4.7
            assert row["sr"] == "policy-X"
            assert row["fa"] == 129
            assert row["pc"] == "healthy"
        finally:
            await session.run(
                """
                MATCH (d:Device)
                WHERE d.hostname STARTS WITH '_t002_edge_'
                DETACH DELETE d
                """
            )
