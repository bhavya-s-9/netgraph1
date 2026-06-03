"""Wiki retrieval tool.

Iter 7 wires the real pgvector-backed retrieval. The tool runs inside
the same Agents process as the route, so we call the helper directly
rather than round-tripping through HTTP.
"""

from __future__ import annotations

from typing import Any

from src.agents.llm.loop import ToolBinding
from src.agents.llm.schema import build_tool_decl
from src.agents.wiki.retrieval import retrieve_wiki


async def wiki_retrieve(
    query: str,
    k: int = 5,
    *,
    page_kinds: list[str] | None = None,
    scope_devices: list[str] | None = None,
) -> dict[str, Any]:
    """Top-K wiki pages by symptom similarity (pgvector + T-VEC).

    `scope_devices` is accepted for D5 uniformity but not used —
    wiki retrieval is per-symptom not per-device. The retrieved
    pages may then be filtered downstream by the agent if needed.
    """
    del scope_devices
    try:
        hits = await retrieve_wiki(query, k=k, page_kinds=page_kinds)
    except Exception as exc:  # noqa: BLE001
        # Fail-soft so the agent tool loop doesn't hard-crash on a
        # cold pgvector / unindexed wiki.
        return {"pages": [], "error": str(exc)}
    return {"pages": hits, "count": len(hits)}


WIKI_TOOLS: dict[str, ToolBinding] = {
    "wiki.retrieve": ToolBinding(
        name="wiki.retrieve",
        impl=wiki_retrieve,
        declaration=build_tool_decl(
            name="wiki.retrieve",
            description="Top-K case-wiki pages by symptom similarity.",
            parameters={
                "type": "object",
                "additionalProperties": False,
                "required": ["query"],
                "properties": {
                    "query": {"type": "string"},
                    "k": {"type": "integer", "minimum": 1, "maximum": 20, "default": 5},
                },
            },
        ),
    ),
}


__all__ = ["WIKI_TOOLS", "wiki_retrieve"]
