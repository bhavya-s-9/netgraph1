"""Wiki writer — commit + embedding refresh.

Per `docs_netgraph/07-wiki_spec.md` § Commit workflow + § Embedding
refresh.

Iter 7.6 surface: pure-Python git via subprocess (gitpython would work
too; we avoid the extra dep). The writer is called by the Wiki
Maintainer Agent's `post_validate` hook only when the promotion gate
passes.

Embedding refresh: after `git commit`, we re-embed every touched page
and upsert into `wiki_embeddings` so retrieval reflects the new state
without waiting for the weekly lint pass.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

from scripts.seed_wiki import _body_for_embedding, _split_front_matter  # noqa: PLC0415
from src.agents.embeddings import EMBEDDING_DIM, get_tvec_client
from src.common.config import settings
from src.common.logging import logger
from src.twin.store.postgres_client import get_pg

# Prevent concurrent lint + close commits racing on git index.
_COMMIT_LOCK = asyncio.Lock()

ROOT = Path(__file__).resolve().parents[3]
WIKI_DIR = ROOT / "wiki"
AUTHOR_NAME = "wiki-maintainer"
AUTHOR_EMAIL = "agent@netgraph.local"


def _git(args: list[str]) -> str:
    """Run a git command in the wiki dir. Returns stdout."""
    result = subprocess.run(
        ["git", *args],
        cwd=str(WIKI_DIR), capture_output=True, text=True, check=False,
    )
    if result.returncode != 0:
        msg = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(f"git {' '.join(args)} failed: {msg}")
    return result.stdout.strip()


def write_pages(pages: dict[str, str]) -> list[str]:
    """Write `pages` (rel_path → body) into wiki/. Returns rel paths actually changed."""
    changed: list[str] = []
    for rel, body in pages.items():
        dst = WIKI_DIR / rel
        if dst.exists() and dst.read_text(encoding="utf-8") == body:
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(body, encoding="utf-8")
        changed.append(rel)
    return changed


async def commit_pages(message: str) -> str | None:
    """Stage dirty wiki files + commit with the wiki-maintainer author.

    Returns the new commit SHA, or None if there's nothing to commit.
    Lock prevents concurrent lint and close-situation commits from racing
    on the git index.
    """
    async with _COMMIT_LOCK:
        return await asyncio.to_thread(_commit_pages_blocking, message)


def _commit_pages_blocking(message: str) -> str | None:
    if not (WIKI_DIR / ".git").exists():
        raise RuntimeError(
            f"wiki dir {WIKI_DIR} is not a git repo. "
            "Run `python scripts/seed_wiki.py` first."
        )
    status = _git(["status", "--porcelain"])
    if not status:
        return None
    # Stage only the specific files git reports as changed — avoids accidentally
    # sweeping untracked sensitive files that `git add -A` would include.
    for line in status.splitlines():
        file_path = line[3:].strip()
        if file_path:
            _git(["add", "--", file_path])
    _git([
        "-c", f"user.name={AUTHOR_NAME}",
        "-c", f"user.email={AUTHOR_EMAIL}",
        "commit", "-m", message,
    ])
    return _git(["rev-parse", "HEAD"])


def _to_vec_literal(v: list[float]) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in v) + "]"


async def refresh_embeddings(
    rel_paths: list[str],
    *,
    page_kind_hint: dict[str, str] | None = None,
) -> int:
    """Re-embed the listed wiki pages + upsert.

    Returns count of upserted rows.
    """
    if not rel_paths:
        return 0
    client = get_tvec_client()
    inserted = 0
    page_kind_hint = page_kind_hint or {}
    pg = get_pg()
    async with pg.conn() as conn, conn.cursor() as cur:
            for rel in rel_paths:
                path = WIKI_DIR / rel
                if not path.exists():
                    continue
                text = path.read_text(encoding="utf-8")
                meta, body = _split_front_matter(text)
                body_for_embed = _body_for_embedding(meta, body)
                title = str(
                    meta.get("title")
                    or path.stem.replace("_", " ").title()
                )
                page_id = hashlib.blake2b(
                    rel.encode("utf-8"), digest_size=8,
                ).hexdigest()
                content_hash = hashlib.sha256(
                    body_for_embed.encode("utf-8"),
                ).hexdigest()
                vec = await asyncio.to_thread(client.encode, body_for_embed)
                if len(vec) != EMBEDDING_DIM:
                    raise RuntimeError(
                        f"vector dim {len(vec)} != {EMBEDDING_DIM}"
                    )
                kind = page_kind_hint.get(rel)
                if not kind:
                    first_part = rel.split("/", 1)[0]
                    kind = {
                        "nodes": "node", "situations": "situation",
                        "patterns": "pattern", "faults": "fault",
                        "vendors": "vendor", "customers": "customer",
                        "runbooks": "runbook",
                    }.get(first_part, "runbook")
                await cur.execute(
                    "INSERT INTO wiki_embeddings "
                    "(page_id, page_path, page_kind, page_title, "
                    " content_hash, metadata, embedding) "
                    "VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s::vector) "
                    "ON CONFLICT (page_id) DO UPDATE SET "
                    "  page_path = EXCLUDED.page_path, "
                    "  page_kind = EXCLUDED.page_kind, "
                    "  page_title = EXCLUDED.page_title, "
                    "  content_hash = EXCLUDED.content_hash, "
                    "  metadata = EXCLUDED.metadata, "
                    "  embedding = EXCLUDED.embedding, "
                    "  updated_at = now()",
                    (
                        page_id, rel, kind, title, content_hash,
                        json.dumps({"front_matter": meta}, default=str),
                        _to_vec_literal(vec),
                    ),
                )
                inserted += 1
            await conn.commit()
    logger.bind(process="agents").info(
        "wiki embeddings refreshed", upserted=inserted,
    )
    return inserted


__all__ = [
    "commit_pages",
    "refresh_embeddings",
    "write_pages",
]
