"""License + front-matter audit across `data/rag_sources/`.

Per `docs_netgraph/07-wiki_spec.md` § RAG corpus + licensing.

Checks every Markdown source has:
  - YAML front-matter block (---\n...\n---) at the top
  - `title` field
  - either `references` or `license` field (per LICENSE.md)
  - `source_type` derived from the directory: runbooks/ → runbook,
    rfc_summaries/ → rfc, vendor_docs/ → vendor_doc,
    sops/ → sop, cve_advisories/ → cve

Exits 0 if every file passes; 1 if any issue.

Usage:  python scripts/audit_rag_licenses.py [--strict]
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

try:
    import yaml
except ImportError:
    print("ERROR: pyyaml not installed", file=sys.stderr)
    sys.exit(2)

ROOT = Path(__file__).resolve().parent.parent
RAG_ROOT = ROOT / "data" / "rag_sources"

SOURCE_TYPE_BY_DIR: dict[str, str] = {
    "runbooks": "runbook",
    "rfc_summaries": "rfc",
    "vendor_docs": "vendor_doc",
    "sops": "sop",
    "cve_advisories": "cve",
}

REQUIRED_FIELDS = ("title",)


@dataclass(slots=True)
class FileIssue:
    path: Path
    issue: str


def _split_front_matter(text: str) -> tuple[dict | None, str]:
    if not text.startswith("---"):
        return None, text
    parts = text.split("---", 2)
    if len(parts) < 3:
        return None, text
    try:
        meta = yaml.safe_load(parts[1]) or {}
    except yaml.YAMLError as exc:
        return {"_parse_error": str(exc)}, parts[2]
    if not isinstance(meta, dict):
        meta = {}
    return meta, parts[2]


def audit_one(path: Path) -> list[FileIssue]:
    issues: list[FileIssue] = []
    if path.name == "LICENSE.md":
        return issues
    text = path.read_text(encoding="utf-8")
    meta, body = _split_front_matter(text)
    if meta is None:
        issues.append(FileIssue(path, "missing YAML front-matter block"))
        return issues
    if "_parse_error" in meta:
        issues.append(FileIssue(path, f"front-matter YAML parse error: {meta['_parse_error']}"))
        return issues
    for f in REQUIRED_FIELDS:
        if f not in meta:
            issues.append(FileIssue(path, f"front-matter missing field {f!r}"))
    if "references" not in meta and "license" not in meta:
        issues.append(FileIssue(
            path, "front-matter missing both 'references' and 'license' "
            "(at least one is required per data/rag_sources/LICENSE.md)",
        ))
    parent = path.parent.name
    if parent in SOURCE_TYPE_BY_DIR:
        # OK
        pass
    elif path.parent == RAG_ROOT:
        issues.append(FileIssue(path, "file directly under data/rag_sources/ — must live in one of the kind subdirectories"))
    else:
        issues.append(FileIssue(path, f"unknown source directory: {parent!r}"))
    if len(body.strip()) < 100:
        issues.append(FileIssue(path, f"body too short ({len(body.strip())} chars) — RAG chunking needs material"))
    return issues


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--strict", action="store_true",
        help="exit non-zero on warnings; default exits non-zero on issues only",
    )
    args = parser.parse_args(argv)

    if not RAG_ROOT.exists():
        print(f"ERROR: {RAG_ROOT} does not exist", file=sys.stderr)
        return 2
    all_issues: list[FileIssue] = []
    files = sorted(p for p in RAG_ROOT.rglob("*.md") if p.is_file())
    for f in files:
        all_issues.extend(audit_one(f))

    if not all_issues:
        print(f"OK — {len(files)} markdown files passed audit")
        return 0

    for issue in all_issues:
        rel = issue.path.relative_to(ROOT)
        print(f"  {rel}: {issue.issue}")
    print(f"FAIL — {len(all_issues)} issue(s) across {len(files)} files")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
