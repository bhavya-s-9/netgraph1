"""LLM client protocol + a deterministic stub for tests.

In v2 we never call a real LLM during unit tests — `StubLLM` plays back
scripted tool decisions so the loop is fully deterministic. v3 swap is a
litellm-backed client behind the same `LLMClient` protocol; nothing in the
tool-loop changes.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

Role = Literal["system", "user", "assistant", "tool"]


@dataclass(frozen=True, slots=True)
class Message:
    role: Role
    content: str
    tool_call_id: str | None = None
    name: str | None = None
    # When the assistant message represents a tool-call turn, this carries
    # the OpenAI-shape `tool_calls` list so the LLM adapter can rebuild
    # the structured wire shape. Without this we were sending the prior
    # assistant turn as plain text `[tool_call:NAME]` and the model
    # parroted it back as the final answer instead of the real Markdown.
    tool_calls: tuple[dict[str, Any], ...] | None = None


@dataclass(frozen=True, slots=True)
class ToolCall:
    name: str
    arguments: dict[str, Any]
    tool_call_id: str = ""


@dataclass(frozen=True, slots=True)
class FinalResponse:
    markdown: str
    abstain: bool = False
    abstain_reason: str | None = None


LLMDecision = ToolCall | FinalResponse


class LLMClient(Protocol):
    """v3 swap point. `complete` returns either a ToolCall or a FinalResponse."""

    def complete(
        self,
        messages: list[Message],
        tools: list[dict[str, Any]],
    ) -> LLMDecision: ...


@dataclass
class StubLLM:
    """Scripted LLM for deterministic agent tests.

    Pass either a list of explicit decisions or a generator (so tests can
    reference the agent's tool-result history before returning a decision).
    """

    script: list[LLMDecision] | Iterable[LLMDecision] = field(default_factory=list)
    _iter: Iterator[LLMDecision] | None = field(init=False, default=None)
    calls_seen: int = field(init=False, default=0)

    def __post_init__(self) -> None:
        self._iter = iter(self.script)

    def complete(
        self,
        messages: list[Message],
        tools: list[dict[str, Any]],
    ) -> LLMDecision:
        self.calls_seen += 1
        if self._iter is None:
            self._iter = iter(self.script)
        try:
            return next(self._iter)
        except StopIteration as err:
            raise RuntimeError(
                f"StubLLM script exhausted after {self.calls_seen} calls"
            ) from err


# ───────────────────────────── helpers for agents ─────────────────────────────


def parse_tool_call_from_text(text: str) -> ToolCall | None:
    """Lenient parser — looks for ```tool ... ``` blocks with JSON inside.

    Used by `LiteLLMClient.complete` when the model returns a tool call in
    free-form text instead of the structured tool-calls field. Cheap insurance
    against model formatting variance.
    """
    m = re.search(r"```(?:tool|tool_call)\s*\n?(.*?)```", text, re.DOTALL)
    if not m:
        return None
    blob = m.group(1).strip()
    try:
        payload = json.loads(blob)
    except json.JSONDecodeError:
        return None
    name = payload.get("name") or payload.get("tool")
    args = payload.get("arguments") or payload.get("args") or {}
    if not isinstance(name, str) or not isinstance(args, dict):
        return None
    return ToolCall(name=name, arguments=args)
