"""Event history — cold-store JSONL, daily rotation, filterable read.

Write side: `append(event)` called from `AdapterRuntime.process` after a
successful `event_bus().publish(...)`. Writes to
`data/history/events-YYYY-MM-DD.jsonl` — one line per event, append-only,
UTF-8. Rotation is date-based (UTC), no explicit close needed.

Read side: `search(since_hours, link_id=..., device=..., site=..., code=...)`
scans the last N days of files, applies filters, returns matches + counts.
JSONL means we don't need SQLite until scale forces it. At the current rate
(~4 events every 5 s ≈ 70k/day) a day-file is well under 20 MB.

Corruption tolerance: malformed lines are skipped, not raised. Missing files
are treated as empty. Every read path is best-effort by design — the agent
falls back to "no history available" rather than a crash.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Iterable


def history_dir() -> Path:
    """Env-overridable so tests can point at a scratch dir."""
    return Path(
        os.environ.get(
            "NETGRAPH_HISTORY_DIR",
            str(Path(__file__).resolve().parents[2] / "data" / "history"),
        )
    )


def _file_for(day: datetime) -> Path:
    return history_dir() / f"events-{day.strftime('%Y-%m-%d')}.jsonl"


def append(event: dict[str, Any], *, when: datetime | None = None) -> None:
    """Append one normalised event to today's JSONL. Best-effort — swallows
    IO errors so a broken disk never blocks the ingest pipeline."""
    moment = when or datetime.now(UTC)
    path = _file_for(moment)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(event, default=str) + "\n")
    except OSError:
        # History is a nice-to-have; do NOT propagate a disk error into
        # the hot ingest path. Adapter stats already track bus failures.
        return


@dataclass
class SearchResult:
    n_matches: int = 0
    matches: list[dict[str, Any]] = field(default_factory=list)
    scanned_files: int = 0
    scanned_lines: int = 0
    oldest_match_at: str | None = None
    newest_match_at: str | None = None


def _iter_lines(path: Path) -> Iterable[dict[str, Any]]:
    if not path.exists():
        return
    try:
        with path.open("r", encoding="utf-8") as fh:
            for raw in fh:
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    yield json.loads(raw)
                except json.JSONDecodeError:
                    continue
    except OSError:
        return


def _event_matches(
    ev: dict[str, Any],
    *,
    link_id: str | None,
    device_substr: str | None,
    site: str | None,
    code: str | None,
    severity: str | None,
) -> bool:
    if link_id is not None and str(ev.get("link_id") or "") != link_id:
        return False
    if device_substr is not None:
        if device_substr.upper() not in str(ev.get("device") or "").upper():
            return False
    if site is not None and str(ev.get("site") or "").upper() != site.upper():
        return False
    if code is not None and str(ev.get("code") or "") != code:
        return False
    if severity is not None and str(ev.get("severity") or "").lower() != severity.lower():
        return False
    return True


def _parse_ts(ev: dict[str, Any]) -> datetime | None:
    # Real events use `occurred_at` (source) or `received_at` (adapter);
    # older shapes used `timestamp`/`ts`/`time` — keep both.
    for k in ("occurred_at", "received_at", "timestamp", "ts", "time"):
        v = ev.get(k)
        if not v:
            continue
        try:
            s = str(v).replace("Z", "+00:00")
            return datetime.fromisoformat(s)
        except ValueError:
            continue
    return None


def search(
    *,
    since_hours: int = 24 * 30,       # default: last 30 days
    link_id: str | None = None,
    device: str | None = None,
    site: str | None = None,
    code: str | None = None,
    severity: str | None = None,
    limit: int = 50,
) -> SearchResult:
    """Scan day-files newest-first, apply filters, cap matches at `limit`.

    `since_hours` bounds the file walk (a day-file is included if its
    calendar date is within the window). Per-event timestamp filtering
    is looser — we accept events without a parseable timestamp on the
    grounds that they still count as "seen".
    """
    now = datetime.now(UTC)
    cutoff = now - timedelta(hours=since_hours)
    result = SearchResult()

    day = now.date()
    end_day = cutoff.date()
    oldest_ts: datetime | None = None
    newest_ts: datetime | None = None

    while day >= end_day:
        path = _file_for(datetime.combine(day, datetime.min.time(), tzinfo=UTC))
        if path.exists():
            result.scanned_files += 1
        for ev in _iter_lines(path):
            result.scanned_lines += 1
            if not _event_matches(
                ev,
                link_id=link_id, device_substr=device, site=site,
                code=code, severity=severity,
            ):
                continue
            ts = _parse_ts(ev)
            if ts is not None and ts < cutoff:
                continue
            result.matches.append(ev)
            if ts is not None:
                if oldest_ts is None or ts < oldest_ts:
                    oldest_ts = ts
                if newest_ts is None or ts > newest_ts:
                    newest_ts = ts
            if len(result.matches) >= limit:
                break
        if len(result.matches) >= limit:
            break
        day = day - timedelta(days=1)

    # Newest-first for the caller.
    result.matches.sort(key=lambda e: (_parse_ts(e) or datetime.min.replace(tzinfo=UTC)), reverse=True)
    result.n_matches = len(result.matches)
    result.oldest_match_at = oldest_ts.isoformat() if oldest_ts else None
    result.newest_match_at = newest_ts.isoformat() if newest_ts else None
    return result


__all__ = ["SearchResult", "append", "history_dir", "search"]
