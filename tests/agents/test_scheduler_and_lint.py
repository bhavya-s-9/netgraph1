"""Iter 7.7 scheduler + lint tests."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
import yaml

from src.agents.orchestrator import EventBus
from src.agents.orchestrator.bus import BusEvent
from src.agents.orchestrator.scheduler import (
    Scheduler,
    _next_weekly_iso,
)
from src.agents.wiki_maintainer import lint as lint_module
from src.agents.wiki_maintainer.lint import (
    LintFinding,
    PATTERN_STALE_DAYS,
    SITUATION_ORPHAN_ARCHIVE_DAYS,
    run_lint,
)


# ---- scheduler ------------------------------------------------------


@pytest.mark.fast
async def test_scheduler_emits_five_min_tick_to_subscribers() -> None:
    bus = EventBus()
    received: list[BusEvent] = []

    async def handler(event: BusEvent) -> None:
        received.append(event)

    bus.subscribe("tick.5min", handler)
    await bus.start()
    # Run with a sub-second interval so the test doesn't wait 5 minutes.
    sched = Scheduler(bus=bus, five_min_interval_sec=0)
    try:
        await sched.start()
        # First tick fires immediately on entering the loop.
        await asyncio.sleep(0.1)
        assert received, "expected at least one tick.5min within 100ms"
        first = received[0]
        assert first.topic == "tick.5min"
        assert "tick_id" in first.payload
    finally:
        await sched.stop()
        await bus.stop()


@pytest.mark.fast
def test_next_weekly_lands_on_a_sunday_0200_utc() -> None:
    target = _next_weekly_iso()
    assert target.weekday() == 6  # Sun
    assert target.hour == 2
    assert target.minute == 0


# ---- lint -----------------------------------------------------------


def _seed_wiki(tmp_path: Path, files: dict[str, str]) -> Path:
    """Build a throwaway wiki dir; point lint.WIKI_DIR + FAILURES_LOG at it."""
    wd = tmp_path / "wiki"
    wd.mkdir()
    (wd / "meta").mkdir()
    for rel, body in files.items():
        full = wd / rel
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_text(body, encoding="utf-8")
    return wd


def _patch_wiki_dir(
    monkeypatch: pytest.MonkeyPatch, wiki_dir: Path,
) -> None:
    monkeypatch.setattr(lint_module, "WIKI_DIR", wiki_dir)
    monkeypatch.setattr(
        lint_module, "FAILURES_LOG", wiki_dir / "meta" / "failures-log.md",
    )


def _front_matter(meta: dict, body: str = "Body") -> str:
    return f"---\n{yaml.safe_dump(meta, sort_keys=False).strip()}\n---\n\n{body}\n"


@pytest.mark.fast
def test_lint_clean_wiki_emits_no_findings(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    wd = _seed_wiki(tmp_path, {
        "index.md": _front_matter({"title": "Index"}, "links to [page](runbooks/x.md)"),
        "runbooks/x.md": _front_matter({"title": "X"}),
    })
    _patch_wiki_dir(monkeypatch, wd)
    report = run_lint(dry_run=True)
    assert report.findings == []
    assert report.pages_examined == 2


@pytest.mark.fast
def test_lint_detects_orphan(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    wd = _seed_wiki(tmp_path, {
        "index.md": _front_matter({"title": "Index"}, "no links"),
        "patterns/orphan.md": _front_matter({"title": "Orphan"}),
    })
    _patch_wiki_dir(monkeypatch, wd)
    report = run_lint(dry_run=True)
    rules = {f.rule for f in report.findings}
    assert 2 in rules


@pytest.mark.fast
def test_lint_detects_duplicate_situation_id(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    wd = _seed_wiki(tmp_path, {
        "index.md": _front_matter({"title": "I"}),
        "situations/a.md": _front_matter(
            {"title": "A", "situation_id": "sit-1"},
        ),
        "situations/b.md": _front_matter(
            {"title": "B", "situation_id": "sit-1"},
        ),
    })
    _patch_wiki_dir(monkeypatch, wd)
    report = run_lint(dry_run=True)
    assert any(f.rule == 7 for f in report.findings)


@pytest.mark.fast
def test_lint_demotes_decayed_pattern(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    wd = _seed_wiki(tmp_path, {
        "index.md": _front_matter({"title": "I"}),
        "patterns/decayed.md": _front_matter({
            "title": "Decayed",
            "tier": "verified",
            "decay_score": 0.75,
        }),
    })
    _patch_wiki_dir(monkeypatch, wd)
    report = run_lint()  # non-dry: must actually rewrite tier
    text = (wd / "patterns/decayed.md").read_text(encoding="utf-8")
    assert "tier: provisional" in text
    assert report.pages_demoted == 1


@pytest.mark.fast
def test_lint_archives_high_decay(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    wd = _seed_wiki(tmp_path, {
        "index.md": _front_matter({"title": "I"}),
        "patterns/dead.md": _front_matter({
            "title": "Dead",
            "tier": "verified",
            "decay_score": 0.95,
        }),
    })
    _patch_wiki_dir(monkeypatch, wd)
    report = run_lint()
    # Decay≥0.9 demotes tier to "archive" in front-matter (rewrite via
    # demote action). Verify the page now lives with the new tier marker.
    text = (wd / "patterns/dead.md").read_text(encoding="utf-8")
    assert "tier: archive" in text


@pytest.mark.fast
def test_lint_writes_failures_log(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    wd = _seed_wiki(tmp_path, {
        "index.md": _front_matter({"title": "Index"}, "no links"),
        "patterns/orphan.md": _front_matter({"title": "Orphan"}),
    })
    _patch_wiki_dir(monkeypatch, wd)
    run_lint()
    log = (wd / "meta" / "failures-log.md").read_text(encoding="utf-8")
    assert "weekly lint pass" in log
    assert "rule 2" in log
