"""Runtime RAG retrieval.

Loads `data/manifest/rag_index/chunks.jsonl` once on first `search()` call
(module-level cache) and answers queries via:

  * cosine similarity over sentence-transformers embeddings when the index
    was built with an embedder AND the same model is available at runtime;
  * a small in-house BM25 lexical scorer otherwise (no external dep).

The same interface is exposed in both modes so callers don't care.

The index is auto-built on first use if it doesn't already exist -- keeps the
smoke test self-bootstrapping without a separate `uv run python -m src.rag.indexer`
step in CI.
"""

from __future__ import annotations

import json
import math
import re
import threading
from collections import Counter
from dataclasses import dataclass
from typing import Any

from src.rag.indexer import (
    CHUNKS_PATH,
    METADATA_PATH,
    build_index,
)

_TOKEN_RE = re.compile(r"[a-z0-9]+")


@dataclass(frozen=True, slots=True)
class SearchHit:
    chunk_id: str
    source_path: str
    folder: str
    title: str
    text: str
    score: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "chunk_id": self.chunk_id,
            "source_path": self.source_path,
            "folder": self.folder,
            "title": self.title,
            "text": self.text,
            "score": round(self.score, 4),
        }


# ─────────────────────────── index cache (lazy) ────────────────────────────────


_lock = threading.Lock()
_loaded = False
_chunks: list[dict[str, Any]] = []
_metadata: dict[str, Any] = {}
_embedder: object | None = None
_embed_matrix: Any | None = None  # numpy array when embeddings backend live
_bm25: _BM25 | None = None


def _tokenise(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


class _BM25:
    """Tiny standalone BM25 (Okapi). Avoids adding rank_bm25 as a hard dep for
    34 docs / a few hundred chunks."""

    __slots__ = ("k1", "b", "avgdl", "doc_lens", "doc_tfs", "df", "n_docs", "idf")

    def __init__(self, corpus_tokens: list[list[str]], k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self.n_docs = len(corpus_tokens)
        self.doc_lens = [len(toks) for toks in corpus_tokens]
        self.avgdl = (sum(self.doc_lens) / self.n_docs) if self.n_docs else 0.0
        self.doc_tfs: list[Counter[str]] = [Counter(toks) for toks in corpus_tokens]
        self.df: Counter[str] = Counter()
        for tfs in self.doc_tfs:
            for term in tfs:
                self.df[term] += 1
        self.idf: dict[str, float] = {
            term: math.log(1 + (self.n_docs - df + 0.5) / (df + 0.5))
            for term, df in self.df.items()
        }

    def score(self, query_tokens: list[str]) -> list[float]:
        scores = [0.0] * self.n_docs
        for term in query_tokens:
            idf = self.idf.get(term)
            if idf is None:
                continue
            for i, tfs in enumerate(self.doc_tfs):
                tf = tfs.get(term, 0)
                if tf == 0:
                    continue
                dl = self.doc_lens[i]
                denom = tf + self.k1 * (1 - self.b + self.b * dl / (self.avgdl or 1))
                scores[i] += idf * (tf * (self.k1 + 1)) / (denom or 1)
        return scores


def _try_load_embedder(model_name: str) -> object | None:
    try:
        from sentence_transformers import SentenceTransformer  # type: ignore[import-not-found]
    except Exception:
        return None
    try:
        return SentenceTransformer(model_name)
    except Exception:
        return None


def _load() -> None:
    """Populate module-level cache. Idempotent + thread-safe."""
    global _loaded, _chunks, _metadata, _embedder, _embed_matrix, _bm25
    if _loaded:
        return
    with _lock:
        if _loaded:
            return
        if not CHUNKS_PATH.exists() or not METADATA_PATH.exists():
            # First-run bootstrap. Idempotent, safe to invoke from tests.
            build_index()

        _metadata = json.loads(METADATA_PATH.read_text(encoding="utf-8"))
        rows: list[dict[str, Any]] = []
        with CHUNKS_PATH.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    rows.append(json.loads(line))
        _chunks = rows

        model_name = _metadata.get("model")
        embedder: object | None = None
        matrix: Any | None = None
        if model_name:
            embedder = _try_load_embedder(str(model_name))
            if embedder is not None and rows and rows[0].get("embedding") is not None:
                try:
                    import numpy as np  # type: ignore[import-not-found]

                    matrix = np.asarray(
                        [row["embedding"] for row in rows], dtype="float32"
                    )
                except Exception:
                    embedder = None
                    matrix = None
        _embedder = embedder
        _embed_matrix = matrix
        if embedder is None or matrix is None:
            _bm25 = _BM25([_tokenise(row["text"]) for row in rows])
        else:
            _bm25 = None
        _loaded = True


def _reset_cache_for_tests() -> None:
    """Force re-load. Only used from tests that mutate the index on disk."""
    global _loaded, _chunks, _metadata, _embedder, _embed_matrix, _bm25
    with _lock:
        _loaded = False
        _chunks = []
        _metadata = {}
        _embedder = None
        _embed_matrix = None
        _bm25 = None


# ────────────────────────────── public API ─────────────────────────────────────


def search(
    query: str,
    top_k: int = 5,
    folder: str | None = None,
) -> list[SearchHit]:
    """Return top-k matching chunks. Filters by folder first (if given) then
    scores. Empty query -> empty result."""
    if not query or not query.strip():
        return []
    _load()

    # Folder filter -> operate on a slice of chunks with a matching row-index map.
    if folder:
        indices = [i for i, row in enumerate(_chunks) if row["folder"] == folder]
    else:
        indices = list(range(len(_chunks)))
    if not indices:
        return []

    if _embedder is not None and _embed_matrix is not None:
        scores = _score_dense(query, indices)
    else:
        scores = _score_bm25(query, indices)

    # Top-k by score, keeping only positives (BM25 can produce 0s for
    # unmatched queries; dense cosine can be near-0 too).
    ranked = sorted(scores, key=lambda t: t[1], reverse=True)[:top_k]
    hits: list[SearchHit] = []
    for idx, score in ranked:
        if score <= 0.0:
            continue
        row = _chunks[idx]
        hits.append(
            SearchHit(
                chunk_id=row["chunk_id"],
                source_path=row["source_path"],
                folder=row["folder"],
                title=row["title"],
                text=row["text"],
                score=float(score),
            )
        )
    return hits


def _score_dense(query: str, indices: list[int]) -> list[tuple[int, float]]:
    import numpy as np  # type: ignore[import-not-found]

    assert _embedder is not None and _embed_matrix is not None
    q_vec = _embedder.encode(  # type: ignore[attr-defined]
        [query], normalize_embeddings=True, show_progress_bar=False
    )
    q = np.asarray(q_vec, dtype="float32")[0]
    sub = _embed_matrix[indices]  # type: ignore[index]
    # Embeddings are already L2-normalised -> dot product = cosine similarity.
    sims = sub @ q
    return [(indices[i], float(sims[i])) for i in range(len(indices))]


def _score_bm25(query: str, indices: list[int]) -> list[tuple[int, float]]:
    assert _bm25 is not None
    q_toks = _tokenise(query)
    all_scores = _bm25.score(q_toks)
    return [(i, all_scores[i]) for i in indices]


def index_metadata() -> dict[str, Any]:
    """Expose the on-disk metadata (n_chunks, backend model, built_at, ...)."""
    _load()
    return dict(_metadata)
