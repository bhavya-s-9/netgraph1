"""Smoke tests for the new HTTP routes + DB clients + bootstrap pipeline."""

from __future__ import annotations

from fastapi.testclient import TestClient

from src.sim.bss.generator import generate as generate_bss
from src.sim.topology.builder import generate as generate_topology
from src.splunk_adapter.main import app as splunk_app
from src.twin.store.link_view import view_all
from src.twin.store.neo4j_client import client as neo4j_client, reset_client as reset_neo
from src.twin.store.postgres_client import client as pg_client, reset_client as reset_pg
from src.twin.store.service_path import resolve_all_service_paths


def _load_world(seed: int = 42) -> None:
    reset_neo()
    reset_pg()
    topology = generate_topology(seed=seed)
    customers, services = generate_bss(seed=seed)
    services = resolve_all_service_paths(topology, services)
    neo4j_client().load_topology(topology)
    pg_client().upsert_customers(customers)
    pg_client().upsert_services(services)


# ── Postgres client ──

def test_pg_upsert_and_get_customer() -> None:
    _load_world(seed=42)
    auralis = pg_client().get_customer("cust-001")
    assert auralis is not None
    assert auralis.name == "Auralis Bank"


def test_pg_services_for_customer() -> None:
    _load_world(seed=42)
    svcs = pg_client().list_services_for_customer("cust-001")
    assert len(svcs) >= 1


def test_pg_services_have_path_after_resolve() -> None:
    _load_world(seed=42)
    svcs = pg_client().list_services_for_customer("cust-001")
    with_path = [s for s in svcs if s.service_path]
    assert len(with_path) >= 1


# ── Neo4j client ──

def test_neo_load_topology() -> None:
    _load_world(seed=42)
    devs = neo4j_client().list_devices(role="P")
    assert len(devs) > 0


def test_neo_shortest_path_runs() -> None:
    _load_world(seed=42)
    par = neo4j_client().list_devices(role="P", site_id="PAR")
    lon = neo4j_client().list_devices(role="P", site_id="LON")
    if par and lon:
        path = neo4j_client().shortest_path(par[0].hostname, lon[0].hostname)
        assert isinstance(path, list)


def test_neo_k_shortest_paths() -> None:
    _load_world(seed=42)
    par = neo4j_client().list_devices(role="P", site_id="PAR")
    fra = neo4j_client().list_devices(role="P", site_id="FRA")
    if par and fra:
        paths = neo4j_client().k_shortest_paths(par[0].hostname, fra[0].hostname, k=3)
        assert isinstance(paths, list)


# ── Link view ──

def test_link_views_have_reliability_and_class() -> None:
    _load_world(seed=42)
    views = neo4j_client().list_link_views()
    assert len(views) > 0
    sample = views[0]
    assert 99.0 <= sample.reliability_3m_pct <= 100.0
    assert sample.provisioning_class in {"bottleneck", "healthy", "over_provisioned"}


# ── Splunk Adapter ──

def test_splunk_alert_round_trip() -> None:
    client = TestClient(splunk_app)
    client.post("/splunk/reset")
    payload = {
        "time": 1700000000,
        "host": "PAR-P-01",
        "source": "PAR-P-01",
        "sourcetype": "cisco:iosxr:syslog",
        "index": "network",
        "event": {
            "code": "ADJCHANGE_DETAIL",
            "facility": "ROUTING-BGP",
            "severity": "warning",
            "message": "neighbor 10.0.0.1 Down",
            "interface": "TenGigE0/0/0/1",
        },
    }
    r = client.post("/splunk/alert", json=payload)
    assert r.status_code == 200
    body = r.json()
    assert body["accepted"] is True
    # Recent should now contain the event.
    r2 = client.get("/splunk/recent")
    assert r2.status_code == 200
    assert len(r2.json()) >= 1
    # Stats endpoint.
    r3 = client.get("/splunk/stats")
    assert r3.json()["total_received"] >= 1


def test_splunk_dedup_window() -> None:
    client = TestClient(splunk_app)
    client.post("/splunk/reset")
    payload = {
        "time": 1700000000,
        "host": "PAR-P-02",
        "source": "PAR-P-02",
        "sourcetype": "cisco:iosxr:syslog",
        "index": "network",
        "event": {
            "code": "ADJCHANGE_DETAIL",
            "facility": "ROUTING-BGP",
            "severity": "warning",
            "message": "neighbor 10.0.0.2 Down",
            "interface": "TenGigE0/0/0/2",
        },
    }
    client.post("/splunk/alert", json=payload)
    # Immediate retry should be deduped.
    r = client.post("/splunk/alert", json=payload)
    assert r.json()["accepted"] is False


def test_splunk_invalid_payload_400() -> None:
    client = TestClient(splunk_app)
    r = client.post("/splunk/alert", json={"not_a_hec": True})
    assert r.status_code == 400
