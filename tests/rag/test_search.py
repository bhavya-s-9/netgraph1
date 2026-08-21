"""Smoke tests for the RAG index + search layer.

Covers:
  * indexer builds chunks from all five folders and writes both output files;
  * `search("BGP session down")` surfaces the BGP runbook or RFC 4271 in top-3;
  * folder filter narrows results;
  * `rag.search` tool wrapper returns a well-shaped dict;
  * chunk IDs are stable across rebuilds (same content -> same id).

Works with EITHER the dense sentence-transformers backend OR the BM25 fallback --
the assertions are backend-agnostic.
"""

from __future__ import annotations

from src.agents._base.common_tools import rag_search_tool
from src.rag import search as search_module
from src.rag.indexer import (
    CHUNKS_PATH,
    METADATA_PATH,
    FOLDERS,
    build_chunks,
    build_index,
)


def _rebuild_and_reset() -> None:
    """Ensure the on-disk index and in-memory cache are fresh."""
    build_index()
    search_module._reset_cache_for_tests()  # noqa: SLF001


def test_indexer_builds_all_folders() -> None:
    build_index()
    assert CHUNKS_PATH.exists()
    assert METADATA_PATH.exists()
    chunks = build_chunks()
    assert chunks, "expected at least one chunk"
    covered = {c.folder for c in chunks}
    # Every folder that exists on disk should be represented.
    for folder in FOLDERS:
        # (a source_dir may be empty in unusual dev checkouts, but the shipped
        # tree has all five populated).
        assert folder in covered, f"folder {folder} produced no chunks"


def test_bgp_query_surfaces_bgp_docs_in_top_3() -> None:
    _rebuild_and_reset()
    hits = search_module.search("BGP session down", top_k=3)
    assert hits, "expected at least one hit for BGP query"
    sources = [h.source_path.lower() for h in hits]
    assert any(
        "bgp_session_troubleshooting" in s or "rfc4271" in s for s in sources
    ), f"expected BGP runbook or RFC 4271 in top-3, got: {sources}"


def test_folder_filter_narrows_results() -> None:
    _rebuild_and_reset()
    hits = search_module.search("BGP session down", top_k=5, folder="runbooks")
    assert hits, "expected runbook hits for BGP query with folder filter"
    for h in hits:
        assert h.folder == "runbooks"


def test_rag_search_tool_shape() -> None:
    _rebuild_and_reset()
    tool = rag_search_tool()
    result = tool.handler({"query": "BGP session down", "top_k": 3})
    assert "hits" in result
    assert result["n_hits"] == len(result["hits"])
    if result["hits"]:
        hit = result["hits"][0]
        for key in ("chunk_id", "source_path", "folder", "title", "text", "score"):
            assert key in hit, f"missing {key} in hit shape"


def test_rag_search_tool_rejects_unknown_folder() -> None:
    tool = rag_search_tool()
    result = tool.handler({"query": "anything", "folder": "not_a_folder"})
    assert result["error"] == "unknown_folder"
    assert result["hits"] == []


def test_chunk_ids_stable_across_rebuilds() -> None:
    first = {c.chunk_id: c.source_path for c in build_chunks()}
    second = {c.chunk_id: c.source_path for c in build_chunks()}
    assert first == second
