"""Iter 11 endpoint shape tests.

Asserts response shape for each C1..C10 route. Algorithm calls are
monkey-patched to deterministic fixtures so tests pass without live
Neo4j / Postgres and without touching the Iter 10 implementation.

Per the Iter 11 brief: tests assert **shape**, not values. Stubs return
shape-valid fixtures so tests pass against both the in-tree algorithm
modules AND any future Iter 10 algorithm refresh.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from src.twin.algorithms.types import (
    Path,
    RerouteFeasibility,
    RoadmapEntry,
    Segment,
    SellableBwVerdict,
    ServiceClassImpact,
    SlaBreachReport,
)

AUTH_HEADERS = {
    "X-Inter-Service-Key": "local-dev-shared-key",
    "X-Tenant-Id": "00000000-0000-0000-0000-000000000001",
}


def _make_path() -> Path:
    segs = (
        Segment(
            a="A", b="B", link_type="backbone", bandwidth_gbps=100.0,
            isis_metric=10, latency_ms=1.2, utilization_pct=20.0,
            reliability_3m_pct=99.95,
        ),
        Segment(
            a="B", b="C", link_type="backbone", bandwidth_gbps=40.0,
            isis_metric=10, latency_ms=1.5, utilization_pct=85.0,
            reliability_3m_pct=99.5,
        ),
    )
    return Path(nodes=("A", "B", "C"), segments=segs, routing_mode="isis")


def _make_verdict() -> SellableBwVerdict:
    return SellableBwVerdict(
        src="A", dst="C", sellable_gbps=10.0, redundancy="k=2",
        paths=(_make_path(),),
        bottleneck_link=("B", "C"),
        overlap_warning=(
            "Paths share bottleneck edge B↔C at 10 Gbps."
        ),
        explanation="Demo correctness case.",
        min_reliability_pct=None,
    )


def _make_roadmap_entries() -> list[RoadmapEntry]:
    return [
        RoadmapEntry(
            a="A", b="B", reason="high_utilization", priority=1,
            current_bandwidth_gbps=10.0, target_bandwidth_gbps=100.0,
            utilization_pct=92.0, reliability_3m_pct=99.9, region="EU",
        ),
    ]


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    # Stub algorithm calls so endpoints return without Neo4j.
    async def fake_yens(*_a: Any, **_kw: Any) -> list[Path]:
        return [_make_path()]

    async def fake_sellable(*_a: Any, **_kw: Any) -> SellableBwVerdict:
        return _make_verdict()

    async def fake_roadmap(*_a: Any, **_kw: Any) -> list[RoadmapEntry]:
        return _make_roadmap_entries()

    async def fake_reroute(
        _failed: list[tuple[str, str]], services: list[str], **_kw: Any
    ) -> dict[str, RerouteFeasibility]:
        return {
            sid: RerouteFeasibility(
                feasible=True, alt_paths=(_make_path(),),
                capacity_ok=True, latency_ok=True, reliability_ok=True,
                reasons=(),
            )
            for sid in services
        }

    async def fake_sla(service_id: str, _after: Any, **_kw: Any) -> SlaBreachReport:
        return SlaBreachReport(
            service_id=service_id, breach=False,
            target_avail_pct=99.9, projected_avail_pct=99.95,
            target_latency_ms=20.0, projected_latency_ms=12.0,
            breached_dimensions=(),
        )

    def fake_impact_for(svc_class: str) -> ServiceClassImpact:
        return ServiceClassImpact(
            service_class=svc_class,
            breach_threshold_latency_ms=20.0,
            breach_threshold_loss_pct=0.5,
            tolerates_failover=True,
            failover_budget_seconds=0.05,
            rationale="test stub",
        )

    # Wire the stubs into both the algorithms package and per-route imports.
    monkeypatch.setattr(
        "src.twin.routes.iter11_paths.yens_k_shortest", fake_yens,
    )
    monkeypatch.setattr(
        "src.twin.routes.iter11_sellable_bw.sellable_bandwidth", fake_sellable,
    )
    monkeypatch.setattr(
        "src.twin.routes.iter11_what_if.yens_k_shortest", fake_yens,
    )
    monkeypatch.setattr(
        "src.twin.routes.iter11_what_if.reroute_feasibility", fake_reroute,
    )
    monkeypatch.setattr(
        "src.twin.routes.iter11_what_if.sla_breach_check", fake_sla,
    )
    monkeypatch.setattr(
        "src.twin.routes.iter11_what_if.impact_for", fake_impact_for,
    )
    monkeypatch.setattr(
        "src.twin.routes.iter11_what_if.sellable_bandwidth", fake_sellable,
    )
    monkeypatch.setattr(
        "src.twin.routes.iter11_roadmap.upgrade_roadmap", fake_roadmap,
    )
    monkeypatch.setattr(
        "src.twin.routes.iter11_services.sla_breach_check", fake_sla,
    )
    monkeypatch.setattr(
        "src.twin.routes.iter11_services.impact_for", fake_impact_for,
    )

    # Stub the algorithm graph_loader.load_graph used by the reliability route.
    import networkx as nx
    g = nx.Graph()
    g.add_node("A", region="EU"); g.add_node("B", region="EU")
    g.add_edge(
        "A", "B",
        link_type="backbone", bandwidth_gbps=100.0,
        utilization_pct=20.0, reliability_3m_pct=99.95,
        oper_status="UP", flex_algo_id=128, sr_policy_id=None,
        latency_ms=1.2, isis_metric=10,
    )

    async def fake_load_graph(**_kw: Any) -> nx.Graph:
        return g

    monkeypatch.setattr(
        "src.twin.routes.iter11_reliability.load_graph", fake_load_graph,
    )

    # Stub the what-if engine — both /what-if/degradation (C4) and
    # /what-if/narrate (C10) call into it; the engine's _load() pulls every
    # device + link from Neo4j which would force the test to need a live
    # database.
    from src.twin.whatif.engine import ImpactReport

    class _FakeEngine:
        async def evaluate(self, mutations: list[Any]) -> ImpactReport:
            report = ImpactReport(
                mutations=[m.model_dump(exclude_none=True) for m in mutations],
            )
            report.summary = {
                "devices_down": 0,
                "broken_paths": 0,
                "rerouted_paths": 0,
                "capacity_warnings": 0,
            }
            return report

    def _get_engine() -> _FakeEngine:
        return _FakeEngine()

    monkeypatch.setattr(
        "src.twin.routes.iter11_what_if.get_engine", _get_engine,
    )
    monkeypatch.setattr(
        "src.twin.routes.iter11_narrate.get_engine", _get_engine,
    )

    # Stub the Postgres helper used by C5/C8/C9 with a tiny in-memory fake.
    class _FakePg:
        async def list_services(self, **_kw: Any) -> list[dict[str, Any]]:
            return [
                {"id": "svc-1", "customer_id": "c-1", "service_class": "CDN",
                 "primary_path": ["A", "B"], "service_path": ["A:eth0", "B:eth0"],
                 "sla_target_avail": 99.9, "sla_target_latency_ms": 20.0,
                 "bandwidth_gbps": 5.0,
                 "ingress_device": "A", "egress_device": "B",
                 "service_type": "L3VPN", "backup_path": []},
            ]

        async def get_service(self, sid: str) -> dict[str, Any] | None:
            if sid != "svc-1":
                return None
            return (await self.list_services())[0]

        async def get_customer(self, cid: str) -> dict[str, Any] | None:
            if cid != "c-1":
                return None
            return {
                "id": "c-1", "name": "Acme", "sla_tier": "gold",
                "contract_monthly_eur": 50000.0,
            }

    fake = _FakePg()

    def _get_pg() -> _FakePg:
        return fake

    monkeypatch.setattr(
        "src.twin.routes.iter11_what_if.get_pg", _get_pg,
    )
    monkeypatch.setattr(
        "src.twin.routes.iter11_services.get_pg", _get_pg,
    )

    from src.twin.main import app
    return TestClient(app, headers=AUTH_HEADERS)


# ---- C1 ---------------------------------------------------------------


@pytest.mark.fast
def test_c1_paths_endpoint(client: TestClient) -> None:
    resp = client.get("/twin/paths", params={"src": "A", "dst": "C", "k": 3})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["src"] == "A"
    assert body["dst"] == "C"
    assert body["k"] == 3
    assert body["count"] == 1
    p = body["paths"][0]
    assert "nodes" in p
    assert "bottleneck_bw_gbps" in p
    assert "segments" in p


@pytest.mark.fast
def test_c1_rejects_self_loop(client: TestClient) -> None:
    resp = client.get("/twin/paths", params={"src": "A", "dst": "A"})
    assert resp.status_code == 400


# ---- C2 ---------------------------------------------------------------


@pytest.mark.fast
def test_c2_sellable_bandwidth(client: TestClient) -> None:
    resp = client.post(
        "/twin/sellable-bandwidth",
        json={"src": "A", "dst": "C", "redundancy": "k=2"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["src"] == "A"
    assert body["dst"] == "C"
    assert "sellable_gbps" in body
    assert "bottleneck_link" in body
    assert "overlap_warning" in body
    assert "explanation" in body


@pytest.mark.fast
def test_c2_rejects_bad_redundancy(client: TestClient) -> None:
    resp = client.post(
        "/twin/sellable-bandwidth",
        json={"src": "A", "dst": "C", "redundancy": "weird"},
    )
    assert resp.status_code == 400


# ---- C3 ---------------------------------------------------------------


@pytest.mark.fast
def test_c3_what_if_service(client: TestClient) -> None:
    resp = client.post(
        "/twin/what-if/service",
        json={"src": "A", "dst": "C", "bandwidth_gbps": 10.0, "service_class": "CDN"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert "path_selection" in body
    assert "per_path_bottlenecks" in body
    assert "customer_impact" in body
    assert "final_verdict" in body
    assert "headline" in body["final_verdict"]


# ---- C4 ---------------------------------------------------------------


@pytest.mark.fast
def test_c4_degradation_endpoint(client: TestClient) -> None:
    resp = client.post(
        "/twin/what-if/degradation",
        json={"links": [], "degradation_pct": 10.0, "mode": "isis"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert "applied_factor" in body
    assert body["mutation_count"] == 0
    assert body["impact"] is None


# ---- C5 ---------------------------------------------------------------


@pytest.mark.fast
def test_c5_customer_impact_bundle(client: TestClient) -> None:
    resp = client.post(
        "/twin/what-if/customer-impact",
        json={"scenario": "worst_case", "services": ["svc-1"]},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["service_count"] == 1
    row = body["rows"][0]
    assert row["service_id"] == "svc-1"
    assert "sla_breach" in row
    assert "reroute" in row
    assert "impact_severity" in row


# ---- C6 ---------------------------------------------------------------


@pytest.mark.fast
def test_c6_upgrade_roadmap(client: TestClient) -> None:
    resp = client.get("/twin/upgrade-roadmap", params={"top_n": 5})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["top_n"] == 5
    assert body["count"] == 1
    entry = body["items"][0]
    assert entry["priority"] == 1
    assert "reason" in entry
    assert "current_bandwidth_gbps" in entry


# ---- C7 ---------------------------------------------------------------


@pytest.mark.fast
def test_c7_reliability(client: TestClient) -> None:
    resp = client.get("/twin/reliability/A~B")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["link"] == {"a": "A", "b": "B"}
    assert "reliability_3m_pct" in body
    assert "downtime_min_180d_est" in body


@pytest.mark.fast
def test_c7_unknown_link_404(client: TestClient) -> None:
    resp = client.get("/twin/reliability/Z~Y")
    assert resp.status_code == 404


# ---- C8 ---------------------------------------------------------------


@pytest.mark.fast
def test_c8_service_path(client: TestClient) -> None:
    resp = client.get("/twin/services/svc-1/path")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["service_id"] == "svc-1"
    assert body["primary_path_devices"] == ["A", "B"]
    assert body["service_path_interfaces"] == ["A:eth0", "B:eth0"]


@pytest.mark.fast
def test_c8_unknown_service(client: TestClient) -> None:
    resp = client.get("/twin/services/nope/path")
    assert resp.status_code == 404


# ---- C9 ---------------------------------------------------------------


@pytest.mark.fast
def test_c9_customer_impact_row(client: TestClient) -> None:
    resp = client.get("/twin/customer-impact/svc-1", params={"scenario": "worst"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["service_id"] == "svc-1"
    assert body["customer"]["name"] == "Acme"
    assert body["impact_severity"] in {"OK", "WARN", "CRITICAL"}


# ---- C10 --------------------------------------------------------------


@pytest.mark.fast
def test_c10_narrate_skeleton(client: TestClient) -> None:
    # Use a link_metric_change since service_provisioning would need live Neo4j.
    resp = client.post(
        "/twin/what-if/narrate",
        json={
            "mutations": [
                {"kind": "link_metric_change", "link_a": "A", "link_b": "B", "metric": 99},
            ]
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["mutations_count"] == 1
    assert body["narration_source"] == "iter11_skeleton"
    md = body["markdown_response"]
    # D7 gate — Final Verdict must be present.
    assert "## Final Verdict" in md
    assert "### Key Observations" in md or "## Key Observations" in md or "Key Observations" in md
