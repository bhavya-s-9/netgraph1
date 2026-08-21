"""Audit HTTP routes — mounted on the Twin app."""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from src.audit.chain import chain, record_agent_run
from src.audit.pseudo import pseudonym_map
from src.audit.siem_feed import siem_feed
from src.audit.trust_panel import (
    drift_tracker,
    fail_accumulator,
    override_tracker,
)
from src.twin.main import app


@pytest.fixture(autouse=True)
def _reset(monkeypatch: pytest.MonkeyPatch) -> None:
    # Audit #7 — audit routes now require auth. Enable insecure-dev mode
    # so test calls don't need a bearer token.
    monkeypatch.setenv("NETGRAPH_INSECURE_DEV", "1")
    monkeypatch.delenv("NETGRAPH_NAPI_READ_TOKEN", raising=False)
    # Audit #8 — GDPR erase needs a known admin id. Empty allowlist +
    # insecure-dev mode passes any non-empty admin id (test convenience).
    monkeypatch.delenv("NETGRAPH_GDPR_ADMINS", raising=False)
    chain().reset()
    pseudonym_map().reset()
    siem_feed().reset()
    drift_tracker().reset()
    fail_accumulator().reset()
    override_tracker().reset()


@pytest.mark.asyncio
async def test_head_and_verify_endpoints() -> None:
    record_agent_run(
        agent_name="postsales", prompt="hi", operator_id="alice",
        tenant_id="default", response_id="r-1", trace_id=None,
        abstain=False, abstain_reason=None,
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        h = await c.get("/audit/head")
        assert h.status_code == 200
        assert h.json()["record_count_this_tenant"] == 1

        v = await c.get("/audit/verify")
        assert v.status_code == 200
        body = v.json()
        assert body["ok"] is True
        assert body["checked"] == 1


@pytest.mark.asyncio
async def test_list_records_filters_by_category_and_event_prefix() -> None:
    """Audit #7 — tenant filter is enforced from auth, not the query
    string. Cross-tenant records aren't visible to the caller."""
    # Caller's tenant (header default).
    chain().append(category="change", event="agent.run",
                   operator_id="alice", tenant_id="default", payload={})
    chain().append(category="read", event="read.topology",
                   operator_id="bob", tenant_id="default", payload={})
    chain().append(category="change", event="napi_write.push.succeeded",
                   operator_id="carol", tenant_id="default", payload={})
    # OTHER tenant's record — must NOT show up under default tenant.
    chain().append(category="change", event="agent.run",
                   operator_id="dan", tenant_id="other-tenant", payload={})
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        r = await c.get("/audit/records?category=change")
        assert r.status_code == 200
        records = r.json()["records"]
        assert all(rec["category"] == "change" for rec in records)
        assert all(rec["tenant_id"] == "default" for rec in records)
        # 2 records for default tenant (alice agent.run, carol push.succeeded).
        assert len(records) == 2

        r = await c.get("/audit/records?event_prefix=napi_write")
        assert [rec["event"] for rec in r.json()["records"]] == [
            "napi_write.push.succeeded",
        ]


@pytest.mark.asyncio
async def test_cross_tenant_record_lookup_returns_404() -> None:
    """Audit #7 — getting a record by seq cross-tenant must NOT leak."""
    chain().append(category="change", event="agent.run",
                   operator_id="alice", tenant_id="other-tenant", payload={"x": 1})
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        # Default-tenant caller (insecure-dev mode → tenant_id="default")
        # trying to read tenant=other-tenant's seq=0 should 404.
        r = await c.get("/audit/record/0")
        assert r.status_code == 404


@pytest.mark.asyncio
async def test_get_record_by_seq() -> None:
    chain().append(category="change", event="agent.run",
                   operator_id="alice", tenant_id="default", payload={"k": 1})
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        r = await c.get("/audit/record/0")
        assert r.status_code == 200
        assert r.json()["payload"]["k"] == 1
        r404 = await c.get("/audit/record/999")
        assert r404.status_code == 404


@pytest.mark.asyncio
async def test_siem_log_endpoint() -> None:
    chain().append(category="change", event="agent.run",
                   operator_id="alice", tenant_id="default", payload={})
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        r = await c.get("/audit/siem-log")
        assert r.status_code == 200
        body = r.json()
        assert body["count"] == 1
        assert body["events"][0]["cim_action"] == "change"
        assert body["events"][0]["cim_user"].startswith("op-")


@pytest.mark.asyncio
async def test_gdpr_erase_requires_admin_header() -> None:
    chain().append(category="change", event="agent.run",
                   operator_id="alice", tenant_id="default", payload={})
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        # No admin header → 403.
        r = await c.post("/audit/erase/alice")
        assert r.status_code == 403
        # With admin header → erase.
        r = await c.post("/audit/erase/alice", headers={"X-Admin-Id": "admin-1"})
        assert r.status_code == 200
        assert r.json()["erased"] is True
        # Chain stays valid + the erasure is itself recorded.
        v = await c.get("/audit/verify")
        assert v.json()["ok"] is True
        recs = await c.get("/audit/records?event_prefix=audit.gdpr_erasure")
        assert recs.json()["count"] == 1


@pytest.mark.asyncio
async def test_trust_panel_endpoint() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        r = await c.get("/audit/trust-panel")
        assert r.status_code == 200
        body = r.json()
        assert {"model_card", "audit_chain", "solver_vs_reality",
                "override_count_30d", "fail_accumulator"} <= set(body)
        # Model card asserts the LLM-narrates-only stance.
        assert body["model_card"]["narrative_only"] is True
