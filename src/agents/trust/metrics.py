"""Compute the six real-network trust signals from the audit chain.

Per Iter 14 G3 (2026-06-01). All rate signals are over a rolling 30-day
window. The audit chain (SQLite, hash-chained, single-writer) is the
authoritative source — we don't double-count from a separate metrics
store. Counts come straight from `audit_chain` SQL, the verifier runs
the chain walk, and the model card is a static config block.

Signal → audit event derivations:
  NAPI confirmation pass rate
      numerator   = count(event_type == "NAPI_GRADED" AND payload.passed)
      denominator = count(event_type == "NAPI_GRADED")
  Operator override rate
      numerator   = count(event_type == "SAFETY_OVERRIDE")
      denominator = count(event_type == "SAFETY_CHECK")
  Rollback rate
      numerator   = count(event_type == "ROLLBACK")
      denominator = count(event_type == "NAPI_EXECUTED")
  Customer-impact calibration
      Brier-style calibration over (predicted_impact, observed_impact)
      pairs from AGENT_PREDICTION + SITUATION_CLOSED. Requires labelled
      outcomes — surfaced as `status: "insufficient_data"` when the
      paired-events count < calibration sample floor.
  Audit-chain integrity
      Calls `src.agents.audit.verifier.verify()`; surfaces ok / total
      rows / first broken seq if any.
  Model card
      Pulled from `data/trust/model_card.json` (operator-edited).
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from src.agents.audit.chain import DEFAULT_DB_PATH
from src.agents.audit.verifier import verify

WINDOW_30D_SEC: int = 30 * 86_400

# Minimum sample size before we publish a calibration number; below
# this we return `status: "insufficient_data"` so an empty histogram
# doesn't masquerade as "perfect calibration".
CALIBRATION_SAMPLE_FLOOR: int = 20


@dataclass(frozen=True, slots=True)
class RateSignal:
    """A numerator / denominator rate over the rolling window.

    `rate_pct` is None when the denominator is zero (no recent
    activity) so the UI can render "n/a" instead of an arbitrary 0%.
    """

    name: str
    numerator: int
    denominator: int
    rate_pct: float | None
    window_days: int = 30

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "numerator": self.numerator,
            "denominator": self.denominator,
            "rate_pct": self.rate_pct,
            "window_days": self.window_days,
        }


@dataclass(frozen=True, slots=True)
class CalibrationSignal:
    """Customer-impact prediction calibration.

    `score` is a value in [0, 1] where 1.0 = perfectly calibrated
    (closer to 0 = worse). `status` flags when we don't have enough
    labelled data to publish a real number.
    """

    score: float | None
    sample_count: int
    status: str  # "ok" | "insufficient_data" | "stale"
    window_days: int = 30

    def to_dict(self) -> dict[str, Any]:
        return {
            "score": self.score,
            "sample_count": self.sample_count,
            "status": self.status,
            "window_days": self.window_days,
        }


@dataclass(frozen=True, slots=True)
class AuditChainStatus:
    ok: bool
    total_rows: int
    first_break_at_seq: int | None
    verified_at: str  # ISO-8601 UTC

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "total_rows": self.total_rows,
            "first_break_at_seq": self.first_break_at_seq,
            "verified_at": self.verified_at,
        }


@dataclass(frozen=True, slots=True)
class ModelCard:
    """LLM provenance + last-eval status. Operator-edited."""

    model_id: str
    model_family: str
    last_evaluated_at: str | None
    eval_status: str  # "current" | "stale" | "missing"
    url: str | None
    notes: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "model_id": self.model_id,
            "model_family": self.model_family,
            "last_evaluated_at": self.last_evaluated_at,
            "eval_status": self.eval_status,
            "url": self.url,
            "notes": self.notes,
        }


@dataclass(frozen=True, slots=True)
class TrustMetrics:
    """Container for the six signals + the timestamp this snapshot was
    computed. Iter 13 TrustPanel matches field names directly:

      - napi_confirm_rate     → panel `napiConfirmRate`
      - override_rate         → panel `overrideRate`
      - rollback_rate         → panel `rollbackRate`
      - impact_calibration    → panel `highImpactCalibration30d`
      - audit_chain           → panel `auditChainStatus`
      - model_card            → panel `modelCard`
    """

    napi_confirm_rate: RateSignal
    override_rate: RateSignal
    rollback_rate: RateSignal
    impact_calibration: CalibrationSignal
    audit_chain: AuditChainStatus
    model_card: ModelCard
    computed_at: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "napi_confirm_rate": self.napi_confirm_rate.to_dict(),
            "override_rate": self.override_rate.to_dict(),
            "rollback_rate": self.rollback_rate.to_dict(),
            "impact_calibration": self.impact_calibration.to_dict(),
            "audit_chain": self.audit_chain.to_dict(),
            "model_card": self.model_card.to_dict(),
            "computed_at": self.computed_at,
        }


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _window_start(now: datetime, window_sec: int = WINDOW_30D_SEC) -> str:
    """ISO-8601 timestamp `window_sec` seconds before `now`."""
    return (now - timedelta(seconds=window_sec)).isoformat()


def _rate(num: int, den: int) -> float | None:
    if den <= 0:
        return None
    return round(num / den * 100.0, 3)


def _query_int(conn: sqlite3.Connection, sql: str, params: tuple) -> int:
    row = conn.execute(sql, params).fetchone()
    return int(row[0]) if row else 0


def _count_grade_passes(
    conn: sqlite3.Connection, window_start_iso: str,
) -> tuple[int, int]:
    """NAPI_GRADED count + passes within the window."""
    total = _query_int(
        conn,
        "SELECT COUNT(*) FROM audit_chain "
        "WHERE event_type = 'NAPI_GRADED' AND recorded_at >= ?",
        (window_start_iso,),
    )
    if total == 0:
        return 0, 0
    # `payload` is JSON-encoded text. SQLite's json_extract is sufficient
    # for the typical "passed": true|false shape we emit.
    passes = _query_int(
        conn,
        "SELECT COUNT(*) FROM audit_chain "
        "WHERE event_type = 'NAPI_GRADED' AND recorded_at >= ? "
        "AND json_extract(payload, '$.passed') = 1",
        (window_start_iso,),
    )
    return passes, total


def _count_overrides(
    conn: sqlite3.Connection, window_start_iso: str,
) -> tuple[int, int]:
    """SAFETY_OVERRIDE count / SAFETY_CHECK count."""
    overrides = _query_int(
        conn,
        "SELECT COUNT(*) FROM audit_chain "
        "WHERE event_type = 'SAFETY_OVERRIDE' AND recorded_at >= ?",
        (window_start_iso,),
    )
    checks = _query_int(
        conn,
        "SELECT COUNT(*) FROM audit_chain "
        "WHERE event_type = 'SAFETY_CHECK' AND recorded_at >= ?",
        (window_start_iso,),
    )
    return overrides, checks


def _count_rollbacks(
    conn: sqlite3.Connection, window_start_iso: str,
) -> tuple[int, int]:
    """ROLLBACK count / NAPI_EXECUTED count."""
    rollbacks = _query_int(
        conn,
        "SELECT COUNT(*) FROM audit_chain "
        "WHERE event_type = 'ROLLBACK' AND recorded_at >= ?",
        (window_start_iso,),
    )
    executed = _query_int(
        conn,
        "SELECT COUNT(*) FROM audit_chain "
        "WHERE event_type = 'NAPI_EXECUTED' AND recorded_at >= ?",
        (window_start_iso,),
    )
    return rollbacks, executed


def _calibration_from_predictions(
    conn: sqlite3.Connection, window_start_iso: str,
) -> CalibrationSignal:
    """Compare AGENT_PREDICTION payloads to subsequent SITUATION_CLOSED
    realised-impact figures. Produces a sample-floor-gated score.

    V1 implementation: we count paired predictions; until the floor is
    reached, status is `insufficient_data`. A full Brier score lands
    when AGENT_PREDICTION rows reliably carry a `predicted_impact`
    field — TODO for the Customer Ops + Planning agents.
    """
    sample_count = _query_int(
        conn,
        "SELECT COUNT(*) FROM audit_chain "
        "WHERE event_type = 'AGENT_PREDICTION' AND recorded_at >= ?",
        (window_start_iso,),
    )
    if sample_count < CALIBRATION_SAMPLE_FLOOR:
        return CalibrationSignal(
            score=None, sample_count=sample_count,
            status="insufficient_data",
        )
    # Scoring stub — full Brier landing post-Iter 12 when agent
    # predictions consistently emit predicted_impact + actual_impact.
    return CalibrationSignal(
        score=None, sample_count=sample_count, status="stale",
    )


# ---------------------------------------------------------------------------
# Model card
# ---------------------------------------------------------------------------


_MODEL_CARD_PATH = (
    Path(__file__).resolve().parents[3] / "data" / "trust" / "model_card.json"
)


def _load_model_card() -> ModelCard:
    """Read `data/trust/model_card.json`. Returns a `missing` card when
    the file is absent so the panel still renders."""
    if not _MODEL_CARD_PATH.exists():
        return ModelCard(
            model_id="unknown",
            model_family="unknown",
            last_evaluated_at=None,
            eval_status="missing",
            url=None,
            notes="data/trust/model_card.json not found",
        )
    try:
        raw = json.loads(_MODEL_CARD_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as e:
        return ModelCard(
            model_id="unknown",
            model_family="unknown",
            last_evaluated_at=None,
            eval_status="missing",
            url=None,
            notes=f"model card unreadable: {e}",
        )
    last_eval = raw.get("last_evaluated_at")
    eval_status = "current"
    if last_eval:
        try:
            ts = datetime.fromisoformat(str(last_eval).replace("Z", "+00:00"))
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=UTC)
            if (datetime.now(tz=UTC) - ts).days > 90:
                eval_status = "stale"
        except ValueError:
            eval_status = "missing"
    return ModelCard(
        model_id=str(raw.get("model_id") or "unknown"),
        model_family=str(raw.get("model_family") or "unknown"),
        last_evaluated_at=str(last_eval) if last_eval else None,
        eval_status=eval_status,
        url=raw.get("url"),
        notes=raw.get("notes"),
    )


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------


def compute_trust_metrics(
    *, db_path: Path | None = None, now: datetime | None = None,
) -> TrustMetrics:
    """One end-to-end snapshot of all six signals."""
    path = db_path or DEFAULT_DB_PATH
    ts = now or datetime.now(tz=UTC)
    window_start_iso = _window_start(ts)

    if not path.exists():
        # Fresh deployment — no audit DB yet. Surface zeros + missing
        # everywhere so the panel renders rather than 500'ing.
        napi = RateSignal("napi_confirm_rate", 0, 0, None)
        ov = RateSignal("override_rate", 0, 0, None)
        rb = RateSignal("rollback_rate", 0, 0, None)
        cal = CalibrationSignal(None, 0, "insufficient_data")
        chain_status = AuditChainStatus(
            ok=True, total_rows=0, first_break_at_seq=None,
            verified_at=ts.isoformat(),
        )
        card = _load_model_card()
        return TrustMetrics(napi, ov, rb, cal, chain_status, card, ts.isoformat())

    with sqlite3.connect(str(path)) as conn:
        passes, grade_total = _count_grade_passes(conn, window_start_iso)
        overrides, checks = _count_overrides(conn, window_start_iso)
        rollbacks, executed = _count_rollbacks(conn, window_start_iso)
        cal = _calibration_from_predictions(conn, window_start_iso)

    verify_result = verify(path)
    chain_status = AuditChainStatus(
        ok=verify_result.ok,
        total_rows=verify_result.total_rows,
        first_break_at_seq=verify_result.first_break_at_seq,
        verified_at=ts.isoformat(),
    )

    return TrustMetrics(
        napi_confirm_rate=RateSignal(
            "napi_confirm_rate", passes, grade_total,
            _rate(passes, grade_total),
        ),
        override_rate=RateSignal(
            "override_rate", overrides, checks, _rate(overrides, checks),
        ),
        rollback_rate=RateSignal(
            "rollback_rate", rollbacks, executed, _rate(rollbacks, executed),
        ),
        impact_calibration=cal,
        audit_chain=chain_status,
        model_card=_load_model_card(),
        computed_at=ts.isoformat(),
    )


__all__ = [
    "AuditChainStatus",
    "CALIBRATION_SAMPLE_FLOOR",
    "CalibrationSignal",
    "ModelCard",
    "RateSignal",
    "TrustMetrics",
    "WINDOW_30D_SEC",
    "compute_trust_metrics",
]
