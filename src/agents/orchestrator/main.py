"""Orchestrator service — port 8006.

Routes:
  GET  /agents/list                                 — discovered agents + intent keywords
  POST /agents/{name}/run                           — run one specialist agent
  POST /orchestrate                                 — NL router + fan-out + stitch
  POST /workspaces                                  — create a DealWorkspace
  GET  /workspaces                                  — list workspaces
  GET  /workspaces/{ws_id}                          — get workspace + history
  POST /workspaces/{ws_id}/turn                     — run a prompt inside a workspace
  GET  /health
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

from fastapi import FastAPI, Header, HTTPException

from src.agents._base.llm import FinalResponse, LLMClient, LLMDecision, Message
from src.agents._base.llm_registry import (
    ModelSpec,
    default_model_name,
    discover_models,
)
from src.agents.orchestrator.dashboard import router as dashboard_router
from src.agents.orchestrator.discussions import router as discussions_router
from src.agents.orchestrator.entity import router as entity_router
from src.agents.orchestrator.nl_router import route
from src.agents.orchestrator.workspace import store as workspace_store
from src.agents.registry import discover_agents

app = FastAPI(title="Netgraph Orchestrator", version="0.1.0")
app.include_router(discussions_router)
app.include_router(dashboard_router)
app.include_router(entity_router)

# Agents are discovered at import time; a registry instance is held for the
# life of the process. v3 swap can hot-reload.
_REGISTRY = discover_agents()


@dataclass
class _NullLLMClient:
    """Demo / dev fallback. Returns a single FinalResponse explaining how to
    wire a real LLM, so chat-style routes render a useful bubble instead of
    503ing the whole UI. Production sets `NETGRAPH_LITELLM_MODEL` env var
    (or calls `set_llm(...)`) to swap in a real client."""

    def complete(
        self,
        messages: list[Message],
        tools: list[dict[str, Any]],
    ) -> LLMDecision:
        last_user = next(
            (m.content for m in reversed(messages) if m.role == "user"),
            "",
        )
        body = (
            "**No LLM is configured** for the orchestrator. The agent loop "
            "is running but cannot generate prose answers.\n\n"
            "To enable real chat, set `NETGRAPH_LITELLM_MODEL` (and any "
            "model-specific env vars) before starting the orchestrator, "
            "or import `src.agents.orchestrator.main` and call "
            "`set_llm(...)` with a real `LLMClient`.\n\n"
            f"_Your prompt: `{last_user[:200]}`_"
        )
        return FinalResponse(markdown=body)


# Default LLM used when callers don't inject one. In v2 dev mode this is a
# null client that explains the missing config; tests inject a StubLLM
# directly; the registry auto-wires LiteLLM on startup for real models.
_LLM: LLMClient = _NullLLMClient()

# Model catalogue (built from env at import). None until _init_registry runs.
_MODELS: dict[str, ModelSpec] = {}
_DEFAULT_MODEL_NAME: str | None = None


def set_llm(llm: LLMClient) -> None:
    """Test/dev hook — swap the global LLM client used by /agents and /orchestrate.
    Bypasses the model registry — used only by tests that inject a StubLLM."""
    global _LLM
    _LLM = llm


def _build_client_for(spec: ModelSpec) -> LLMClient:
    """Build a fresh LiteLLMClient for a specific model spec.
    Cheap — no network calls, only holds config."""
    try:
        from src.agents._base.llm_litellm import LiteLLMClient
        return LiteLLMClient(
            model=spec.model_id,
            api_base=spec.api_base,
            api_key=spec.api_key,
        )
    except ImportError:
        return _NullLLMClient()


def _resolve_llm(model_name: str | None = None) -> tuple[LLMClient, str | None]:
    """Pick the LLM to use for a request.

    Precedence:
      1. `model_name` from the request payload (per-turn override).
      2. Test hook via set_llm() (StubLLM in tests) — used when no models registered.
      3. Default model from the env-driven registry.

    Returns (client, resolved_model_name). `resolved_model_name` is None
    when the caller injected a StubLLM (tests) — otherwise it's the model
    string to surface on the response envelope.
    """
    # Per-request override — build a fresh client for the named model.
    if model_name and model_name in _MODELS:
        return _build_client_for(_MODELS[model_name]), model_name
    # No override, no registered models — use the tests' injected LLM (or NullClient).
    if not _MODELS:
        return _LLM, None
    # No override but registry is populated — use the default model.
    if _DEFAULT_MODEL_NAME and _DEFAULT_MODEL_NAME in _MODELS:
        return _build_client_for(_MODELS[_DEFAULT_MODEL_NAME]), _DEFAULT_MODEL_NAME
    # Registry populated but no valid default — fall back to the tests' LLM.
    return _LLM, None


def _init_registry() -> None:
    """Discover env-configured models at import time. Idempotent."""
    global _MODELS, _DEFAULT_MODEL_NAME
    _MODELS = discover_models()
    _DEFAULT_MODEL_NAME = default_model_name(_MODELS)


_init_registry()


@app.get("/agents/models")
def list_models() -> dict[str, Any]:
    """Available LLM models the operator can pick. Keys never leave the server."""
    return {
        "default": _DEFAULT_MODEL_NAME,
        "models": [spec.to_public_dict() for spec in _MODELS.values()],
    }


@app.get("/agents/list")
def list_agents() -> dict[str, Any]:
    return {
        "agents": [
            {
                "name": s.name,
                "description": s.description,
                "intent_keywords": list(s.intent_keywords),
            }
            for s in _REGISTRY.all()
        ]
    }


@app.post("/agents/{name}/run")
def run_agent(name: str, payload: dict[str, Any]) -> dict[str, Any]:
    spec = _REGISTRY.get(name)
    if spec is None:
        raise HTTPException(status_code=404, detail=f"unknown agent {name!r}")
    model_name = (payload.get("model") or "").strip() or None
    llm, resolved_model = _resolve_llm(model_name)
    agent = spec.builder(llm)
    prompt = str(payload.get("prompt", "")).strip()
    if not prompt:
        raise HTTPException(status_code=400, detail="prompt required")
    response = agent.run(
        prompt,
        context=payload.get("context"),
    )
    envelope = response.to_dict()
    envelope["model"] = resolved_model  # None only when tests inject StubLLM
    return envelope


@app.post("/orchestrate")
@app.post("/agents/orchestrate")
def orchestrate(
    payload: dict[str, Any],
    x_tenant_id: str = Header(default="default", alias="X-Tenant-Id"),
) -> dict[str, Any]:
    prompt = str(payload.get("prompt", "")).strip()
    if not prompt:
        raise HTTPException(status_code=400, detail="prompt required")
    scope = payload.get("scope") or {}
    workspace_id = payload.get("workspace_id")
    if workspace_id:
        ws = workspace_store().get(workspace_id, tenant_id=x_tenant_id)
        if ws is not None:
            scope = ws.merge_scope(scope)

    decision = route(prompt, _REGISTRY, scope=scope)
    if decision.needs_clarification:
        return {
            "needs_clarification": True,
            "question": decision.clarification_question,
            "intents": [],
            "responses": [],
        }
    if not decision.intents:
        return {
            "needs_clarification": False,
            "question": None,
            "intents": [],
            "responses": [],
            "explanation": "no agent matched — try /agents/list",
        }
    model_name = (payload.get("model") or "").strip() or None
    llm, resolved_model = _resolve_llm(model_name)
    # Audit 3.1: forward the caller's `payload["context"]` (operator_id,
    # tenant_id, etc.) so per-tenant audit chaining and the agent's
    # in-process scoping line up. `scope` (from `payload["scope"]` and
    # workspace) is layered on top. `/agents/{name}/run` already
    # forwards `context` — keep them consistent.
    incoming_context: dict[str, Any] = {}
    raw_ctx = payload.get("context")
    if isinstance(raw_ctx, dict):
        incoming_context.update(raw_ctx)
    incoming_context.setdefault("tenant_id", x_tenant_id)
    merged_context = {**incoming_context, "scope": scope}

    responses: list[dict[str, Any]] = []
    for intent in decision.intents[:3]:
        spec = _REGISTRY.get(intent.agent_name)
        if spec is None:
            continue
        agent = spec.builder(llm)
        response = agent.run(prompt, context=merged_context)
        responses.append(response.to_dict() | {
            "intent_matched_keywords": list(intent.matched_keywords),
            "model": resolved_model,
        })
    return {
        "needs_clarification": False,
        "question": None,
        "intents": [
            {
                "agent_name": i.agent_name,
                "score": i.score,
                "matched_keywords": list(i.matched_keywords),
            }
            for i in decision.intents
        ],
        "responses": responses,
    }


@app.post("/workspaces")
def create_workspace(
    payload: dict[str, Any],
    x_tenant_id: str = Header(default="default", alias="X-Tenant-Id"),
) -> dict[str, Any]:
    ws = workspace_store().create(
        title=str(payload.get("title", "untitled")),
        scope=payload.get("scope") or {},
        tenant_id=x_tenant_id,
    )
    return {"workspace_id": ws.workspace_id, "title": ws.title, "scope": ws.scope}


@app.get("/workspaces")
def list_workspaces(
    x_tenant_id: str = Header(default="default", alias="X-Tenant-Id"),
) -> dict[str, Any]:
    return {
        "workspaces": [
            {"workspace_id": w.workspace_id, "title": w.title, "scope": w.scope}
            for w in workspace_store().list(tenant_id=x_tenant_id)
        ]
    }


@app.get("/workspaces/{ws_id}")
def get_workspace(
    ws_id: str,
    x_tenant_id: str = Header(default="default", alias="X-Tenant-Id"),
) -> dict[str, Any]:
    ws = workspace_store().get(ws_id, tenant_id=x_tenant_id)
    if ws is None:
        raise HTTPException(status_code=404, detail="workspace not found")
    return {
        "workspace_id": ws.workspace_id,
        "title": ws.title,
        "scope": ws.scope,
        "history": ws.history,
    }


@app.post("/workspaces/{ws_id}/turn")
def workspace_turn(
    ws_id: str,
    payload: dict[str, Any],
    x_tenant_id: str = Header(default="default", alias="X-Tenant-Id"),
) -> dict[str, Any]:
    ws = workspace_store().get(ws_id, tenant_id=x_tenant_id)
    if ws is None:
        raise HTTPException(status_code=404, detail="workspace not found")
    prompt = str(payload.get("prompt", "")).strip()
    if not prompt:
        raise HTTPException(status_code=400, detail="prompt required")
    ws.append_turn("user", prompt)
    result = orchestrate(
        {"prompt": prompt, "scope": ws.scope, "workspace_id": ws.workspace_id},
        x_tenant_id=x_tenant_id,
    )
    for resp in result.get("responses") or []:
        ws.append_turn(
            "assistant", resp.get("markdown", ""), agent=resp.get("agent_name")
        )
    return result | {"workspace_id": ws.workspace_id}


@app.get("/health")
@app.get("/agents/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "orchestrator"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("src.agents.orchestrator.main:app", host="127.0.0.1", port=8006, reload=False)
