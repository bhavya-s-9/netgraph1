"""Chunk + embed `data/rag_sources/*.md` → upsert into pgvector.

Per `docs_netgraph/07-wiki_spec.md` § RAG ingest + § Embedding refresh
and `docs_netgraph/07-rag_corpus.md`.

Idempotent: each chunk is keyed by `(source_path, chunk_index)` with a
UNIQUE constraint; the content_hash short-circuits re-embedding when
the chunk didn't change.

Chunking strategy: split on heading boundaries first; if a heading
section is longer than `CHUNK_MAX_CHARS`, sub-split by paragraph.

Usage:
  python scripts/ingest_rag_docs.py            # ingest everything
  python scripts/ingest_rag_docs.py --dry-run  # show plan, no writes
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import psycopg
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Late imports so sys.path tweak takes effect.
from src.agents.embeddings import EMBEDDING_DIM, get_tvec_client  # noqa: E402
from src.common.config import settings  # noqa: E402

RAG_ROOT = ROOT / "data" / "rag_sources"

SOURCE_TYPE_BY_DIR: dict[str, str] = {
    "runbooks": "runbook",
    "rfc_summaries": "rfc",
    "vendor_docs": "vendor_doc",
    "sops": "sop",
    "cve_advisories": "cve",
}

CHUNK_MAX_CHARS = 1500
CHUNK_MIN_CHARS = 100

_HEADING_RE = re.compile(r"^#{1,6}\s+.*$", re.MULTILINE)


@dataclass(slots=True)
class Chunk:
    source_path: str
    source_type: str
    title: str
    chunk_index: int
    content: str
    content_hash: str
    metadata: dict[str, Any]


def _split_front_matter(text: str) -> tuple[dict, str]:
    if not text.startswith("---"):
        return {}, text
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}, text
    try:
        meta = yaml.safe_load(parts[1]) or {}
    except yaml.YAMLError:
        meta = {}
    if not isinstance(meta, dict):
        meta = {}
    return meta, parts[2]


def _split_on_headings(body: str) -> list[str]:
    lines = body.splitlines(keepends=True)
    sections: list[str] = []
    current: list[str] = []
    for ln in lines:
        if _HEADING_RE.match(ln) and current:
            sections.append("".join(current))
            current = [ln]
        else:
            current.append(ln)
    if current:
        sections.append("".join(current))
    return [s.strip() for s in sections if s.strip()]


def _sub_split(section: str, max_chars: int) -> list[str]:
    if len(section) <= max_chars:
        return [section]
    paras = re.split(r"\n\s*\n", section)
    out: list[str] = []
    buf = ""
    for p in paras:
        candidate = (buf + "\n\n" + p).strip() if buf else p
        if len(candidate) > max_chars and buf:
            out.append(buf.strip())
            buf = p
        else:
            buf = candidate
    if buf:
        out.append(buf.strip())
    return [c for c in out if c]


def chunk_markdown(text: str, *, title: str) -> list[str]:
    _meta, body = _split_front_matter(text)
    sections = _split_on_headings(body)
    out: list[str] = []
    for sec in sections:
        for sub in _sub_split(sec, CHUNK_MAX_CHARS):
            if len(sub) >= CHUNK_MIN_CHARS:
                out.append(f"# {title}\n\n{sub}")
    return out


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def build_chunks_for_file(path: Path) -> list[Chunk]:
    parent = path.parent.name
    source_type = SOURCE_TYPE_BY_DIR.get(parent)
    if source_type is None or path.name == "LICENSE.md":
        return []
    text = path.read_text(encoding="utf-8")
    meta, _body = _split_front_matter(text)
    title = str(meta.get("title") or path.stem.replace("_", " ").title())
    rel = path.relative_to(ROOT).as_posix()
    chunks = chunk_markdown(text, title=title)
    md = {"source_path": rel, "front_matter": meta}
    return [
        Chunk(
            source_path=rel,
            source_type=source_type,
            title=title,
            chunk_index=i,
            content=body,
            content_hash=_hash(body),
            metadata=md,
        )
        for i, body in enumerate(chunks)
    ]


def _to_vec_literal(v: list[float]) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in v) + "]"


async def upsert_chunks(chunks: list[Chunk]) -> tuple[int, int]:
    """Returns (inserted_or_updated, skipped_unchanged)."""
    if not chunks:
        return 0, 0
    client = get_tvec_client()
    inserted = skipped = 0
    async with await psycopg.AsyncConnection.connect(settings.postgres_dsn) as conn:
        async with conn.cursor() as cur:
            for batch_start in range(0, len(chunks), 32):
                batch = chunks[batch_start:batch_start + 32]
                placeholders = ",".join("(%s, %s)" for _ in batch)
                params: list[Any] = []
                for c in batch:
                    params.extend([c.source_path, c.chunk_index])
                await cur.execute(
                    f"SELECT source_path, chunk_index, content_hash "
                    f"FROM rag_documents WHERE (source_path, chunk_index) IN "
                    f"(VALUES {placeholders})",
                    params,
                )
                existing = {
                    (row[0], row[1]): row[2] for row in await cur.fetchall()
                }
                to_embed = [
                    c for c in batch
                    if existing.get((c.source_path, c.chunk_index)) != c.content_hash
                ]
                skipped += len(batch) - len(to_embed)
                if not to_embed:
                    continue
                vectors = client.encode_batch([c.content for c in to_embed])
                for c, vec in zip(to_embed, vectors, strict=True):
                    if len(vec) != EMBEDDING_DIM:
                        raise RuntimeError(
                            f"vector dim mismatch: {len(vec)} != {EMBEDDING_DIM}"
                        )
                    await cur.execute(
                        "INSERT INTO rag_documents "
                        "(source_type, source_path, title, chunk_index, content, "
                        " content_hash, metadata, embedding) "
                        f"VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, '{_to_vec_literal(vec)}'::vector) "
                        "ON CONFLICT (source_path, chunk_index) DO UPDATE SET "
                        "  source_type = EXCLUDED.source_type, "
                        "  title = EXCLUDED.title, "
                        "  content = EXCLUDED.content, "
                        "  content_hash = EXCLUDED.content_hash, "
                        "  metadata = EXCLUDED.metadata, "
                        "  embedding = EXCLUDED.embedding, "
                        "  ingested_at = now()",
                        (
                            c.source_type, c.source_path, c.title,
                            c.chunk_index, c.content, c.content_hash,
                            json.dumps(c.metadata, default=str),
                        ),
                    )
                    inserted += 1
            await conn.commit()
    return inserted, skipped


async def main_async(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    if not RAG_ROOT.exists():
        print(f"ERROR: {RAG_ROOT} does not exist")
        return 2

    files = sorted(p for p in RAG_ROOT.rglob("*.md") if p.is_file())
    all_chunks: list[Chunk] = []
    for f in files:
        all_chunks.extend(build_chunks_for_file(f))

    by_type: dict[str, int] = {}
    for c in all_chunks:
        by_type[c.source_type] = by_type.get(c.source_type, 0) + 1
    print(f"Files: {len(files)}; chunks: {len(all_chunks)}")
    for t, n in sorted(by_type.items()):
        print(f"  {t:14} {n:4d} chunks")
    if args.dry_run:
        print("(dry-run — no writes)")
        return 0

    inserted, skipped = await upsert_chunks(all_chunks)
    print(f"Inserted/updated: {inserted}; skipped unchanged: {skipped}")
    print(f"Backend: {get_tvec_client().backend}")
    return 0


def main(argv: list[str] | None = None) -> int:
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    return asyncio.run(main_async(argv))


if __name__ == "__main__":
    raise SystemExit(main())
