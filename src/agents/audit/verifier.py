"""Audit chain verifier.

Walks `audit_chain` row-by-row recomputing `this_hash` from `prev_hash` plus
event material. Returns the first broken sequence number, or None on a clean
chain. Per `docs_netgraph/06-algorithm_notes.md` "Hash chain (audit)".
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from src.agents.audit.chain import DEFAULT_DB_PATH, GENESIS_HASH, compute_hash


@dataclass(frozen=True, slots=True)
class VerifyResult:
    """Outcome of a chain verification pass."""

    ok: bool
    total_rows: int
    first_break_at_seq: int | None


def verify(db_path: Path | None = None) -> VerifyResult:
    path = db_path or DEFAULT_DB_PATH
    if not path.exists():
        return VerifyResult(ok=True, total_rows=0, first_break_at_seq=None)

    prev_hash = GENESIS_HASH
    total = 0
    with sqlite3.connect(str(path)) as conn:
        cursor = conn.execute(
            "SELECT seq, prev_hash, event_type, situation_id, agent, actor, "
            "payload, recorded_at, this_hash FROM audit_chain ORDER BY seq ASC"
        )
        for row in cursor:
            (seq, db_prev, event_type, situation_id, agent, actor, payload_json,
             recorded_at, this_hash) = row
            total += 1
            if db_prev != prev_hash:
                return VerifyResult(ok=False, total_rows=total, first_break_at_seq=seq)
            expected = compute_hash(
                prev_hash=prev_hash,
                seq=int(seq),
                event_type=event_type,
                situation_id=situation_id,
                agent=agent,
                actor=actor,
                payload=json.loads(payload_json) if payload_json else {},
                recorded_at_iso=recorded_at,
            )
            if expected != this_hash:
                return VerifyResult(ok=False, total_rows=total, first_break_at_seq=seq)
            prev_hash = this_hash

    return VerifyResult(ok=True, total_rows=total, first_break_at_seq=None)


__all__ = ["VerifyResult", "verify"]
