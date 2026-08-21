"""LiteLLM-backed `LLMClient` — the real-LLM swap-in for the agent loop.

LiteLLM is a thin shim across OpenAI / Anthropic / Azure / Bedrock / etc.;
it reads the provider's API key from the env var the provider expects
(`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, ...). We just have to translate
the agent's `Message` / `ToolCall` / `FinalResponse` types to/from the
OpenAI tool-call wire shape that LiteLLM speaks.

Configure with:
    NETGRAPH_LITELLM_MODEL=anthropic/claude-opus-4-7  (or openai/gpt-4o, etc.)
    ANTHROPIC_API_KEY=sk-...                          (per-provider)

The orchestrator auto-wires this via `_maybe_init_litellm()` at startup.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from src.agents._base.llm import (
    FinalResponse,
    LLMDecision,
    Message,
    ToolCall,
)


def _message_to_openai(m: Message) -> dict[str, Any]:
    """Translate our Message to the OpenAI chat-completion shape.

    Assistant messages that triggered tool calls MUST emit `tool_calls`
    in the structured array shape -- not a `[tool_call:NAME]` text
    placeholder. If we sent the placeholder, the model would read its
    own prior turn as plain text and parrot it back as the final answer.
    """
    if m.role == "assistant" and m.tool_calls:
        # OpenAI requires `content` to be null (or absent) when
        # `tool_calls` is present.
        return {
            "role": "assistant",
            "content": m.content or None,
            "tool_calls": list(m.tool_calls),
        }
    base: dict[str, Any] = {"role": m.role, "content": m.content}
    if m.role == "tool":
        # Tool result message -- must reference the tool_call_id that
        # invoked the tool. `name` is the tool name.
        base["tool_call_id"] = m.tool_call_id or ""
        if m.name:
            base["name"] = m.name
    return base


@dataclass
class LiteLLMClient:
    """Real LLM client. Calls `litellm.completion(...)` per turn.

    `api_base` + `api_key` are passed per-call to LiteLLM so an internal
    OpenAI-compatible proxy (Orange's `internal-llm-lab` for example)
    routes correctly instead of LiteLLM trying to reach the public
    provider endpoint with the wrong credentials."""

    model: str
    temperature: float = 0.1
    # 4096 leaves room for the enriched Feasibility Agent template (8 sections,
    # multi-column path table, prose descriptions per section). Previous 2048
    # cap truncated responses mid-Schrems on 2026-08-06.
    max_tokens: int = 4096
    api_base: str | None = None
    api_key: str | None = None

    def complete(  # noqa: PLR0911
        self,
        messages: list[Message],
        tools: list[dict[str, Any]],
    ) -> LLMDecision:
        # Local import -- litellm is heavy + only needed at call time.
        import litellm

        oai_messages = [_message_to_openai(m) for m in messages]
        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": oai_messages,
            "tools": tools or None,
            "tool_choice": "auto" if tools else None,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
        }
        if self.api_base:
            kwargs["api_base"] = self.api_base
        if self.api_key:
            kwargs["api_key"] = self.api_key
        try:
            resp = litellm.completion(**kwargs)
        except Exception as e:  # noqa: BLE001 — surface as abstain, not crash
            return FinalResponse(
                markdown=f"_LLM call failed: {type(e).__name__}: {e}_",
                abstain=True,
                abstain_reason="llm_call_failed",
            )

        # LiteLLM normalises to OpenAI shape: `choices[0].message.{content,tool_calls}`.
        try:
            choice = resp["choices"][0]
            msg = choice["message"]
        except (KeyError, IndexError, TypeError):
            return FinalResponse(
                markdown="_LLM returned no choices_",
                abstain=True,
                abstain_reason="llm_empty_response",
            )

        tool_calls = msg.get("tool_calls") if isinstance(msg, dict) else getattr(msg, "tool_calls", None)
        if tool_calls:
            # Take the first tool call — agent loop processes one per turn.
            first = tool_calls[0]
            fn = first.get("function") if isinstance(first, dict) else getattr(first, "function", None)
            if fn is None:
                return FinalResponse(
                    markdown="_LLM emitted malformed tool call_",
                    abstain=True, abstain_reason="llm_bad_tool_call",
                )
            name = fn.get("name") if isinstance(fn, dict) else getattr(fn, "name", None)
            raw_args = fn.get("arguments") if isinstance(fn, dict) else getattr(fn, "arguments", None)
            try:
                args = json.loads(raw_args) if isinstance(raw_args, str) else (raw_args or {})
            except (ValueError, TypeError):
                args = {}
            tool_call_id = first.get("id") if isinstance(first, dict) else getattr(first, "id", "")
            return ToolCall(
                name=str(name or ""),
                arguments=args,
                tool_call_id=str(tool_call_id or ""),
            )

        content = msg.get("content") if isinstance(msg, dict) else getattr(msg, "content", None)
        markdown = (content or "").strip()
        if not markdown:
            return FinalResponse(
                markdown="_LLM returned empty content_",
                abstain=True, abstain_reason="llm_empty_content",
            )
        return FinalResponse(markdown=markdown)
