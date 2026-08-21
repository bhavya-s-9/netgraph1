"""HTTP integration tests for Twin REST routes."""

from __future__ import annotations

from fastapi.testclient import TestClient

from src.sim.bss.generator import generate as generate_bss
from src.sim.topology.builder import generate as generate_topology
from src.twin.main import app as twin_app
from src.twin.store.neo4j_client import client as neo, reset_client as reset_neo
from src.twin.store.postgres_client import client as pg, reset_client as reset_pg
from src.twin.store.service_path import resolve_all_service_paths


def _seed_state() -> None:
    reset_neo()
    reset_pg()
    topology = generate_topology(seed=42)
    customers, services = generate_bss(seed=42)
    services = resolve_all_service_paths(topology, services)
    neo().load_topology(topology)
    pg().upsert_customers(customers)
    pg().upsert_services(services)


def test_health() -> None:
    client = TestClient(twin_app)
    assert client.get("/health").status_code == 200


def test_list_devices_endpoint() -> None:
    _seed_state()
    client = TestClient(twin_app)
    r = client.get("/twin/topology/devices?role=P")
    assert r.status_code == 200
    devs = r.json()
    assert isinstance(devs, list)
    for d in devs[:5]:
        assert d["role"] == "P"


def test_list_link_views_endpoint() -> None:
    _seed_state()
    client = TestClient(twin_app)
    r = client.get("/twin/topology/link-views")
    assert r.status_code == 200
    items = r.json()
    assert len(items) > 0
    sample = items[0]
    assert "reliability_3m_pct" in sample
    assert "provisioning_class" in sample
    assert "current_utilization_pct" in sample


def test_list_products() -> None:
    client = TestClient(twin_app)
    r = client.get("/twin/catalog/products")
    assert r.status_code == 200
    products = r.json()
    families = {p["family"] for p in products}
    assert "Business Ethernet DIA" in families
    assert "Business VPN" in families


def test_pops_block_returns_per_pop_attrs() -> None:
    client = TestClient(twin_app)
    r = client.get("/twin/catalog/pops")
    assert r.status_code == 200
    pops = r.json()
    par = next((p for p in pops if p["id"] == "PAR"), None)
    assert par is not None
    assert par["tier"] == 1
    assert "business_vpn" in par["products_available"]
    assert any("aws" in z for z in par["cloud_zones_reachable"])


def test_anchor_customer_endpoint() -> None:
    _seed_state()
    client = TestClient(twin_app)
    r = client.get("/twin/customers/cust-001")
    assert r.status_code == 200
    assert r.json()["name"] == "Auralis Bank"


def test_unknown_customer_404() -> None:
    _seed_state()
    client = TestClient(twin_app)
    r = client.get("/twin/customers/cust-does-not-exist")
    assert r.status_code == 404


def test_customer_services_returns_path() -> None:
    _seed_state()
    client = TestClient(twin_app)
    r = client.get("/twin/customers/cust-001/services")
    assert r.status_code == 200
    svcs = r.json()
    assert len(svcs) >= 1


def test_maintenance_active_endpoint() -> None:
    client = TestClient(twin_app)
    r = client.get("/twin/maintenance/active")
    assert r.status_code == 200
    assert isinstance(r.json(), list)
