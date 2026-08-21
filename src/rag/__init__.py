"""RAG (retrieval-augmented generation) layer.

Builds an offline index over the doc corpus in `data/rag_sources/` (runbooks,
RFC summaries, SOPs, vendor docs, CVE advisories) and exposes a runtime
`search()` function used by the `rag.search` tool.

Prefers local sentence-transformers embeddings (`all-MiniLM-L6-v2`); falls back
to a lightweight in-house BM25 scorer when the embedding backend or its weights
are unavailable. Both backends share the same on-disk index format so the
runtime doesn't care which was used to build it.
"""
