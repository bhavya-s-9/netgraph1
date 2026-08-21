"""Orchestrator HTTP E2E — list, run, orchestrate, workspaces."""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from src.agents._base.llm import FinalResponse, StubLLM
from src.agents.orchestrator.main import app, set_llm
from src.agents.orchestrator.workspace import store as ws_store


@pytest.fixture(autouse=True)
def _reset_workspaces() -> None:
    ws_store().reset()


@pytest.mark.asyncio
async def test_list_agents_endpoint() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://t") as client:
        r = await client.get("/agents/list")
        assert r.status_code == 200
        names = {a["name"] for a in r.json()["agents"]}
        # 2026-08-10 consolidation — 5 agents (sellable_bw / path / impact /
        # planning were folded into feasibility + mitigation).
        assert {"feasibility", "mitigation", "compare", "generalist", "postsales"} <= names


@pytest.mark.asyncio
async def test_run_specific_agent() -> None:
    set_llm(StubLLM(script=[FinalResponse(markdown="Done.")]))
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://t") as client:
        # `path` agent was consolidated into `feasibility` on 2026-08-10.
        r = await client.post("/agents/feasibility/run", json={"prompt": "anything"})
        assert r.status_code == 200
        payload = r.json()
        assert payload["agent_name"] == "feasibility"
        assert payload["validation"]["ok"] is True


@pytest.mark.asyncio
async def test_orchestrate_routes_planning_to_feasibility() -> None:
    """Planning is now a Feasibility sub-question after 2026-08-10 consolidation."""
    set_llm(StubLLM(script=[FinalResponse(markdown="Plan.")]))
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://t") as client:
        r = await client.post(
            "/orchestrate", json={"prompt": "What upgrades to plan in 12 months?"},
        )
        assert r.status_code == 200
        payload = r.json()
        assert payload["needs_clarification"] is False
        names = {i["agent_name"] for i in payload["intents"]}
        assert "feasibility" in names


@pytest.mark.asyncio
async def test_orchestrate_returns_clarification_on_ambiguous_prompt() -> None:
    set_llm(StubLLM(script=[FinalResponse(markdown="x")]))
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://t") as client:
        r = await client.post("/orchestrate", json={"prompt": "what about Frankfurt?"})
        assert r.status_code == 200
        payload = r.json()
        assert payload["needs_clarification"] is True
        assert payload["question"]


@pytest.mark.asyncio
async def test_workspace_inheritance_resolves_ambiguity() -> None:
    set_llm(StubLLM(script=[
        # Two prompts in the workspace — each triggers one agent run.
        FinalResponse(markdown="Top 5 paths."),
        FinalResponse(markdown="Updated answer."),
    ]))
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://t") as client:
        # Create a workspace with customer scope.
        r = await client.post(
            "/workspaces",
            json={"title": "Auralis deal", "scope": {"customer": "Auralis"}},
        )
        assert r.status_code == 200
        ws_id = r.json()["workspace_id"]
        # Workspace turn — explicit path-flavoured prompt routes cleanly.
        r2 = await client.post(
            f"/workspaces/{ws_id}/turn",
            json={"prompt": "Top 5 paths PAR to FRA"},
        )
        assert r2.status_code == 200
        assert r2.json()["needs_clarification"] is False
        # Now the ambiguous follow-up — workspace scope means no clarification.
        r3 = await client.post(
            f"/workspaces/{ws_id}/turn",
            json={"prompt": "what about Frankfurt?"},
        )
        assert r3.status_code == 200
        # With scope present, no clarification required.
        assert r3.json()["needs_clarification"] is False


@pytest.mark.asyncio
async def test_workspace_history_accumulates() -> None:
    set_llm(StubLLM(script=[FinalResponse(markdown="A1.")]))
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://t") as client:
        r = await client.post(
            "/workspaces", json={"title": "deal-x", "scope": {"customer": "X"}},
        )
        ws_id = r.json()["workspace_id"]
        await client.post(
            f"/workspaces/{ws_id}/turn",
            json={"prompt": "Top 5 paths PAR to LON"},
        )
        r = await client.get(f"/workspaces/{ws_id}")
        ws = r.json()
        assert len(ws["history"]) >= 2  # user prompt + assistant response


@pytest.mark.asyncio
async def test_unknown_agent_returns_404() -> None:
    set_llm(StubLLM(script=[FinalResponse(markdown="x")]))
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://t") as client:
        r = await client.post("/agents/no_such/run", json={"prompt": "x"})
        assert r.status_code == 404
