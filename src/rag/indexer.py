"""Offline RAG index builder.

Walks `data/rag_sources/{runbooks,rfc_summaries,sops,vendor_docs,cve_advisories}/*.md`,
chunks each doc into ~800-char windows with 100-char overlap, embeds them with a
local sentence-transformers model (`all-MiniLM-L6-v2` — small, no network needed)
and writes the index to `data/manifest/rag_index/`.

If sentence-transformers or its weights aren't available at build time, the
indexer falls back to lexical-only mode: `embedding` is left as `null` on each
chunk and the runtime scorer uses BM25 over the same chunks.

Chunk IDs are content hashes (first 16 hex chars of sha256 over source_path +
chunk text), so IDs are stable across rebuilds — agents can reference a chunk
across sessions and it'll still resolve as long as the underlying text hasn't
changed.

CLI:
    python -m src.rag.indexer
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

FOLDERS = ("runbooks", "rfc_summaries", "sops", "vendor_docs", "cve_advisories")

CHUNK_CHARS = 800
CHUNK_OVERLAP = 100
DEFAULT_MODEL = "all-MiniLM-L6-v2"

_REPO_ROOT = Path(__file__).resolve().parents[2]
SOURCES_DIR = _REPO_ROOT / "data" / "rag_sources"
INDEX_DIR = _REPO_ROOT / "data" / "manifest" / "rag_index"
CHUNKS_PATH = INDEX_DIR / "chunks.jsonl"
METADATA_PATH = INDEX_DIR / "metadata.json"


@dataclass(frozen=True, slots=True)
class Chunk:
    chunk_id: str
    source_path: str  # POSIX-style repo-relative path
    folder: str
    title: str
    text: str


# ─────────────────────────── discovery + chunking ──────────────────────────────


def _iter_source_files() -> Iterable[Path]:
    for folder in FOLDERS:
        folder_dir = SOURCES_DIR / folder
        if not folder_dir.exists():
            continue
        for path in sorted(folder_dir.glob("*.md")):
            yield path


def _extract_title(text: str, fallback: str) -> str:
    """Prefer YAML front-matter `title:`; else the first `# ` heading; else filename."""
    fm_match = re.match(r"^---\s*\n(.*?)\n---\s*\n", text, re.DOTALL)
    if fm_match:
        for line in fm_match.group(1).splitlines():
            if line.lower().startswith("title:"):
                return line.split(":", 1)[1].strip().strip('"').strip("'")
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("# "):
            return stripped[2:].strip()
    return fallback


def _strip_frontmatter(text: str) -> str:
    return re.sub(r"^---\s*\n.*?\n---\s*\n", "", text, count=1, flags=re.DOTALL)


def _chunk_text(text: str) -> list[str]:
    """Sliding window over cleaned text. Whitespace-normalised so chunk sizes
    are stable across editor line-endings."""
    normalised = re.sub(r"[ \t]+", " ", text).strip()
    if not normalised:
        return []
    if len(normalised) <= CHUNK_CHARS:
        return [normalised]
    chunks: list[str] = []
    step = CHUNK_CHARS - CHUNK_OVERLAP
    for start in range(0, len(normalised), step):
        piece = normalised[start : start + CHUNK_CHARS].strip()
        if piece:
            chunks.append(piece)
        if start + CHUNK_CHARS >= len(normalised):
            break
    return chunks


def _chunk_id(source_rel: str, text: str) -> str:
    h = hashlib.sha256()
    h.update(source_rel.encode("utf-8"))
    h.update(b"\0")
    h.update(text.encode("utf-8"))
    return h.hexdigest()[:16]


def build_chunks() -> list[Chunk]:
    chunks: list[Chunk] = []
    for path in _iter_source_files():
        raw = path.read_text(encoding="utf-8")
        title = _extract_title(raw, path.stem)
        body = _strip_frontmatter(raw)
        rel_posix = path.relative_to(_REPO_ROOT).as_posix()
        folder = path.parent.name
        for piece in _chunk_text(body):
            cid = _chunk_id(rel_posix, piece)
            chunks.append(
                Chunk(
                    chunk_id=cid,
                    source_path=rel_posix,
                    folder=folder,
                    title=title,
                    text=piece,
                )
            )
    return chunks


# ────────────────────────────── embedding ──────────────────────────────────────


def _try_load_embedder(model_name: str = DEFAULT_MODEL) -> object | None:
    """Return a sentence-transformers model if importable AND loadable, else None."""
    try:
        from sentence_transformers import SentenceTransformer  # type: ignore[import-not-found]
    except Exception:
        return None
    try:
        return SentenceTransformer(model_name)
    except Exception:
        return None


def _embed_all(model: object, texts: list[str]) -> list[list[float]]:
    # Batch encode; convert to plain Python lists for JSON serialisation.
    vectors = model.encode(  # type: ignore[attr-defined]
        texts,
        batch_size=32,
        show_progress_bar=False,
        normalize_embeddings=True,
    )
    return [list(map(float, v)) for v in vectors]


# ─────────────────────────────── writer ────────────────────────────────────────


def build_index(*, model_name: str = DEFAULT_MODEL) -> dict[str, object]:
    """Build the index end-to-end. Returns a summary dict for CLI logging."""
    started = time.time()
    chunks = build_chunks()
    if not chunks:
        raise RuntimeError(f"no source docs found under {SOURCES_DIR}")

    embedder = _try_load_embedder(model_name)
    used_model: str | None = None
    dims: int | None = None
    embeddings: list[list[float] | None]
    if embedder is not None:
        vectors = _embed_all(embedder, [c.text for c in chunks])
        embeddings = list(vectors)
        used_model = model_name
        dims = len(vectors[0]) if vectors else 0
    else:
        embeddings = [None] * len(chunks)

    INDEX_DIR.mkdir(parents=True, exist_ok=True)
    with CHUNKS_PATH.open("w", encoding="utf-8") as f:
        for chunk, emb in zip(chunks, embeddings, strict=True):
            row = {
                "chunk_id": chunk.chunk_id,
                "source_path": chunk.source_path,
                "folder": chunk.folder,
                "title": chunk.title,
                "text": chunk.text,
                "embedding": emb,
            }
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    n_docs = len({c.source_path for c in chunks})
    metadata = {
        "n_chunks": len(chunks),
        "n_docs": n_docs,
        "model": used_model,  # None -> BM25 fallback at runtime
        "dims": dims,
        "built_at": datetime.now(UTC).isoformat(),
        "chunk_chars": CHUNK_CHARS,
        "chunk_overlap": CHUNK_OVERLAP,
        "folders": list(FOLDERS),
    }
    METADATA_PATH.write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    metadata["elapsed_seconds"] = round(time.time() - started, 2)
    return metadata


# ──────────────────────────────── CLI ──────────────────────────────────────────


def main() -> None:
    summary = build_index()
    backend = summary["model"] or "BM25-lexical-fallback"
    print(
        f"[rag.indexer] built index: {summary['n_chunks']} chunks from "
        f"{summary['n_docs']} docs in {summary['elapsed_seconds']}s "
        f"(backend={backend}, dims={summary['dims']})"
    )
    print(f"[rag.indexer] wrote {CHUNKS_PATH}")
    print(f"[rag.indexer] wrote {METADATA_PATH}")


if __name__ == "__main__":
    main()
