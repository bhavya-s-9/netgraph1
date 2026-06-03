"""End-to-end tests for the sim scenarios routes."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from src.sim.bootstrap import bootstrap_sim
from src.sim.scenarios.engine import reset_engine


@pytest.fixture(scope="module")
def sim_client(monkeypatch_module=None):
    # Module-scoped: bootstrap once for the whole file.
    import os

    os.environ["SIM_AUTOSTART"] = "0"
    os.environ["SIM_EMITTER_ENABLED"] = "0"
    os.environ["SIM_SKIP_DB_WRITES"] = "1"
    reset_engine()
    bootstrap_sim(write_to_dbs=False)
    from src.sim.main import app

    return TestClient(app, headers={
        "X-Inter-Service-Key": "local-dev-shared-key",
        "X-Tenant-Id": "00000000-0000-0000-0000-000000000001",
    })


@pytest.mark.fast
def test_catalogue_endpoint(sim_client: TestClient) -> None:
    r = sim_client.get("/sim/faults/catalogue")
    assert r.status_code == 200
    data = r.json()
    assert data["count"] >= 54
    assert "fiber_cut" in data["fault_ids"]


@pytest.mark.fast
def test_inject_then_active_then_clear(sim_client: TestClient) -> None:
    # Pick a known device + interface.
    devs = sim_client.get("/sim/topology/devices?role=P&limit=1").json()
    if not devs["items"]:
        pytest.skip("no P routers")
    host = devs["items"][0]["hostname"]
    # Fetch interface name via /topology/links?device=
    links = sim_client.get(f"/sim/topology/links?device={host}&limit=1").json()
    assert links["items"], "P router should have at least one link"
    # Pick whichever interface_a/b belongs to this host.
    link = links["items"][0]
    interface = link["interface_a"] if link["device_a"] == host else link["interface_b"]

    inj = sim_client.post(
        "/sim/faults/inject",
        json={"fault_id": "fiber_cut", "target_hostname": host,
              "target_interface": interface},
    )
    assert inj.status_code == 200, inj.text
    active = sim_client.get("/sim/faults/active").json()
    assert active["count"] >= 1

    clear = sim_client.post(
        "/sim/faults/clear", json={"target_hostname": host}
    )
    assert clear.status_code == 200
    assert clear.json()["status"] == "cleared"


@pytest.mark.fast
def test_inject_unknown_fault_returns_404(sim_client: TestClient) -> None:
    r = sim_client.post(
        "/sim/faults/inject",
        json={"fault_id": "ghost_fault_xyz", "target_hostname": "PAR-P-01"},
    )
    assert r.status_code == 404


def _pick_host_with_vendor(sim_client: TestClient, vendor: str) -> tuple[str, str] | None:
    """Return (hostname, first_interface) for any device on the given vendor."""
    devs = sim_client.get(
        f"/sim/topology/devices?vendor={vendor}&limit=50"
    ).json()
    for item in devs.get("items", []):
        host = item["hostname"]
        links = sim_client.get(f"/sim/topology/links?device={host}&limit=1").json()
        if not links["items"]:
            continue
        link = links["items"][0]
        iface = link["interface_a"] if link["device_a"] == host else link["interface_b"]
        return host, iface
    return None


@pytest.mark.fast
def test_remediate_rejects_malformed_commands(sim_client: TestClient) -> None:
    """Iter 5 contract: malformed commands → 422 with structured reason.

    Replaces the Iter-2 stub test; the route now calls the real grader
    in `src/sim/scenarios/grader.py`.
    """
    picked = _pick_host_with_vendor(sim_client, "nokia_sros")
    if picked is None:
        pytest.skip("no nokia_sros device with a link")
    host, _ = picked
    r = sim_client.post(
        "/sim/remediate",
        json={
            "device": host,
            "vendor": "nokia_sros",
            "intent": "interface_reset",
            "commands": ["/configure router interface to-X shutdown"],
        },
    )
    assert r.status_code == 422
    body = r.json()["detail"]
    assert body["graded"] != "VALID"
    assert body["reason"]
    assert body["intent"] == "interface_reset"


@pytest.mark.fast
def test_remediate_accepts_valid_interface_reset(sim_client: TestClient) -> None:
    """Happy path: well-formed IOS-XE interface_reset → 200 + graded VALID."""
    picked = _pick_host_with_vendor(sim_client, "cisco_iosxe")
    if picked is None:
        pytest.skip("no cisco_iosxe device with a link")
    host, iface = picked
    r = sim_client.post(
        "/sim/remediate",
        json={
            "device": host,
            "vendor": "cisco_iosxe",
            "intent": "interface_reset",
            "commands": [
                "configure terminal",
                f"interface {iface}",
                "shutdown",
                "no shutdown",
                "end",
            ],
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["graded"] == "VALID"
    assert body["device"] == host
    assert body["vendor"] == "cisco_iosxe"
    assert body["applied_changes"]


@pytest.mark.fast
def test_remediate_dry_run_does_not_apply(sim_client: TestClient) -> None:
    """Dry-run mirror: same validation, no state mutation."""
    picked = _pick_host_with_vendor(sim_client, "cisco_iosxe")
    if picked is None:
        pytest.skip("no cisco_iosxe device with a link")
    host, iface = picked
    r = sim_client.post(
        "/sim/remediate/dry-run",
        json={
            "device": host,
            "vendor": "cisco_iosxe",
            "intent": "interface_reset",
            "commands": [
                "configure terminal",
                f"interface {iface}",
                "shutdown",
                "no shutdown",
                "end",
            ],
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["graded"] == "VALID"
    assert body["dry_run"] is True
    assert not body.get("applied_changes")
