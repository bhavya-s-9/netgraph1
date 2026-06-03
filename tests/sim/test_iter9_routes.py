"""Iter 9 backend close-out tests.

Covers:
- 9.1 multi-fault per device (no 409 on distinct fault_ids)
- 9.3 /sim/faults/active gated behind X-Inter-Service-Key
- 9.5 POST /sim/faults/preview (server-side vendor render)
- 9.6 InjectRequest.duration_seconds auto-clear
- 9.2 GET /sim/scenarios + GET /sim/scenarios/{id} + POST /run + runs list
"""

from __future__ import annotations

import os
import time

import pytest
from fastapi.testclient import TestClient

from src.sim.bootstrap import bootstrap_sim
from src.sim.scenarios.engine import reset_engine
from src.sim.scenarios.runner import reset_runner


@pytest.fixture(scope="module")
def sim_client() -> TestClient:
    os.environ["SIM_AUTOSTART"] = "0"
    os.environ["SIM_EMITTER_ENABLED"] = "0"
    os.environ["SIM_SKIP_DB_WRITES"] = "1"
    reset_engine()
    reset_runner()
    bootstrap_sim(write_to_dbs=False)
    from src.sim.main import app
    return TestClient(app, headers={
        "X-Inter-Service-Key": "local-dev-shared-key",
        "X-Tenant-Id": "00000000-0000-0000-0000-000000000001",
    })


def _pick_p_router(sim_client: TestClient) -> tuple[str, str]:
    devs = sim_client.get("/sim/topology/devices?role=P&limit=1").json()
    if not devs["items"]:
        pytest.skip("no P routers")
    host = devs["items"][0]["hostname"]
    links = sim_client.get(f"/sim/topology/links?device={host}&limit=1").json()
    link = links["items"][0]
    iface = link["interface_a"] if link["device_a"] == host else link["interface_b"]
    return host, iface


# ---- 9.1 multi-fault per device ------------------------------------


@pytest.mark.fast
def test_multi_fault_same_device_no_409(sim_client: TestClient) -> None:
    """Distinct fault_ids on the same device must both succeed."""
    host, iface = _pick_p_router(sim_client)
    first = sim_client.post("/sim/faults/inject", json={
        "fault_id": "fiber_cut", "target_hostname": host,
        "target_interface": iface,
    })
    assert first.status_code == 200, first.text
    second = sim_client.post("/sim/faults/inject", json={
        "fault_id": "bgp_session_drop", "target_hostname": host,
    })
    assert second.status_code == 200, second.text

    active = sim_client.get("/sim/faults/active").json()
    fault_ids_on_host = {
        it["fault_id"] for it in active["items"] if it["primary_device"] == host
    }
    assert {"fiber_cut", "bgp_session_drop"}.issubset(fault_ids_on_host)

    # Clear one specifically; other must remain.
    sim_client.post("/sim/faults/clear", json={
        "target_hostname": host, "fault_id": "fiber_cut",
    })
    active = sim_client.get("/sim/faults/active").json()
    remaining = {
        it["fault_id"] for it in active["items"] if it["primary_device"] == host
    }
    assert "fiber_cut" not in remaining
    assert "bgp_session_drop" in remaining

    # Drain.
    sim_client.post("/sim/faults/clear", json={"target_hostname": host})


@pytest.mark.fast
def test_same_fault_twice_still_409(sim_client: TestClient) -> None:
    host, iface = _pick_p_router(sim_client)
    a = sim_client.post("/sim/faults/inject", json={
        "fault_id": "fiber_cut", "target_hostname": host,
        "target_interface": iface,
    })
    assert a.status_code == 200, a.text
    b = sim_client.post("/sim/faults/inject", json={
        "fault_id": "fiber_cut", "target_hostname": host,
        "target_interface": iface,
    })
    assert b.status_code == 409, b.text
    sim_client.post("/sim/faults/clear", json={"target_hostname": host})


# ---- 9.3 /sim/faults/active gating ---------------------------------


@pytest.mark.fast
def test_faults_active_requires_inter_service_key() -> None:
    """A client WITHOUT the inter-service key must be rejected with 403."""
    os.environ["SIM_AUTOSTART"] = "0"
    os.environ["SIM_EMITTER_ENABLED"] = "0"
    os.environ["SIM_SKIP_DB_WRITES"] = "1"
    reset_engine()
    bootstrap_sim(write_to_dbs=False)
    from src.sim.main import app
    raw = TestClient(app)  # no headers
    resp = raw.get("/sim/faults/active")
    assert resp.status_code in (401, 403), resp.text


# ---- 9.5 /sim/faults/preview --------------------------------------


@pytest.mark.fast
def test_faults_preview_renders_per_vendor(sim_client: TestClient) -> None:
    host, iface = _pick_p_router(sim_client)
    resp = sim_client.post("/sim/faults/preview", json={
        "fault_id": "fiber_cut", "target_hostname": host,
        "target_interface": iface,
    })
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["fault_id"] == "fiber_cut"
    assert body["target_hostname"] == host
    assert "primary_alarm" in body
    assert body["primary_alarm"]["type"]
    assert body["applicable_vendors"]


@pytest.mark.fast
def test_faults_preview_unknown_fault_404(sim_client: TestClient) -> None:
    resp = sim_client.post("/sim/faults/preview", json={
        "fault_id": "no_such_fault_xyz", "target_hostname": "anything",
    })
    assert resp.status_code == 404


# ---- 9.6 duration_seconds auto-clear ------------------------------


@pytest.mark.fast
def test_inject_request_accepts_duration_seconds(sim_client: TestClient) -> None:
    """The /sim/faults/inject route accepts + echoes `duration_seconds`.

    Full auto-clear timing is exercised by
    test_auto_clear_helper_clears_after_sleep below (direct async test;
    TestClient cannot host the auto-clear task on its event loop)."""
    host, iface = _pick_p_router(sim_client)
    resp = sim_client.post("/sim/faults/inject", json={
        "fault_id": "fiber_cut", "target_hostname": host,
        "target_interface": iface,
        "duration_seconds": 5.0,
    })
    assert resp.status_code == 200, resp.text
    assert resp.json()["auto_clear_seconds"] == 5.0
    sim_client.post("/sim/faults/clear", json={"target_hostname": host})


@pytest.mark.asyncio
async def test_auto_clear_helper_clears_after_sleep() -> None:
    """Exercise `_schedule_auto_clear` directly on the running asyncio loop."""
    os.environ["SIM_AUTOSTART"] = "0"
    os.environ["SIM_EMITTER_ENABLED"] = "0"
    os.environ["SIM_SKIP_DB_WRITES"] = "1"
    reset_engine()
    bootstrap_sim(write_to_dbs=False)
    from src.sim.device_registry import get_registry
    from src.sim.routes.scenarios import _schedule_auto_clear
    from src.sim.scenarios.engine import get_engine
    reg = get_registry()
    p_routers = reg.by_role("P")
    assert p_routers, "no P routers"
    host = p_routers[0].hostname
    iface = next(iter(p_routers[0].interfaces))
    eng = get_engine()
    await eng.inject(
        fault_id="fiber_cut", target_hostname=host,
        target_interface=iface, registry=reg,
    )
    assert len(eng.get_active_faults(host)) == 1
    await _schedule_auto_clear(host, "fiber_cut", 0.2)
    assert len(eng.get_active_faults(host)) == 0


# ---- 9.2 scenarios runner -----------------------------------------


@pytest.mark.fast
def test_list_scenarios_returns_seed_set(sim_client: TestClient) -> None:
    resp = sim_client.get("/sim/scenarios")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["count"] >= 1
    ids = {s["id"] for s in body["items"]}
    # Side chats landed 8 seed scenarios; at least one should be present.
    assert ids, "no scenarios discovered under data/scenarios/"


@pytest.mark.fast
def test_get_scenario_unknown_404(sim_client: TestClient) -> None:
    resp = sim_client.get("/sim/scenarios/no_such_scenario")
    assert resp.status_code == 404


@pytest.mark.fast
def test_get_scenario_returns_steps(sim_client: TestClient) -> None:
    listing = sim_client.get("/sim/scenarios").json()
    if not listing["items"]:
        pytest.skip("no seed scenarios")
    sid = listing["items"][0]["id"]
    resp = sim_client.get(f"/sim/scenarios/{sid}")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["id"] == sid
    assert body["steps"], "scenario should declare at least one step"
    assert body["default_target"], "scenario should declare a default_target"


@pytest.mark.fast
def test_run_scenario_starts_run_and_appears_in_runs_list(sim_client: TestClient) -> None:
    listing = sim_client.get("/sim/scenarios").json()
    if not listing["items"]:
        pytest.skip("no seed scenarios")
    sid = listing["items"][0]["id"]
    resp = sim_client.post(f"/sim/scenarios/{sid}/run")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["scenario_id"] == sid
    run_id = body["run_id"]
    # Show up in the runs list.
    runs = sim_client.get("/sim/scenarios/runs").json()
    ids = {r["run_id"] for r in runs["items"]}
    assert run_id in ids
