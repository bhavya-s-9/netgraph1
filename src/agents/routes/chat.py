"""POST /agents/chat — natural-language chat entry point.

Iter 12 NetoAI parity (Side D). Pipeline:

    1. classify_intent(prompt)              D1 nl_router
    2. lookup specialist (PathAgent, …)     INTENT_TO_SPECIALIST
    3. get_or_create ConversationSession    D4 sessions
    4. append the user message               D4
    5. construct a BusEvent + AgentState     D5 scope flow
    6. dispatch(agent, event)               D7 markdown validator inside
    7. append the assistant response         D4
    8. return Markdown + session_id          E6 chat-pane render

Response shape (stable):
    {
      response_markdown: str,
      session_id:        UUID,
      intent:            str,
      specialist:        str,
      confidence:        "HIGH"|"MEDIUM"|"LOW",
      trace_id:          str,
      markdown_passes:   bool | null,
    }
"""

from __future__ import annotations

import uuid
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field

from src.agents.orchestrator import get_registry
from src.agents.orchestrator.bus import BusEvent
from src.agents.orchestrator.dispatcher import dispatch
from src.agents.orchestrator.nl_router import (
    INTENT_TO_SPECIALIST,
    RoutedIntent,
    classify_intent,
)
from src.agents.orchestrator.sessions import (
    ConversationSession,
    get_conversation_store,
)
from src.common.auth import session_operator
from src.common.logging import logger

router = APIRouter(prefix="/agents", tags=["agents", "chat"])


# Specialist name (per `nl_router.INTENT_TO_SPECIALIST`) → registered
# agent name on the orchestrator registry. Keeps mapping in one place so
# adding a new specialist is a one-line change.
_SPECIALIST_TO_AGENT: dict[str, str] = {
    "PathAgent": "path",
    "SellableBandwidthAgent": "sellable_bandwidth",
    "PlanningAgent": "planning",
    "PlanningAgent.what_if": "planning",
    "PlanningAgent.narrate": "planning",
    "CustomerOpsAgent": "customer_ops",
}


class ChatRequest(BaseModel):
    prompt: str = Field(min_length=1)
    scope_devices: list[str] = Field(default_factory=list)
    session_id: UUID | None = None
    reasoning_mode: Literal["concise", "explainable"] | None = None
    tab: str | None = None
    user_id: str = Field(default="operator", min_length=1)


class ChatResponse(BaseModel):
    response_markdown: str
    session_id: UUID
    intent: str
    specialist: str
    confidence: str
    trace_id: str
    markdown_passes: bool | None = None
    summary: dict[str, Any] = Field(default_factory=dict)
    structured_output: dict[str, Any] = Field(default_factory=dict)


def _resolve_session_user(req: ChatRequest, request: Request) -> str:
    """Pull a user id off the request — session cookie > header > body.

    Raises 401 when the resolved identity is still the shared default
    "operator" placeholder with no explicit auth, to prevent all
    unauthenticated callers from sharing one session.
    """
    op = session_operator(request)
    if op:
        return op
    header = request.headers.get("X-Operator-Id") or request.headers.get("X-User")
    if header:
        return header
    if req.user_id == "operator":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": "auth_required", "hint": "provide X-Operator-Id header or session cookie"},
        )
    return req.user_id


async def _classify(req: ChatRequest) -> RoutedIntent:
    return await classify_intent(req.prompt, req.scope_devices)


async def _resolve_session(
    req: ChatRequest, user_id: str, tenant_id: str | None,
) -> ConversationSession:
    store = get_conversation_store()
    if req.session_id is not None:
        sess = await store.get(req.session_id)
        if sess is not None:
            return sess
    return await store.get_or_create(
        user_id=user_id,
        scope_devices=req.scope_devices,
        tab=req.tab,
        tenant_id=UUID(tenant_id) if tenant_id else None,
    )


def _resolve_agent(specialist: str) -> Any:
    """Look up the registered agent for a classifier specialist string."""
    agent_name = _SPECIALIST_TO_AGENT.get(specialist)
    if agent_name is None:
        raise HTTPException(
            500,
            {"error": "unknown_specialist", "specialist": specialist},
        )
    reg = get_registry()
    try:
        return reg.get(agent_name)
    except KeyError as exc:
        raise HTTPException(
            503,
            {
                "error": "specialist_not_registered",
                "agent_name": agent_name,
                "available": reg.names(),
            },
        ) from exc


@router.post("/chat", response_model=ChatResponse)
async def post_chat(req: ChatRequest, request: Request) -> ChatResponse:
    """Classify → dispatch → persist a multi-turn chat exchange."""
    tenant_id = getattr(request.state, "tenant_id", None)
    user_id = _resolve_session_user(req, request)
    trace_id = str(uuid.uuid4())

    routed = await _classify(req)
    log = logger.bind(
        process="agents",
        trace_id=trace_id,
        intent=routed.intent,
        specialist=routed.specialist,
        source=routed.source,
    )
    log.info("chat classified")

    session = await _resolve_session(req, user_id=user_id, tenant_id=tenant_id)
    store = get_conversation_store()
    await store.append_message(
        session.id,
        role="user",
        content=req.prompt,
        metadata={
            "intent": routed.intent,
            "specialist": routed.specialist,
            "scope_devices": req.scope_devices,
            "trace_id": trace_id,
        },
    )

    # If the caller didn't pass scope_devices in the body but the session
    # already has them, resume the locked scope.
    effective_scope = req.scope_devices or session.scope_devices

    agent = _resolve_agent(routed.specialist)

    # Build a direct-dispatch payload. The BusEvent topic field is set to
    # "chat.request" to distinguish it from bus-published events — this event
    # is never published on the bus; `dispatch()` treats it as a synchronous
    # call with the agent, not a fan-out to subscribers.
    payload: dict[str, Any] = {
        "prompt": req.prompt,
        "scope_devices": effective_scope,
        "tenant_id": tenant_id,
        "session_id": str(session.id),
        "trace_id": trace_id,
        "intent": routed.intent,
        "confidence": routed.confidence,
    }
    if req.reasoning_mode is not None:
        # D8 — BaseLLMAgent reads this from trigger_payload + threads it
        # into the tool loop's LiteLLM call so the proxy resolves to the
        # smaller / larger model alias.
        payload["reasoning_mode"] = req.reasoning_mode
    event = BusEvent(topic="chat.request", payload=payload)

    result = await dispatch(agent, event)

    md = result.markdown_response or _fallback_markdown(req, routed, result)
    md_passes_obj = result.summary.get("markdown_passes")
    md_passes = md_passes_obj if isinstance(md_passes_obj, bool) else None

    await store.append_message(
        session.id,
        role="assistant",
        content=md,
        metadata={
            "trace_id": trace_id,
            "confidence": result.confidence,
            "markdown_passes": md_passes,
        },
    )

    return ChatResponse(
        response_markdown=md,
        session_id=session.id,
        intent=routed.intent,
        specialist=routed.specialist,
        confidence=routed.confidence,
        trace_id=trace_id,
        markdown_passes=md_passes,
        summary={k: v for k, v in result.summary.items() if not isinstance(v, list)},
        structured_output=result.structured_output,
    )


def _fallback_markdown(
    req: ChatRequest, routed: RoutedIntent, result: Any,
) -> str:
    """Build a Markdown response when the agent failed to emit one.

    Always D7-compliant: includes `## Final Verdict` + `## Key Findings`
    so the chat-pane renderer + validator both accept it.
    """
    return (
        f"## Path Selection\n\n"
        f"- Intent: `{routed.intent}` ({routed.confidence})\n"
        f"- Specialist: `{routed.specialist}`\n"
        f"- Scope devices: {', '.join(f'`{d}`' for d in req.scope_devices) if req.scope_devices else '(none)'}\n\n"
        f"## Key Findings\n\n"
        f"- Agent run finished with status `{getattr(result, 'status', '?')}`.\n"
        f"- Markdown response not emitted; see structured_output for raw fields.\n\n"
        f"## Final Verdict\n\n"
        f"_Agent could not produce a Markdown response — falling back to a "
        f"structured stub. Re-run with `reasoning_mode='explainable'` for "
        f"longer-form output._"
    )


__all__ = ["router", "ChatRequest", "ChatResponse"]
