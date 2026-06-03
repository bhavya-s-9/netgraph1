"""Seed the wiki submodule + embed initial pages into pgvector.

Per `docs_netgraph/07-wiki_spec.md` § Repository layout + § Commit workflow.

Steps (idempotent — safe to re-run):
  1. Ensure `wiki-repo/` exists as a bare git repo (the submodule remote).
  2. Ensure `wiki/` is a checkout of that repo.
  3. Copy every file under `wiki/default/` into `wiki/` (skip if identical).
  4. `git add -A` + `git commit` if there are changes (author:
     `wiki-maintainer <agent@netgraph.local>`).
  5. For every `.md` under `wiki/` (excluding `default/`, `_TEMPLATE.md`,
     and `.gitkeep`), compute SHA-256 of the page body + embed via T-VEC +
     upsert into `wiki_embeddings`.

Usage:
  python scripts/seed_wiki.py
  python scripts/seed_wiki.py --dry-run     # plan only, no writes
  python scripts/seed_wiki.py --skip-embed  # only run the git seed half
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import psycopg
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.agents.embeddings import EMBEDDING_DIM, get_tvec_client  # noqa: E402
from src.common.config import settings  # noqa: E402

WIKI_DIR = ROOT / "wiki"
DEFAULT_DIR = WIKI_DIR / "default"
BARE_REPO = ROOT / "wiki-repo"

PAGE_KIND_BY_DIR: dict[str, str] = {
    "nodes": "node",
    "situations": "situation",
    "patterns": "pattern",
    "faults": "fault",
    "vendors": "vendor",
    "customers": "customer",
    "runbooks": "runbook",
}

AUTHOR_NAME = "wiki-maintainer"
AUTHOR_EMAIL = "agent@netgraph.local"


@dataclass(slots=True)
class WikiPage:
    page_id: str
    page_path: str
    page_kind: str
    page_title: str
    content_hash: str
    body_for_embedding: str
    metadata: dict[str, Any]


def _git(args: list[str], cwd: Path) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=str(cwd), capture_output=True, text=True, check=False,
    )
    if result.returncode != 0:
        msg = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(f"git {' '.join(args)} failed: {msg}")
    return result.stdout.strip()


def ensure_bare_repo() -> None:
    if BARE_REPO.exists() and (BARE_REPO / "HEAD").exists():
        return
    BARE_REPO.mkdir(parents=True, exist_ok=True)
    _git(["init", "--bare", "--initial-branch=main"], cwd=BARE_REPO)


def ensure_wiki_checkout() -> None:
    """Ensure `wiki/` is a working clone of `wiki-repo/`."""
    git_dir = WIKI_DIR / ".git"
    if git_dir.exists():
        return
    WIKI_DIR.mkdir(parents=True, exist_ok=True)
    _git(["init", "--initial-branch=main"], cwd=WIKI_DIR)
    _git(["remote", "add", "origin", str(BARE_REPO)], cwd=WIKI_DIR)
    has_commits = _git(["ls-remote", "origin"], cwd=WIKI_DIR)
    if has_commits:
        _git(["fetch", "origin"], cwd=WIKI_DIR)
        _git(["reset", "--hard", "origin/main"], cwd=WIKI_DIR)


def _iter_default_files() -> list[Path]:
    out: list[Path] = []
    for p in DEFAULT_DIR.rglob("*"):
        if not p.is_file():
            continue
        if p.name == ".gitkeep":
            continue
        out.append(p)
    return sorted(out)


def copy_defaults_into_wiki(dry_run: bool) -> int:
    changed = 0
    for src in _iter_default_files():
        rel = src.relative_to(DEFAULT_DIR)
        dst = WIKI_DIR / rel
        if dst.exists() and dst.read_bytes() == src.read_bytes():
            continue
        changed += 1
        if dry_run:
            print(f"  COPY {rel}")
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    return changed


def commit_seed_if_dirty() -> str | None:
    status = _git(["status", "--porcelain"], cwd=WIKI_DIR)
    if not status:
        return None
    _git(["add", "-A"], cwd=WIKI_DIR)
    _git([
        "-c", f"user.name={AUTHOR_NAME}",
        "-c", f"user.email={AUTHOR_EMAIL}",
        "commit", "-m", "seed: copy wiki/default/ -> wiki/ (Iter 7.1)",
    ], cwd=WIKI_DIR)
    return _git(["rev-parse", "HEAD"], cwd=WIKI_DIR)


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


def _body_for_embedding(meta: dict, body: str) -> str:
    """Per 07-wiki_spec.md § Embedding refresh."""
    parts: list[str] = []
    for key in (
        "title", "fault_type", "applicable_vendors", "linked_nodes",
        "vendor_mix", "applicable_intents",
    ):
        if key in meta:
            parts.append(f"{key}: {meta[key]}")
    parts.append((body or "").strip()[:500])
    return "\n".join(parts)


def _walk_wiki_pages() -> list[WikiPage]:
    out: list[WikiPage] = []
    for path in WIKI_DIR.rglob("*.md"):
        rel = path.relative_to(WIKI_DIR)
        first_part = rel.parts[0] if rel.parts else ""
        if first_part in ("default", ".git"):
            continue
        if path.name in ("_TEMPLATE.md",):
            continue
        # Pages under recognised kind subdirs get the right kind; everything
        # else (index.md, log.md, meta/*) defaults to "runbook" since the
        # wiki_embeddings CHECK constraint doesn't accept "meta".
        kind = PAGE_KIND_BY_DIR.get(first_part, "runbook")
        text = path.read_text(encoding="utf-8")
        meta, body = _split_front_matter(text)
        title = str(meta.get("title") or path.stem.replace("_", " ").title())
        rel_posix = rel.as_posix()
        body_for_embed = _body_for_embedding(meta, body)
        content_hash = hashlib.sha256(body_for_embed.encode("utf-8")).hexdigest()
        page_id = hashlib.blake2b(rel_posix.encode("utf-8"), digest_size=8).hexdigest()
        out.append(WikiPage(
            page_id=page_id,
            page_path=rel_posix,
            page_kind=kind,
            page_title=title,
            content_hash=content_hash,
            body_for_embedding=body_for_embed,
            metadata={"front_matter": meta},
        ))
    return out


def _to_vec_literal(v: list[float]) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in v) + "]"


async def upsert_wiki_embeddings(pages: list[WikiPage]) -> tuple[int, int]:
    if not pages:
        return 0, 0
    client = get_tvec_client()
    inserted = skipped = 0
    async with await psycopg.AsyncConnection.connect(settings.postgres_dsn) as conn:
        async with conn.cursor() as cur:
            ids = [p.page_id for p in pages]
            await cur.execute(
                "SELECT page_id, content_hash FROM wiki_embeddings "
                "WHERE page_id = ANY(%s)",
                (ids,),
            )
            existing = {row[0]: row[1] for row in await cur.fetchall()}
            to_embed = [
                p for p in pages
                if existing.get(p.page_id) != p.content_hash
            ]
            skipped = len(pages) - len(to_embed)
            if not to_embed:
                return 0, skipped
            vectors = client.encode_batch([p.body_for_embedding for p in to_embed])
            for p, vec in zip(to_embed, vectors, strict=True):
                if len(vec) != EMBEDDING_DIM:
                    raise RuntimeError(
                        f"vector dim mismatch: {len(vec)} != {EMBEDDING_DIM}"
                    )
                await cur.execute(
                    "INSERT INTO wiki_embeddings "
                    "(page_id, page_path, page_kind, page_title, "
                    " content_hash, metadata, embedding) "
                    f"VALUES (%s, %s, %s, %s, %s, %s::jsonb, "
                    f"'{_to_vec_literal(vec)}'::vector) "
                    "ON CONFLICT (page_id) DO UPDATE SET "
                    "  page_path = EXCLUDED.page_path, "
                    "  page_kind = EXCLUDED.page_kind, "
                    "  page_title = EXCLUDED.page_title, "
                    "  content_hash = EXCLUDED.content_hash, "
                    "  metadata = EXCLUDED.metadata, "
                    "  embedding = EXCLUDED.embedding, "
                    "  updated_at = now()",
                    (
                        p.page_id, p.page_path, p.page_kind, p.page_title,
                        p.content_hash, json.dumps(p.metadata, default=str),
                    ),
                )
                inserted += 1
            await conn.commit()
    return inserted, skipped


async def main_async(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--skip-embed", action="store_true",
        help="only run the git seed half; skip pgvector upsert",
    )
    args = parser.parse_args(argv)

    if not DEFAULT_DIR.exists():
        print(f"ERROR: seed directory {DEFAULT_DIR} not found")
        return 2

    print(f"wiki-repo:  {BARE_REPO}")
    print(f"wiki dir:   {WIKI_DIR}")

    if args.dry_run:
        defaults = _iter_default_files()
        print(f"would copy {len(defaults)} files from wiki/default/ -> wiki/")
        for f in defaults:
            print(f"  {f.relative_to(DEFAULT_DIR)}")
        return 0

    ensure_bare_repo()
    ensure_wiki_checkout()
    changed = copy_defaults_into_wiki(dry_run=False)
    print(f"copied {changed} file(s) into wiki/")
    sha = commit_seed_if_dirty()
    if sha:
        print(f"committed: {sha[:12]}")
    else:
        print("nothing to commit (wiki/ already in sync with wiki-repo/)")

    if args.skip_embed:
        return 0

    pages = _walk_wiki_pages()
    print(f"discovered {len(pages)} pages for embedding")
    inserted, skipped = await upsert_wiki_embeddings(pages)
    print(f"upserted {inserted}; skipped unchanged {skipped}")
    print(f"backend: {get_tvec_client().backend}")
    return 0


def main(argv: list[str] | None = None) -> int:
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    return asyncio.run(main_async(argv))


if __name__ == "__main__":
    raise SystemExit(main())
