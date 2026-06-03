"""JSON-schema envelope for LLM tool calls.

Per `docs_netgraph/06-agent_orchestration.md` § "Tool-call protocol":

```json
{
  "tool_calls": [
    {"id": "call_001", "name": "twin.get_neighbors", "arguments": {...}}
  ],
  "final_output": null
}
```

Or, when reasoning is complete:

```json
{
  "tool_calls": [],
  "final_output": { ...agent-specific schema... }
}
```

The schema is flattened into each system prompt at agent startup.
"""

from __future__ import annotations

from typing import Any

# Top-level envelope. `final_output.type` is left as `object` because
# every agent attaches its own schema (loaded from prompts/<agent>/v1_schema.json).
TOOL_CALL_ENVELOPE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["tool_calls", "final_output"],
    "properties": {
        "tool_calls": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["id", "name", "arguments"],
                "properties": {
                    "id": {"type": "string", "minLength": 1},
                    "name": {"type": "string", "minLength": 1},
                    "arguments": {"type": "object"},
                },
            },
        },
        "final_output": {
            # Either an agent-specific object or null while still tool-calling.
            "anyOf": [
                {"type": "object"},
                {"type": "null"},
            ],
        },
    },
}


def build_tool_decl(*, name: str, description: str, parameters: dict[str, Any]) -> dict[str, Any]:
    """Build one tool declaration for the system prompt `tools` block.

    Mirrors the OpenAI function-tool shape so any OpenAI-compatible
    LiteLLM backend understands it.
    """
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": parameters,
        },
    }


__all__ = ["TOOL_CALL_ENVELOPE_SCHEMA", "build_tool_decl"]
