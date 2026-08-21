"""Tool definition + registry.

A `Tool` wraps a Python callable with the metadata the LLM needs to decide
when to call it: name, description, parameter schema. The registry holds the
catalog the LLM sees in each turn.

In v2 tool callables are in-process Python functions (call the solver / twin
store directly). In v3 they become httpx calls behind the same protocol —
the tool catalog the LLM consumes is identical either way.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class Tool:
    name: str
    description: str
    parameters_schema: dict[str, Any]   # JSON Schema-ish
    handler: Callable[[dict[str, Any]], dict[str, Any]]
    mandatory: bool = False              # if True, agent must call before final response
    # Audit 3.3: conditional / dynamic mandatory. When THIS tool returns
    # with a `arms_mandatory` key in its result dict, the BaseAgent adds
    # the listed tools to `mandatory_pending`. Example:
    # `lock_manager.try_acquire` returns
    # `{"granted": True, "arms_mandatory": ["changes.emit_intent_and_ticket"]}`
    # — the emit tool then becomes mandatory until called. If the agent
    # finals without calling it, the run abstains (lock-leak protection).
    # Static `mandatory=True` stays for tools that are ALWAYS required
    # (e.g. service.lookup, schrems_check).

    def as_openai_tool(self) -> dict[str, Any]:
        """OpenAI / litellm tool-call shape — what the LLM sees."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters_schema,
            },
        }


@dataclass
class ToolRegistry:
    _tools: dict[str, Tool] = field(default_factory=dict)

    def register(self, tool: Tool) -> None:
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def names(self) -> list[str]:
        return sorted(self._tools)

    def mandatory_names(self) -> list[str]:
        return sorted(n for n, t in self._tools.items() if t.mandatory)

    def as_openai_tools(self) -> list[dict[str, Any]]:
        return [t.as_openai_tool() for t in self._tools.values()]

    def call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        tool = self._tools.get(name)
        if tool is None:
            raise KeyError(f"unknown tool {name!r}")
        result = tool.handler(arguments)
        if not isinstance(result, dict):
            raise TypeError(
                f"tool {name!r} returned {type(result).__name__}, expected dict"
            )
        return result
