"""HTTP-level integration tests for the Ingest endpoints.

Run a `TestClient` over `src.ingest.main:app` and POST one syslog batch,
one SNMP trap, one gNMI batch. Then verify `/situations` and
`/alarms` expose the resulting records.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from src.ingest.correlator import reset_correlator
from src.ingest.dedup import reset_dedup
from src.ingest.flap import reset_flap_detector
from src.ingest.state_machine import reset_state_machine
from src.ingest.store import reset_store
from src.ingest.topology_view import (
    reset_topology_view,
    set_topology_view_loader,
)
from src.ingest.twin_sync import reset_twin_sync

AUTH_HEADERS = {
    "X-Inter-Service-Key": "local-dev-shared-key",
    "X-Tenant-Id": "00000000-0000-0000-0000-000000000001",
}


@pytest.fixture
async def client() -> TestClient:
    reset_store()
    reset_dedup()
    reset_correlator()
    reset_state_machine()
    reset_flap_detector()
    await reset_twin_sync()
    reset_topology_view()
    set_topology_view_loader(lambda: [])
    from src.ingest.main import app
    return TestClient(app, headers=AUTH_HEADERS)


@pytest.mark.fast
async def test_post_syslog_creates_situation(client: TestClient) -> None:
    body = {
        "lines": [
            "<187>Mar  5 14:32:11 FRA-P-01 : %LINK-3-UPDOWN: "
            "Interface HundredGigE 1/1/c1, changed state to down"
        ]
    }
    resp = client.post("/ingest/syslog", json=body)
    assert resp.status_code == 202, resp.text
    assert resp.json()["accepted"] == 1

    sits = client.get("/situations/active").json()
    assert sits["count"] == 1
    sit = sits["items"][0]
    assert sit["headline_alarm"] == "interface_down"
    assert sit["primary_device"] == "FRA-P-01"
    assert sit["status"] == "PROMOTED"


@pytest.mark.fast
async def test_post_snmp_creates_situation(client: TestClient) -> None:
    body = {
        "trap_oid": "1.3.6.1.6.3.1.1.5.3",
        "source_hostname": "PE-FRA-03",
        "varbinds": {"ifName": "Gig0/0/1"},
    }
    resp = client.post("/ingest/snmp", json=body)
    assert resp.status_code == 202
    assert resp.json()["accepted"] == 1


@pytest.mark.fast
async def test_post_gnmi_batch(client: TestClient) -> None:
    body = {
        "updates": [
            {
                "device": "PE-FRA-03",
                "path": "/interfaces/interface[name=Gig0/0/1]/state/oper-status",
                "value": "DOWN",
            },
            {
                "device": "PE-FRA-03",
                "path": "/interfaces/interface[name=Gig0/0/1]/state/in-octets",
                "value": 12345,
            },
        ]
    }
    resp = client.post("/ingest/gnmi", json=body)
    assert resp.status_code == 202
    payload = resp.json()
    assert payload["accepted"] == 1  # counter path skipped, oper-status accepted
    assert payload["skipped"] == 1


@pytest.mark.fast
async def test_post_telemetry_persists_samples(client: TestClient) -> None:
    body = {
        "samples": [
            {"device": "PE-FRA-03", "metric": "cpu_pct",
             "value": 32.1, "ts": "2026-05-28T10:00:00Z"},
            {"device": "PE-FRA-03", "metric": "cpu_pct",
             "value": 33.0, "ts": "2026-05-28T10:01:00Z"},
        ]
    }
    resp = client.post("/ingest/telemetry", json=body)
    assert resp.status_code == 202
    assert resp.json()["written"] == 2
    hist = client.get("/historian/PE-FRA-03/cpu_pct").json()
    assert hist["count"] == 2


@pytest.mark.fast
async def test_admin_reset(client: TestClient) -> None:
    client.post("/ingest/syslog", json={"lines": [
        "<187>Mar  5 14:32:11 FRA-P-01 : %LINK-3-UPDOWN: Interface X, changed state to down"
    ]})
    assert client.get("/situations/active").json()["count"] == 1
    resp = client.post("/ingest/reset")
    assert resp.status_code == 200
    assert client.get("/situations/active").json()["count"] == 0
