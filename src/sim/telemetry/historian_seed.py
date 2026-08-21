"""Historian seed — pre-populates 180 days of counter history for every link.

Writes to data/manifest/historian/<link_id>.jsonl as line-delimited JSON.
Phase 1 swap: Postgres partitioned by day.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import date, timedelta
from pathlib import Path
from typing import Iterable

from src.sim.telemetry.counters import Sample, synthesize_one_link
from src.sim.topology.models import Topology

ROOT = Path(__file__).resolve().parents[3]
HISTORIAN_DIR = ROOT / "data" / "manifest" / "historian"

DEFAULT_HISTORY_DAYS = 180


def _role_for(topology: Topology, hostname: str) -> str:
    for d in topology.devices:
        if d.hostname == hostname:
            return d.role
    return "P"


def _write_samples(link_id: str, samples: Iterable[Sample]) -> int:
    HISTORIAN_DIR.mkdir(parents=True, exist_ok=True)
    out = HISTORIAN_DIR / f"{link_id}.jsonl"
    n = 0
    with out.open("w", encoding="utf-8") as f:
        for s in samples:
            f.write(json.dumps({
                "when": s.when.isoformat(),
                "device_or_link_id": s.device_or_link_id,
                "counter": s.counter,
                "value": s.value,
            }) + "\n")
            n += 1
    return n


def seed_history(
    topology: Topology, seed: int, days: int = DEFAULT_HISTORY_DAYS,
    samples_per_hour: int = 12, max_links: int | None = None,
) -> dict[str, int]:
    """Write history for every data-plane link. Returns {link_id: sample_count}."""
    end = date.today()
    start = end - timedelta(days=days)
    results: dict[str, int] = {}
    data_plane = [l for l in topology.links if l.link_role == "data_plane"]
    if max_links is not None:
        data_plane = data_plane[:max_links]
    for link in data_plane:
        role_a = _role_for(topology, link.a)
        role_b = _role_for(topology, link.b)
        link_id = link.link_id or f"{link.a}-{link.b}"
        gen = synthesize_one_link(
            link_id=link_id,
            role_a=role_a, role_b=role_b,
            seed=seed,
            start=start, end=end,
            samples_per_hour=samples_per_hour,
            base_latency_ms=link.latency_ms,
        )
        results[link_id] = _write_samples(link_id, gen)
    return results


__all__ = ["DEFAULT_HISTORY_DAYS", "HISTORIAN_DIR", "seed_history"]
