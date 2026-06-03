"""RAG corpus retrieval — pgvector-backed (Iter 7)."""

from __future__ import annotations

from typing import Any

from src.agents.llm.loop import ToolBinding
from src.agents.llm.schema import build_tool_decl
from src.agents.wiki.retrieval import retrieve_rag


async def rag_retrieve(
    query: str,
    k: int = 5,
    *,
    source_types: list[str] | None = None,
    scope_devices: list[str] | None = None,
) -> dict[str, Any]:
    """Top-K RAG documents (RFCs, vendor SR Config Guides, SOPs, CVEs,
    SR runbooks) ranked by cosine similarity."""
    del scope_devices
    try:
        hits = await retrieve_rag(query, k=k, source_types=source_types)
    except Exception as exc:  # noqa: BLE001
        return {"documents": [], "error": str(exc)}
    return {"documents": hits, "count": len(hits)}


RAG_TOOLS: dict[str, ToolBinding] = {
    "rag.retrieve": ToolBinding(
        name="rag.retrieve",
        impl=rag_retrieve,
        declaration=build_tool_decl(
            name="rag.retrieve",
            description=(
                "Top-K RAG documents (RFCs, vendor SR Config Guides, "
                "SOPs, CVE advisories, SR runbooks)."
            ),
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


__all__ = ["RAG_TOOLS", "rag_retrieve"]
