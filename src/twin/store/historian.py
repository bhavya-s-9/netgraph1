"""Historian reader — counter history queries.

Phase 0: reads JSONL files written by `src/sim/telemetry/historian_seed.py`.
Phase 1: swap to Postgres partitioned-by-day query.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HISTORIAN_DIR = ROOT / "data" / "manifest" / "historian"


@dataclass(frozen=True, slots=True)
class HistorySample:
    when: datetime
    link_id: str
    counter: str
    value: float


def _load_link(link_id: str) -> list[HistorySample]:
    f = HISTORIAN_DIR / f"{link_id}.jsonl"
    if not f.exists():
        return []
    out: list[HistorySample] = []
    with f.open("r", encoding="utf-8") as fp:
        for line in fp:
            row = json.loads(line)
            out.append(HistorySample(
                when=datetime.fromisoformat(row["when"]),
                link_id=row["device_or_link_id"],
                counter=row["counter"],
                value=float(row["value"]),
            ))
    return out


def query_link(
    link_id: str, counter: str | None = None,
    start: datetime | None = None, end: datetime | None = None,
) -> list[HistorySample]:
    samples = _load_link(link_id)
    if counter is not None:
        samples = [s for s in samples if s.counter == counter]
    if start is not None:
        samples = [s for s in samples if s.when >= start]
    if end is not None:
        samples = [s for s in samples if s.when <= end]
    return samples


def link_avg_utilization(link_id: str, days: int = 30) -> float | None:
    from datetime import timedelta
    end = datetime.utcnow()
    start = end - timedelta(days=days)
    samples = query_link(link_id, counter="utilization_pct", start=start, end=end)
    if not samples:
        return None
    return sum(s.value for s in samples) / len(samples)


__all__ = ["HistorySample", "link_avg_utilization", "query_link"]
