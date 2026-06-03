"""Zero-cheat enforcement: every fault injectable + clear, no northbound leakage.

Per `docs_netgraph/01-simulation_logic.md` "Sim and the zero-cheat boundary"
and the Iter 2 exit gate in `00-implementation_plan.md`:
> Zero-cheat: agents querying device APIs see only operational symptoms,
> never the fault label.

Parametrised over every fault id in the catalogue."""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

from src.sim.bootstrap import bootstrap_sim
from src.sim.scenarios.engine import reset_engine
from src.sim.scenarios.loader import all_fault_ids
from src.sim.scenarios.loader import fault as fault_by_id

# Keywords that must never appear in any northbound API response body.
FORBIDDEN_KEYWORDS = (
    "fault_id",
    "is_faulty",
    "active_fault",
    "fault_label",
    "_active_fault",
)

# Endpoints that pass through the public northbound surface. Anything in
# /sim/faults/* is operator-only (cheat channel) and exempt.
NORTHBOUND_PATHS = (
    "/sim/info",
    "/sim/topology",
    "/sim/topology/sites",
    "/sim/topology/devices?role=P&limit=2",
    "/sim/topology/links?limit=2",
    "/bss/customers?limit=2",
)

AUTH_HEADERS = {
    "X-Inter-Service-Key": "local-dev-shared-key",
    "X-Tenant-Id": "00000000-0000-0000-0000-000000000001",
}


@pytest.fixture(scope="module")
def sim_client():
    os.environ["SIM_AUTOSTART"] = "0"
    os.environ["SIM_EMITTER_ENABLED"] = "0"
    os.environ["SIM_SKIP_DB_WRITES"] = "1"
    reset_engine()
    bootstrap_sim(write_to_dbs=False)
    from src.sim.main import app

    return TestClient(app, headers=AUTH_HEADERS)


@pytest.fixture(scope="module")
def known_device(sim_client: TestClient) -> tuple[str, str | None]:
    """A P router + one of its interfaces."""
    devs = sim_client.get("/sim/topology/devices?role=P&limit=1").json()
    if not devs["items"]:
        pytest.skip("no P routers available")
    host = devs["items"][0]["hostname"]
    links = sim_client.get(f"/sim/topology/links?device={host}&limit=1").json()
    if not links["items"]:
        return host, None
    link = links["items"][0]
    interface = link["interface_a"] if link["device_a"] == host else link["interface_b"]
    return host, interface


@pytest.mark.parametrize("fault_id", all_fault_ids())
def test_fault_injectable_and_clearable(  # type: ignore[no-untyped-def]
    fault_id: str, sim_client: TestClient, known_device
) -> None:
    """For every fault: pick a compatible device, inject, clear, no leak."""
    host, interface = known_device
    fault_spec = fault_by_id(fault_id)
    # Find a device that actually matches the fault's applicable_roles.
    target_role = fault_spec.applicable_roles[0] if fault_spec.applicable_roles else "P"
    devs = sim_client.get(f"/sim/topology/devices?role={target_role}&limit=1").json()
    if not devs["items"]:
        pytest.skip(f"no device of role {target_role}")
    host = devs["items"][0]["hostname"]
    # If the fault expects an interface target ("primary" + interface-bound),
    # find one. For role-level faults (5G, capacity, etc.) interface is None.
    needs_interface = fault_spec.primary_alarm.target in (
        "primary", "triggered_interface"
    ) and target_role in ("P", "PE", "RR", "AGG_SW", "ROADM", "CE")
    iface = None
    if needs_interface:
        links = sim_client.get(f"/sim/topology/links?device={host}&limit=1").json()
        if links["items"]:
            link = links["items"][0]
            iface = link["interface_a"] if link["device_a"] == host else link["interface_b"]

    payload: dict[str, str | None] = {"fault_id": fault_id, "target_hostname": host}
    if iface is not None:
        payload["target_interface"] = iface
    inj = sim_client.post("/sim/faults/inject", json=payload)
    assert inj.status_code == 200, inj.text

    # While fault active, no northbound endpoint may leak fault state.
    for path in NORTHBOUND_PATHS:
        body = sim_client.get(path).text.lower()
        for kw in FORBIDDEN_KEYWORDS:
            assert kw not in body, (
                f"endpoint {path} leaked {kw!r} while {fault_id} active"
            )
        # Catalogue fault id also forbidden in northbound bodies.
        # Note: don't run this against /sim/faults/* (cheat channel).
        assert fault_id not in body, (
            f"endpoint {path} leaked literal fault_id {fault_id!r}"
        )

    clear = sim_client.post("/sim/faults/clear", json={"target_hostname": host})
    assert clear.status_code == 200
    assert clear.json()["status"] == "cleared"


def test_cheat_endpoint_not_in_default_smoke() -> None:
    """`/sim/faults/active` is the cheat channel; verifying its existence is
    fine, but the northbound zero-cheat paths must not include it."""
    assert "/sim/faults/active" not in NORTHBOUND_PATHS
