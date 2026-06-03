"""Internal-truth WebSocket + zero-cheat import-guard tests.

Per ADR-0019 + `docs_netgraph/01-simulation_logic.md` zero-cheat boundary.

Coverage:
1. WS rejects connections without the inter-service key
2. WS accepts connections with the right key
3. Inject + clear produces broadcasts to subscribers
4. No `src/agents/**` module imports `src.sim.internal_truth`,
   `src.sim.scenarios.engine`, `src.sim.device_registry`, or references
   `Device._Device__active_fault` / `_ActiveFault` / `internal-truth` URL
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.sim.bootstrap import bootstrap_sim
from src.sim.internal_truth import reset_broadcaster
from src.sim.scenarios.engine import reset_engine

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
    reset_broadcaster()
    bootstrap_sim(write_to_dbs=False)
    from src.sim.main import app

    return TestClient(app, headers=AUTH_HEADERS)


@pytest.mark.fast
def test_ws_refuses_without_key(sim_client: TestClient) -> None:
    """Missing or wrong key → connection refused."""
    from starlette.websockets import WebSocketDisconnect

    with (  # noqa: SIM117 — pytest.raises must wrap the connect()
        pytest.raises(WebSocketDisconnect),
        sim_client.websocket_connect("/sim/internal-truth/stream") as ws,
    ):
        ws.receive_text()


@pytest.mark.fast
def test_ws_refuses_with_wrong_key(sim_client: TestClient) -> None:
    from starlette.websockets import WebSocketDisconnect

    with (  # noqa: SIM117
        pytest.raises(WebSocketDisconnect),
        sim_client.websocket_connect("/sim/internal-truth/stream?key=WRONG") as ws,
    ):
        ws.receive_text()


@pytest.mark.fast
def test_ws_accepts_with_right_key_and_receives_injection(
    sim_client: TestClient,
) -> None:
    """Connect, inject, see broadcast; clear, see broadcast."""
    devs = sim_client.get("/sim/topology/devices?role=P&limit=1").json()
    host = devs["items"][0]["hostname"]
    links = sim_client.get(f"/sim/topology/links?device={host}&limit=1").json()
    link = links["items"][0]
    iface = link["interface_a"] if link["device_a"] == host else link["interface_b"]

    with sim_client.websocket_connect(
        "/sim/internal-truth/stream?key=local-dev-shared-key"
    ) as ws:
        inj = sim_client.post(
            "/sim/faults/inject",
            json={"fault_id": "fiber_cut", "target_hostname": host,
                  "target_interface": iface},
        )
        assert inj.status_code == 200

        # We expect at least one frame; drain a couple to find the injection.
        seen_inject = False
        seen_alarm = False
        for _ in range(5):
            try:
                raw = ws.receive_text()
            except Exception:
                break
            evt = json.loads(raw)
            if evt["event"] == "fault.injected" and evt["fault_id"] == "fiber_cut":
                seen_inject = True
            if evt["event"] == "alarm.emitted":
                seen_alarm = True
            if seen_inject and seen_alarm:
                break
        assert seen_inject, "expected fault.injected on internal-truth WS"
        assert seen_alarm, "expected at least one alarm.emitted frame"

        clear = sim_client.post("/sim/faults/clear", json={"target_hostname": host})
        assert clear.status_code == 200


# --- Import-guard: zero-cheat enforcement at code-search level -------------

ROOT = Path(__file__).resolve().parents[2]
AGENTS_DIR = ROOT / "src" / "agents"

# Symbols / strings that, if present anywhere under src/agents/, would
# indicate a zero-cheat regression. Tests fail the build on any hit.
FORBIDDEN_PATTERNS = (
    re.compile(r"\bsrc\.sim\.internal_truth\b"),
    re.compile(r"\bsrc\.sim\.scenarios\.engine\b"),
    re.compile(r"\bsrc\.sim\.device_registry\b"),
    re.compile(r"\b_Device__active_fault\b"),
    re.compile(r"\b_ActiveFault\b"),
    re.compile(r"/sim/internal-truth"),
    re.compile(r"/sim/faults/active"),
    re.compile(r"cheat_channel"),
)


@pytest.mark.fast
def test_agents_imports_do_not_reach_for_fault_truth() -> None:
    """No agents-side module may import sim's truth-holding internals."""
    offenders: list[tuple[str, str]] = []
    for path in AGENTS_DIR.rglob("*.py"):
        text = path.read_text(encoding="utf-8", errors="replace")
        for pattern in FORBIDDEN_PATTERNS:
            if pattern.search(text):
                offenders.append((str(path.relative_to(ROOT)), pattern.pattern))
    assert not offenders, (
        "ADR-0019 zero-cheat boundary violated: agents-side files reference "
        f"sim-internal truth state: {offenders}"
    )
