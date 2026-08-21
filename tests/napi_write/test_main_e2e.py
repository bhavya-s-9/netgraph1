"""End-to-end NAPI-Write HTTP surface."""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from src.agents.mitigation.lock_manager import manager as lock_mgr
from src.agents.postsales.change_ticket_store import store as ticket_store
from src.napi.write.approval_token import store as token_store
from src.napi.write.change_state_store import store as change_state_store
from src.napi.write.main import app
from src.napi.write.rollback import store as freeze_store
from src.napi.write.sim_push import driver as sim_driver


@pytest.fixture(autouse=True)
def _reset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NETGRAPH_INSECURE_DEV", "1")
    monkeypatch.delenv("NETGRAPH_NAPI_READ_TOKEN", raising=False)
    ticket_store().reset()
    lock_mgr().reset()
    token_store().reset()
    change_state_store().reset()
    freeze_store().reset()
    sim_driver().reset()


@pytest.mark.asyncio
async def test_health_endpoint() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        r = await c.get("/health")
        assert r.status_code == 200
        assert r.json()["service"] == "napi-write"


@pytest.mark.asyncio
async def test_validate_intent_endpoint_accepts_good_intent() -> None:
    good = {
        "intent_id": "i-1", "intent_kind": "bandwidth_upgrade",
        "service_id": "svc-1",
        "operations": [
            {"op": "delta_reserve_capacity", "links": ["L-1"],
             "service_class": "real_time", "gbps_delta": 5},
        ],
    }
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        r = await c.post("/napi/write/intents/validate", json={"intent": good})
        assert r.status_code == 200
        body = r.json()
        assert body["ok"] is True
        assert body["errors"] == []


@pytest.mark.asyncio
async def test_validate_intent_endpoint_reports_errors() -> None:
    bad = {"intent_kind": "bandwidth_upgrade"}  # missing fields
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        r = await c.post("/napi/write/intents/validate", json={"intent": bad})
        assert r.status_code == 200
        body = r.json()
        assert body["ok"] is False
        assert body["errors"]


@pytest.mark.asyncio
async def test_issue_then_verify_token_via_http() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        r = await c.post("/napi/write/approval/issue", json={
            "operator": "alice", "role": "postsales_authority",
            "scope": "postsales_change", "emergency": False,
        })
        assert r.status_code == 200
        body = r.json()
        assert body["raw_token"]
        token_id = body["token_id"]
        raw = body["raw_token"]

        v = await c.post("/napi/write/approval/verify", json={
            "token_id": token_id, "raw_token": raw,
            "required_scope": "postsales_change",
            "require_network_change_role": False,
        })
        assert v.status_code == 200
        assert v.json()["valid"] is True


@pytest.mark.asyncio
async def test_issue_token_with_role_scope_mismatch_returns_400() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        r = await c.post("/napi/write/approval/issue", json={
            "operator": "alice", "role": "presales_authority",
            "scope": "postsales_change", "emergency": False,
        })
        assert r.status_code == 400


@pytest.mark.asyncio
async def test_execute_endpoint_rejects_unauthorised_token() -> None:
    """Wrong scope on token → 200 with state=rejected (not HTTP 401 — the
    request shape is valid, the gate decides)."""
    issued = token_store().issue(
        operator="alice", role="presales_authority", scope="presales_quote",
    )
    body = {
        "intent": {
            "intent_id": "i-1", "intent_kind": "bandwidth_upgrade",
            "service_id": "svc-1",
            "operations": [{"op": "delta_reserve_capacity",
                            "links": ["L-1"], "service_class": "real_time",
                            "gbps_delta": 5}],
        },
        "change_id": "CHG-XX",
        "operator": "alice",
        "approval_token_id": issued.token_id,
        "approval_raw_token": issued.raw_token,
        "services_to_watch": ["svc-1"],
    }
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        r = await c.post("/napi/write/intents/execute", json=body)
        assert r.status_code == 200
        assert r.json()["state"] == "rejected"


@pytest.mark.asyncio
async def test_get_change_404_when_unknown() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        r = await c.get("/napi/write/changes/psh-does-not-exist")
        assert r.status_code == 404


@pytest.mark.asyncio
async def test_list_intent_kinds() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        r = await c.get("/napi/write/intent-kinds")
        assert r.status_code == 200
        body = r.json()
        assert "bandwidth_upgrade" in body["scopes_by_kind"]
        assert "postsales_authority" in body["scopes_by_role"]
