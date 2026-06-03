"""LLM client + tool-loop primitives for the Agents process.

Public surface used by every agent under `src/agents/<name>/`.

D7 + D8 NetoAI parity fold-ins (2026-06-01):
- `markdown_validator.validate_markdown` enforces NetoAI long-form shape
- `client.ReasoningMode` switches between "concise" and "explainable"
  model aliases per the D8 model picker
"""

from __future__ import annotations

from src.agents.llm.client import (
    LLMClient,
    LLMError,
    LLMResponse,
    ReasoningMode,
    get_client,
    reset_client,
)
from src.agents.llm.markdown_validator import MarkdownReport, validate_markdown
from src.agents.llm.schema import TOOL_CALL_ENVELOPE_SCHEMA, build_tool_decl
from src.agents.llm.loop import (
    ToolBinding,
    ToolImpl,
    ToolLoopExhausted,
    ToolLoopResult,
    UnknownToolError,
    tool_loop,
)

__all__ = [
    "LLMClient",
    "LLMError",
    "LLMResponse",
    "MarkdownReport",
    "ReasoningMode",
    "TOOL_CALL_ENVELOPE_SCHEMA",
    "ToolBinding",
    "ToolImpl",
    "ToolLoopExhausted",
    "ToolLoopResult",
    "UnknownToolError",
    "build_tool_decl",
    "get_client",
    "reset_client",
    "tool_loop",
    "validate_markdown",
]
