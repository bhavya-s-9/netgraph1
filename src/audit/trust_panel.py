"""Trust Panel telemetry — model card + drift + fail-explanation accumulator.

Round-5 acceptance (Phase 5, criterion 5.4):
  - Model-data-lineage display (which LLM, version, training-corpus refresh,
    Orange-internal vs public source ratio).
  - Solver-vs-reality drift — predicted-vs-actual recovery time after every
    mitigation push. Surfaced as an agreement ratio with provenance.
  - Fail-explanation accumulator — when an agent returns INSUFFICIENT_DATA,
    log WHY (missing tool, solver timeout, abstain-too-eager).

The numbers here drive the `/audit/trust-panel` route which the React Trust
Panel page renders.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Literal

# Model card — what the operator must see before trusting an LLM answer.
# v2 hard-codes; v3 reads from the running LLM client config.
MODEL_CARD: dict[str, str | int | float] = {
    "model_family": "Claude",
    "model_id": "claude-opus-4-7",
    "context_window": 1_000_000,
    "training_corpus_cutoff": "2026-01",
    "orange_internal_data_share_pct": 0,  # zero — public-trained baseline
    "narrative_only": True,
    "narrative_only_explanation": (
        "Netgraph does not ask the LLM to do math. Solvers compute "
        "(feasibility / paths / impact / mitigation / planning). The LLM "
        "narrates the solver's structured output."
    ),
    "approved_by": "EP Architecture Review 2026-06",
}


# ───────────────────────────── solver-vs-reality drift ───────────────────────


@dataclass(frozen=True, slots=True)
class DriftSample:
    push_id: str
    intent_kind: str
    predicted_recovery_seconds: float
    actual_recovery_seconds: float
    sampled_at: datetime

    @property
    def agreement_ratio(self) -> float:
        """1.0 = perfect agreement. Reality longer than prediction → ratio <1.
        Reality shorter → ratio >1. We clamp to [0, 2] for display."""
        if self.predicted_recovery_seconds <= 0:
            return 0.0
        ratio = self.predicted_recovery_seconds / max(
            self.actual_recovery_seconds, 1.0,
        )
        return min(2.0, max(0.0, ratio))


@dataclass
class DriftTracker:
    _samples: list[DriftSample] = field(default_factory=list)

    def record(
        self,
        *,
        push_id: str, intent_kind: str,
        predicted_recovery_seconds: float, actual_recovery_seconds: float,
        sampled_at: datetime | None = None,
    ) -> DriftSample:
        s = DriftSample(
            push_id=push_id, intent_kind=intent_kind,
            predicted_recovery_seconds=predicted_recovery_seconds,
            actual_recovery_seconds=actual_recovery_seconds,
            sampled_at=sampled_at or datetime.now(UTC),
        )
        self._samples.append(s)
        return s

    def summary(self, *, days: int = 30) -> dict[str, float | int]:
        cutoff = datetime.now(UTC) - timedelta(days=days)
        recent = [s for s in self._samples if s.sampled_at >= cutoff]
        if not recent:
            return {"sample_count": 0, "mean_agreement": 0.0, "median_agreement": 0.0}
        ratios = sorted(s.agreement_ratio for s in recent)
        mean = sum(ratios) / len(ratios)
        median = ratios[len(ratios) // 2]
        return {
            "sample_count": len(recent),
            "mean_agreement": round(mean, 3),
            "median_agreement": round(median, 3),
            "min_agreement": round(min(ratios), 3),
            "max_agreement": round(max(ratios), 3),
        }

    def samples(self, *, limit: int = 50) -> list[DriftSample]:
        return self._samples[-limit:]

    def reset(self) -> None:
        self._samples.clear()


_DRIFT = DriftTracker()


def drift_tracker() -> DriftTracker:
    return _DRIFT


# ───────────────────────────── fail-explanation accumulator ──────────────────


FailReason = Literal[
    "missing_tool",
    "mandatory_tool_not_called",
    "solver_timeout",
    "tool_cap_exceeded",
    "time_budget_exceeded",
    "validation_failed",
    "abstain_floor_not_met",
    "lock_conflict",
    "schrems_check_failed",
    "no_path_found",
    "other",
]


@dataclass(frozen=True, slots=True)
class FailRecord:
    agent_name: str
    reason: FailReason
    prompt_excerpt: str
    occurred_at: datetime
    trace_id: str | None


@dataclass
class FailAccumulator:
    _records: list[FailRecord] = field(default_factory=list)

    def record(
        self, *,
        agent_name: str, reason: FailReason, prompt: str,
        trace_id: str | None = None,
    ) -> FailRecord:
        rec = FailRecord(
            agent_name=agent_name, reason=reason,
            prompt_excerpt=prompt[:200],
            occurred_at=datetime.now(UTC),
            trace_id=trace_id,
        )
        self._records.append(rec)
        return rec

    def summary(self, *, days: int = 30) -> dict[str, int | dict[str, int]]:
        cutoff = datetime.now(UTC) - timedelta(days=days)
        recent = [r for r in self._records if r.occurred_at >= cutoff]
        by_reason = Counter(r.reason for r in recent)
        by_agent = Counter(r.agent_name for r in recent)
        return {
            "total": len(recent),
            "by_reason": dict(by_reason),
            "by_agent": dict(by_agent),
        }

    def list(self, *, limit: int = 50) -> list[FailRecord]:
        return self._records[-limit:]

    def reset(self) -> None:
        self._records.clear()


_FAILS = FailAccumulator()


def fail_accumulator() -> FailAccumulator:
    return _FAILS


# ───────────────────────────── override tracker ───────────────────────────────


@dataclass
class OverrideTracker:
    """Operator-rejected agent proposals — a distrust signal."""
    _overrides: list[tuple[datetime, str, str]] = field(default_factory=list)
    # (occurred_at, agent_name, reason)

    def record(self, *, agent_name: str, reason: str) -> None:
        self._overrides.append((datetime.now(UTC), agent_name, reason))

    def count_last_days(self, days: int = 30) -> int:
        cutoff = datetime.now(UTC) - timedelta(days=days)
        return sum(1 for ts, _, _ in self._overrides if ts >= cutoff)

    def reset(self) -> None:
        self._overrides.clear()


_OVERRIDES = OverrideTracker()


def override_tracker() -> OverrideTracker:
    return _OVERRIDES


# ───────────────────────────── panel composer ────────────────────────────────


def trust_panel_payload() -> dict:
    from src.audit.chain import chain
    c = chain()
    verify_report = c.verify()
    return {
        "model_card": MODEL_CARD,
        "audit_chain": {
            "head_hash": verify_report.head_hash,
            "ok": verify_report.ok,
            "checked_records": verify_report.checked,
            "first_bad_seq": verify_report.first_bad_seq,
            "reason": verify_report.reason,
        },
        "solver_vs_reality": drift_tracker().summary(days=30),
        "override_count_30d": override_tracker().count_last_days(30),
        "fail_accumulator": fail_accumulator().summary(days=30),
    }
