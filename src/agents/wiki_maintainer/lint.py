"""Weekly wiki lint pass.

Per `docs_netgraph/07-wiki_spec.md` § Lint pass + § lint-rules.md.

Eight rules:
  1. Contradictions between two pages claiming opposite outcomes for
     the same (fault + device)
  2. Orphan pages (no inbound wiki links)
  3. Stale claims (decay_score ≥ 0.9)
  4. Front-matter schema violations
  5. Broken wiki links
  6. Pattern with reconfirmation_count == 0 older than 90 days
  7. Duplicate situation pages for the same situation_id
  8. Pattern claiming `verified` tier with fewer than 3 successful_resolutions

Each finding is appended to `wiki/meta/failures-log.md`. Auto-remediation
per the spec table is best-effort; non-trivial rules (1, 4, 5) emit
findings only.

The scheduler that fires this lives on the agents-process EventBus —
publishes `tick.weekly` once per Sunday 02:00 UTC. See `scheduler.py`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import yaml

from src.agents.wiki_maintainer.promotion import (
    DECAY_ARCHIVE_THRESHOLD,
    maybe_demote_tier,
)

ROOT = Path(__file__).resolve().parents[3]
WIKI_DIR = ROOT / "wiki"
FAILURES_LOG = WIKI_DIR / "meta" / "failures-log.md"

# Stale-pattern threshold per `07-wiki_spec.md` § Rule 6.
PATTERN_STALE_DAYS: int = 90
SITUATION_ORPHAN_ARCHIVE_DAYS: int = 180


@dataclass(slots=True)
class LintFinding:
    """One rule output."""

    rule: int
    severity: str  # "warn" | "error" | "info"
    page_path: str | None
    message: str
    action: str | None = None  # auto-remediation applied (if any)


@dataclass(slots=True)
class LintReport:
    findings: list[LintFinding] = field(default_factory=list)
    pages_examined: int = 0
    pages_archived: int = 0
    pages_demoted: int = 0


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


def _iter_wiki_pages() -> list[tuple[Path, dict, str]]:
    """Yield every .md under wiki/ (except wiki/default/) as (path, meta, body)."""
    out: list[tuple[Path, dict, str]] = []
    if not WIKI_DIR.exists():
        return out
    for p in WIKI_DIR.rglob("*.md"):
        rel_first = p.relative_to(WIKI_DIR).parts[0] if p.relative_to(WIKI_DIR).parts else ""
        if rel_first in ("default", ".git", "archive"):
            continue
        text = p.read_text(encoding="utf-8")
        meta, body = _split_front_matter(text)
        out.append((p, meta, body))
    return out


def _wiki_link_targets(body: str) -> set[str]:
    """Extract `(some/path.md)` link targets from Markdown body."""
    import re
    return {m.group(1) for m in re.finditer(r"\(([^)]+\.md)\)", body)}


def _today() -> date:
    return datetime.now(tz=UTC).date()


def _age_days(iso_string: Any) -> int | None:
    if not isinstance(iso_string, str):
        return None
    try:
        when = datetime.fromisoformat(iso_string.replace("Z", "+00:00"))
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return (datetime.now(tz=UTC) - when).days


# ---- rule implementations ------------------------------------------


def _rule_contradictions(
    pages: list[tuple[Path, dict, str]],
) -> list[LintFinding]:
    """Rule 1: two pages claiming opposite outcomes for the same (fault, device)."""
    seen: dict[tuple[str, str], list[tuple[Path, str]]] = {}
    for path, meta, _ in pages:
        if path.parent.name != "situations" and "/situations/" not in path.as_posix():
            continue
        # Zero-cheat boundary (ADR-0019): wiki pages must key off the
        # operator-visible `headline_alarm`, never the sim-internal
        # `fault_id`. `fault_type` stays as a coarse fallback for
        # legacy pages still being migrated.
        fault = str(meta.get("headline_alarm") or meta.get("fault_type") or "")
        device = str(meta.get("primary_device") or "")
        outcome = str(meta.get("verdict") or "")
        if not fault or not device or not outcome:
            continue
        seen.setdefault((fault, device), []).append((path, outcome))
    findings: list[LintFinding] = []
    for key, rows in seen.items():
        outcomes = {o for _, o in rows}
        if len(outcomes) > 1:
            paths = ", ".join(str(p.relative_to(WIKI_DIR)) for p, _ in rows)
            findings.append(LintFinding(
                rule=1, severity="error", page_path=None,
                message=(
                    f"contradictory outcomes for {key} ({outcomes}) — "
                    f"pages: {paths}"
                ),
            ))
    return findings


def _rule_orphans(
    pages: list[tuple[Path, dict, str]],
) -> tuple[list[LintFinding], list[Path]]:
    """Rule 2: pages with no inbound wiki links. Auto-archive situations
    older than 180 days; everything else findings-only."""
    inbound: dict[str, int] = {}
    for _, _, body in pages:
        for target in _wiki_link_targets(body):
            inbound[target] = inbound.get(target, 0) + 1

    findings: list[LintFinding] = []
    to_archive: list[Path] = []
    for path, meta, _ in pages:
        rel = path.relative_to(WIKI_DIR).as_posix()
        if rel in {"index.md", "log.md"} or rel.startswith("meta/"):
            continue
        if inbound.get(rel, 0) > 0:
            continue
        if path.parent.name == "situations":
            age = _age_days(meta.get("closed_at") or meta.get("detected_at"))
            if age is not None and age >= SITUATION_ORPHAN_ARCHIVE_DAYS:
                to_archive.append(path)
                findings.append(LintFinding(
                    rule=2, severity="info", page_path=rel,
                    message=f"orphan situation page (age={age}d) → archive",
                    action="archived",
                ))
                continue
        findings.append(LintFinding(
            rule=2, severity="warn", page_path=rel,
            message="orphan page (no inbound wiki links)",
        ))
    return findings, to_archive


def _rule_stale(
    pages: list[tuple[Path, dict, str]],
) -> tuple[list[LintFinding], list[tuple[Path, str]]]:
    """Rule 3: decay_score ≥ 0.9 → tier demotion / archive."""
    findings: list[LintFinding] = []
    demotions: list[tuple[Path, str]] = []  # (path, new_tier)
    for path, meta, _ in pages:
        if path.parent.name != "patterns":
            continue
        decay = meta.get("decay_score")
        if not isinstance(decay, (int, float)):
            continue
        current = str(meta.get("tier") or "provisional")
        new_tier = maybe_demote_tier(current, float(decay))
        if new_tier != current:
            rel = path.relative_to(WIKI_DIR).as_posix()
            demotions.append((path, new_tier))
            sev = "warn" if new_tier != "archive" else "info"
            findings.append(LintFinding(
                rule=3, severity=sev, page_path=rel,
                message=f"decay_score={decay} → {current} -> {new_tier}",
                action="archived" if new_tier == "archive" else "demoted",
            ))
    return findings, demotions


def _rule_schema(
    pages: list[tuple[Path, dict, str]],
) -> list[LintFinding]:
    """Rule 4: front-matter schema violations. Findings-only."""
    findings: list[LintFinding] = []
    for path, meta, _ in pages:
        rel = path.relative_to(WIKI_DIR).as_posix()
        if not meta:
            findings.append(LintFinding(
                rule=4, severity="warn", page_path=rel,
                message="missing front-matter block",
            ))
            continue
        if not meta.get("title"):
            findings.append(LintFinding(
                rule=4, severity="warn", page_path=rel,
                message="front-matter missing required field 'title'",
            ))
    return findings


def _rule_broken_links(
    pages: list[tuple[Path, dict, str]],
) -> list[LintFinding]:
    """Rule 5: a wiki link points at a path that doesn't exist."""
    existing = {
        p.relative_to(WIKI_DIR).as_posix() for p, _, _ in pages
    }
    findings: list[LintFinding] = []
    for path, _, body in pages:
        rel = path.relative_to(WIKI_DIR).as_posix()
        for target in _wiki_link_targets(body):
            if target not in existing and not target.startswith(("http", "/")):
                findings.append(LintFinding(
                    rule=5, severity="warn", page_path=rel,
                    message=f"broken wiki link → {target}",
                ))
    return findings


def _rule_stale_patterns(
    pages: list[tuple[Path, dict, str]],
) -> list[LintFinding]:
    """Rule 6: patterns with reconfirmation_count == 0 older than 90 days."""
    findings: list[LintFinding] = []
    for path, meta, _ in pages:
        if path.parent.name != "patterns":
            continue
        count = int(meta.get("reconfirmation_count", 0) or 0)
        if count > 0:
            continue
        age = _age_days(meta.get("created_at") or meta.get("updated_at"))
        if age is not None and age >= PATTERN_STALE_DAYS:
            findings.append(LintFinding(
                rule=6, severity="warn",
                page_path=path.relative_to(WIKI_DIR).as_posix(),
                message=f"pattern unreconfirmed for {age}d (threshold {PATTERN_STALE_DAYS}d)",
            ))
    return findings


def _rule_duplicate_situations(
    pages: list[tuple[Path, dict, str]],
) -> list[LintFinding]:
    """Rule 7: two situation pages claim the same situation_id."""
    by_id: dict[str, list[Path]] = {}
    for path, meta, _ in pages:
        if path.parent.name != "situations":
            continue
        sid = meta.get("situation_id")
        if not sid:
            continue
        by_id.setdefault(str(sid), []).append(path)
    findings: list[LintFinding] = []
    for sid, paths in by_id.items():
        if len(paths) > 1:
            findings.append(LintFinding(
                rule=7, severity="error", page_path=None,
                message=(
                    f"duplicate situation_id={sid!r}: "
                    + ", ".join(p.relative_to(WIKI_DIR).as_posix() for p in paths)
                ),
            ))
    return findings


def _rule_verified_under_threshold(
    pages: list[tuple[Path, dict, str]],
) -> list[LintFinding]:
    """Rule 8: tier=verified but successful_resolutions < 3."""
    findings: list[LintFinding] = []
    for path, meta, _ in pages:
        if path.parent.name != "patterns":
            continue
        if str(meta.get("tier") or "") != "verified":
            continue
        count = int(
            meta.get("successful_resolutions")
            or meta.get("reconfirmation_count", 0)
            or 0,
        )
        if count < 3:
            findings.append(LintFinding(
                rule=8, severity="warn",
                page_path=path.relative_to(WIKI_DIR).as_posix(),
                message=f"verified tier with successful_resolutions={count} < 3",
            ))
    return findings


# ---- orchestrator --------------------------------------------------


def run_lint(*, dry_run: bool = False) -> LintReport:
    """Apply every rule + apply allowed auto-remediation.

    Returns a structured report. If `dry_run` is True, no file moves /
    rewrites; auto-action fields still populated as if it ran (so
    operators can preview).
    """
    pages = _iter_wiki_pages()
    report = LintReport(pages_examined=len(pages))

    report.findings.extend(_rule_contradictions(pages))
    orphan_findings, orphans_to_archive = _rule_orphans(pages)
    report.findings.extend(orphan_findings)
    stale_findings, demotions = _rule_stale(pages)
    report.findings.extend(stale_findings)
    report.findings.extend(_rule_schema(pages))
    report.findings.extend(_rule_broken_links(pages))
    report.findings.extend(_rule_stale_patterns(pages))
    report.findings.extend(_rule_duplicate_situations(pages))
    report.findings.extend(_rule_verified_under_threshold(pages))

    if dry_run:
        return report

    # Apply auto-remediation.
    archive_root = WIKI_DIR / "archive" / "situations"
    for path in orphans_to_archive:
        try:
            archive_root.mkdir(parents=True, exist_ok=True)
            old_rel = path.relative_to(WIKI_DIR).as_posix()
            new_path = archive_root / path.name
            path.rename(new_path)
            new_rel = new_path.relative_to(WIKI_DIR).as_posix()
            report.pages_archived += 1
            # Rewrite inbound markdown links so existing pages don't break.
            for p, _, body in pages:
                if f"({old_rel})" in body:
                    try:
                        p.write_text(
                            p.read_text(encoding="utf-8").replace(
                                f"({old_rel})", f"({new_rel})",
                            ),
                            encoding="utf-8",
                        )
                    except OSError:
                        pass
        except OSError:
            pass
    for path, new_tier in demotions:
        try:
            text = path.read_text(encoding="utf-8")
            meta, body = _split_front_matter(text)
            meta["tier"] = new_tier
            new_text = (
                "---\n" + yaml.safe_dump(meta, sort_keys=False).strip()
                + "\n---\n" + body
            )
            path.write_text(new_text, encoding="utf-8")
            report.pages_demoted += 1
        except OSError:
            pass

    _append_failures_log(report)
    return report


def _append_failures_log(report: LintReport) -> None:
    """Append the week's findings to wiki/meta/failures-log.md."""
    if not report.findings:
        return
    FAILURES_LOG.parent.mkdir(parents=True, exist_ok=True)
    iso_now = datetime.now(tz=UTC).isoformat()
    lines: list[str] = [
        "",
        f"## [{iso_now}] weekly lint pass | "
        f"{len(report.findings)} findings, "
        f"{report.pages_archived} archived, {report.pages_demoted} demoted",
        "",
    ]
    for f in report.findings:
        page_ref = f.page_path or "(no page)"
        lines.append(
            f"  - rule {f.rule} [{f.severity}] {page_ref}: {f.message}"
            + (f"  → action: {f.action}" if f.action else "")
        )
    lines.append("")
    text = "\n".join(lines)
    with FAILURES_LOG.open("a", encoding="utf-8") as fh:
        fh.write(text)


__all__ = [
    "LintFinding",
    "LintReport",
    "PATTERN_STALE_DAYS",
    "SITUATION_ORPHAN_ARCHIVE_DAYS",
    "run_lint",
]
