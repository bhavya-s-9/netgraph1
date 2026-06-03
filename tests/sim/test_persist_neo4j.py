"""Neo4j persistence tests for SR Policy + FlexAlgo + per-link latency.

Iter 4 deep-gap A + B (2026-06-01). Verifies that
`src.sim.topology.persist.write_neo4j` ships the new edge properties
(`latency_ms`, `sr_policy_id`, `flex_algo_id`) on every :CONNECTED_TO row
and writes :SR_POLICY nodes plus :HAS_SEGMENT relationships from
`topology.sr_policies`.

The test fakes the neo4j driver: every `tx.run(query, **kwargs)` call is
captured so we can assert on both the Cypher text and the row payload.
That avoids requiring a live Neo4j and keeps the test in the fast lane.
"""

from __future__ import annotations

from typing import Any

import pytest

from src.sim.topology.ip_plan import IpBgpPlan
from src.sim.topology.builder import Topology
from src.sim.topology.models import TopoDevice, TopoLink
from src.sim.topology.sr_overlay import SrPolicy


# ---------------------------------------------------------------------------
# Fake neo4j driver — captures every tx.run() into a flat list of tuples.
# ---------------------------------------------------------------------------


class _RecordingTx:
    def __init__(self, calls: list[tuple[str, dict[str, Any]]]) -> None:
        self._calls = calls

    def run(self, query: str, **kwargs: Any) -> None:
        self._calls.append((query, kwargs))


class _RecordingSession:
    def __init__(self, calls: list[tuple[str, dict[str, Any]]]) -> None:
        self._calls = calls

    def __enter__(self) -> "_RecordingSession":
        return self

    def __exit__(self, *_exc: Any) -> None:
        return None

    def run(self, query: str, **kwargs: Any) -> None:
        self._calls.append((query, kwargs))

    def execute_write(self, fn: Any, *args: Any, **kwargs: Any) -> None:
        tx = _RecordingTx(self._calls)
        fn(tx, *args, **kwargs)


class _RecordingDriver:
    def __init__(self, calls: list[tuple[str, dict[str, Any]]]) -> None:
        self._calls = calls

    def session(self, **_kwargs: Any) -> _RecordingSession:
        return _RecordingSession(self._calls)

    def close(self) -> None:
        return None


class _RecordingGraphDatabase:
    """Stands in for `neo4j.GraphDatabase`."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def driver(self, *_args: Any, **_kwargs: Any) -> _RecordingDriver:
        return _RecordingDriver(self.calls)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
def tiny_topology() -> Topology:
    """Two-device, one-link topology carrying a complete SR overlay row."""
    dev_a = TopoDevice(
        hostname="PAR-P-01",
        site_id="PAR",
        region="EU-WEST",
        vendor="cisco_iosxr",
        role="P",
        os_version="7.10.2",
        tier="1",
        seq_in_site=1,
    )
    dev_b = TopoDevice(
        hostname="LON-P-01",
        site_id="LON",
        region="EU-WEST",
        vendor="nokia_sros",
        role="P",
        os_version="23.10.R1",
        tier="1",
        seq_in_site=1,
    )
    link = TopoLink.make(
        a=dev_a.hostname,
        b=dev_b.hostname,
        link_type="backbone",
        iface_a="HundredGigE0/0/0/0",
        iface_b="1/1/c1/1",
        bandwidth_gbps=100.0,
        isis_metric=500,
        latency_ms=1.79,
        sr_policy_id="srp-PAR-LON-001",
        flex_algo_id=129,
    )
    policy = SrPolicy(
        id="srp-PAR-LON-001",
        name="sr-policy-par-to-lon",
        type="sr-mpls",
        color=101,
        endpoint="PAR-P-01",
        headend="LON-P-01",
        binding_sid=9001,
        segments=(("LON-P-01", 16001), ("PAR-P-01", 16000)),
    )
    return Topology(
        seed=1337,
        profile="lite",
        sites_hash="deadbeef",
        devices=(dev_a, dev_b),
        links=(link,),
        sr_policies=(policy,),
    )


# ---------------------------------------------------------------------------
# Assertions
# ---------------------------------------------------------------------------


def _find_call(
    calls: list[tuple[str, dict[str, Any]]], needle: str
) -> tuple[str, dict[str, Any]]:
    for query, kwargs in calls:
        if needle in query:
            return query, kwargs
    raise AssertionError(f"no query contained {needle!r}; saw {len(calls)} calls")


@pytest.mark.fast
def test_connected_to_sets_sr_fields(
    monkeypatch: pytest.MonkeyPatch, tiny_topology: Topology
) -> None:
    fake = _RecordingGraphDatabase()
    monkeypatch.setattr("src.sim.topology.persist.GraphDatabase", fake)

    from src.sim.topology.persist import write_neo4j

    write_neo4j(tiny_topology, IpBgpPlan.empty())

    query, kwargs = _find_call(fake.calls, "MERGE (a)-[r:CONNECTED_TO")
    assert "r.latency_ms = row.latency_ms" in query
    assert "r.sr_policy_id = row.sr_policy_id" in query
    assert "r.flex_algo_id = row.flex_algo_id" in query

    rows = kwargs["rows"]
    assert len(rows) == 1
    row = rows[0]
    assert row["latency_ms"] == 1.79
    assert row["sr_policy_id"] == "srp-PAR-LON-001"
    assert row["flex_algo_id"] == 129


@pytest.mark.fast
def test_sr_policy_nodes_persisted(
    monkeypatch: pytest.MonkeyPatch, tiny_topology: Topology
) -> None:
    fake = _RecordingGraphDatabase()
    monkeypatch.setattr("src.sim.topology.persist.GraphDatabase", fake)

    from src.sim.topology.persist import write_neo4j

    write_neo4j(tiny_topology, IpBgpPlan.empty())

    query, kwargs = _find_call(fake.calls, "MERGE (p:SR_POLICY")
    assert "p.binding_sid = row.binding_sid" in query
    rows = kwargs["rows"]
    assert len(rows) == 1
    assert rows[0]["id"] == "srp-PAR-LON-001"
    assert rows[0]["binding_sid"] == 9001
    assert rows[0]["color"] == 101
    assert rows[0]["headend"] == "LON-P-01"
    assert rows[0]["endpoint"] == "PAR-P-01"
    assert rows[0]["type"] == "sr-mpls"


@pytest.mark.fast
def test_has_segment_relationships_persisted(
    monkeypatch: pytest.MonkeyPatch, tiny_topology: Topology
) -> None:
    fake = _RecordingGraphDatabase()
    monkeypatch.setattr("src.sim.topology.persist.GraphDatabase", fake)

    from src.sim.topology.persist import write_neo4j

    write_neo4j(tiny_topology, IpBgpPlan.empty())

    query, kwargs = _find_call(fake.calls, "HAS_SEGMENT")
    assert "row.segment_index" in query
    assert "r.sid = row.sid" in query
    rows = kwargs["rows"]
    # Two segments per the SrPolicy fixture.
    assert len(rows) == 2
    assert rows[0]["policy_id"] == "srp-PAR-LON-001"
    assert rows[0]["segment_index"] == 0
    assert rows[0]["hostname"] == "LON-P-01"
    assert rows[0]["sid"] == 16001
    assert rows[1]["segment_index"] == 1
    assert rows[1]["hostname"] == "PAR-P-01"
    assert rows[1]["sid"] == 16000


@pytest.mark.fast
def test_no_sr_writes_when_topology_has_no_policies(
    monkeypatch: pytest.MonkeyPatch, tiny_topology: Topology
) -> None:
    """If `topology.sr_policies` is empty, no SR_POLICY / HAS_SEGMENT
    Cypher is emitted (defensive — older topology hashes may predate the
    overlay)."""
    bare = Topology(
        seed=tiny_topology.seed,
        profile=tiny_topology.profile,
        sites_hash=tiny_topology.sites_hash,
        devices=tiny_topology.devices,
        links=tiny_topology.links,
        sr_policies=(),
    )
    fake = _RecordingGraphDatabase()
    monkeypatch.setattr("src.sim.topology.persist.GraphDatabase", fake)

    from src.sim.topology.persist import write_neo4j

    write_neo4j(bare, IpBgpPlan.empty())

    for query, _ in fake.calls:
        assert "SR_POLICY" not in query
        assert "HAS_SEGMENT" not in query
