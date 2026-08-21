"""Per-service-class rule engine.

Round-5 Phase 2 acceptance:
  * Per-class thresholds turn raw network state into customer-impact severity.
  * SLA-budget-burn awareness — fire on cumulative outage approaching limit,
    not on every breach event.
  * Customer-specific rider overlay — anchors with tighter thresholds.

Rules table loaded from `data/service_class_rules.yaml`. Severity ladder:
  OK → LOW → MEDIUM → HIGH → BREACH.
LOW = within tolerance, MEDIUM = warn threshold, HIGH = approaching breach,
BREACH = beyond breach threshold.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml

_RULES_YAML = Path(__file__).resolve().parents[2] / "data" / "service_class_rules.yaml"

Severity = Literal["OK", "LOW", "MEDIUM", "HIGH", "BREACH"]
MINUTES_IN_MONTH = 30 * 24 * 60


@lru_cache(maxsize=1)
def _load() -> dict[str, Any]:
    if not _RULES_YAML.exists():
        return {"classes": {}, "availability_targets": {}, "sla_riders": {}}
    return yaml.safe_load(_RULES_YAML.read_text(encoding="utf-8"))


def reload_rules() -> None:
    _load.cache_clear()


@dataclass(frozen=True, slots=True)
class ClassThresholds:
    latency_warn: float
    latency_breach: float
    loss_warn: float
    loss_breach: float
    jitter_warn: float
    jitter_breach: float


def thresholds_for(service_class: str) -> ClassThresholds | None:
    classes = _load().get("classes", {})
    row = classes.get(service_class)
    if row is None:
        return None
    return ClassThresholds(
        latency_warn=float(row.get("latency_ms", {}).get("warn", 1e9)),
        latency_breach=float(row.get("latency_ms", {}).get("breach", 1e9)),
        loss_warn=float(row.get("loss_pct", {}).get("warn", 100.0)),
        loss_breach=float(row.get("loss_pct", {}).get("breach", 100.0)),
        jitter_warn=float(row.get("jitter_ms", {}).get("warn", 1e9)),
        jitter_breach=float(row.get("jitter_ms", {}).get("breach", 1e9)),
    )


def _customer_rider(customer_id: str | None) -> dict[str, float]:
    if customer_id is None:
        return {}
    return dict(_load().get("sla_riders", {}).get(customer_id, {}) or {})


def _apply_rider(t: ClassThresholds, rider: dict[str, float]) -> ClassThresholds:
    """Audit gap #7: honour latency, loss, AND jitter multipliers from the
    customer rider YAML. Previously only `latency_ms_multiplier` was read.
    """
    lm = float(rider.get("latency_ms_multiplier", 1.0))
    pm = float(rider.get("loss_pct_multiplier", 1.0))
    jm = float(rider.get("jitter_ms_multiplier", 1.0))
    return ClassThresholds(
        latency_warn=t.latency_warn * lm,
        latency_breach=t.latency_breach * lm,
        loss_warn=t.loss_warn * pm,
        loss_breach=t.loss_breach * pm,
        jitter_warn=t.jitter_warn * jm,
        jitter_breach=t.jitter_breach * jm,
    )


@dataclass(frozen=True, slots=True)
class Measurement:
    latency_ms: float
    loss_pct: float
    jitter_ms: float


@dataclass(frozen=True, slots=True)
class ImpactVerdict:
    severity: Severity
    triggering_metrics: tuple[str, ...]
    thresholds_applied: ClassThresholds
    rider_applied: bool
    explanation: str


def _severity_for_metric(value: float, warn: float, breach: float) -> Severity:
    """Audit gap #8: at the contracted breach threshold, severity must be
    BREACH. The previous ladder shifted everything down a notch (BREACH only
    at value ≥ breach × 1.25, HIGH at breach), so a customer crossing the
    line was mis-categorised as HIGH.

    Ladder:
      ≥ breach              → BREACH
      ≥ warn + 0.5×(breach-warn) → HIGH (upper half of warn→breach band)
      ≥ warn                → MEDIUM
      ≥ warn × 0.5          → LOW
      else                  → OK
    """
    if value >= breach:
        return "BREACH"
    if warn < breach and value >= warn + 0.5 * (breach - warn):
        return "HIGH"
    if value >= warn:
        return "MEDIUM"
    if value >= warn * 0.5:
        return "LOW"
    return "OK"


_SEVERITY_RANK: dict[Severity, int] = {
    "OK": 0, "LOW": 1, "MEDIUM": 2, "HIGH": 3, "BREACH": 4,
}


def evaluate(
    *,
    service_class: str,
    measurement: Measurement,
    customer_id: str | None = None,
) -> ImpactVerdict:
    base = thresholds_for(service_class)
    if base is None:
        return ImpactVerdict(
            severity="OK",
            triggering_metrics=(),
            thresholds_applied=ClassThresholds(
                latency_warn=1e9, latency_breach=1e9,
                loss_warn=100, loss_breach=100,
                jitter_warn=1e9, jitter_breach=1e9,
            ),
            rider_applied=False,
            explanation=f"unknown service_class {service_class!r}",
        )
    rider = _customer_rider(customer_id)
    thresholds = _apply_rider(base, rider) if rider else base

    per_metric: dict[str, Severity] = {
        "latency": _severity_for_metric(
            measurement.latency_ms, thresholds.latency_warn, thresholds.latency_breach
        ),
        "loss": _severity_for_metric(
            measurement.loss_pct, thresholds.loss_warn, thresholds.loss_breach
        ),
        "jitter": _severity_for_metric(
            measurement.jitter_ms, thresholds.jitter_warn, thresholds.jitter_breach
        ),
    }
    worst = max(per_metric.values(), key=lambda s: _SEVERITY_RANK[s])
    triggering = tuple(k for k, v in per_metric.items() if v == worst and v != "OK")
    return ImpactVerdict(
        severity=worst,
        triggering_metrics=triggering,
        thresholds_applied=thresholds,
        rider_applied=bool(rider),
        explanation=(
            f"per-metric: latency={per_metric['latency']}, "
            f"loss={per_metric['loss']}, jitter={per_metric['jitter']}; "
            f"rider_applied={bool(rider)}"
        ),
    )


# ───────────────────────────── SLA budget burn ─────────────────────────────────


@dataclass(frozen=True, slots=True)
class OutageInterval:
    started_at: datetime
    ended_at: datetime | None  # None == ongoing

    def minutes_at(self, now: datetime) -> float:
        end = self.ended_at or now
        return max(0.0, (end - self.started_at).total_seconds() / 60.0)


@dataclass
class SlaBudgetReport:
    tier: str
    monthly_allowance_minutes: float
    consumed_minutes: float
    remaining_minutes: float
    consumed_pct: float
    severity: Severity
    forecast_breach_at: datetime | None


def availability_allowance_minutes(tier: str) -> float:
    target = float(_load().get("availability_targets", {}).get(tier, 0.99))
    return round((1 - target) * MINUTES_IN_MONTH, 3)


def burn_report(
    tier: str,
    outages_this_month: list[OutageInterval],
    *,
    now: datetime | None = None,
    avg_outage_per_day_minutes: float | None = None,
) -> SlaBudgetReport:
    """Compute SLA-burn severity.

    Round-5 critical: fire HIGH only when within 12% of breach, BREACH when
    consumed > allowance. Avoid alert-on-every-event noise.
    """
    moment = now or datetime.now(UTC)
    allowance = availability_allowance_minutes(tier)
    consumed = sum(o.minutes_at(moment) for o in outages_this_month)
    remaining = max(0.0, allowance - consumed)
    pct = (consumed / allowance) if allowance > 0 else 0.0

    if pct >= 1.0:
        sev: Severity = "BREACH"
    elif pct >= 0.88:
        sev = "HIGH"
    elif pct >= 0.6:
        sev = "MEDIUM"
    elif pct >= 0.3:
        sev = "LOW"
    else:
        sev = "OK"

    forecast: datetime | None = None
    if avg_outage_per_day_minutes is not None and avg_outage_per_day_minutes > 0:
        days_left = remaining / avg_outage_per_day_minutes
        if 0 < days_left < 365:
            forecast = moment + timedelta(days=days_left)

    return SlaBudgetReport(
        tier=tier,
        monthly_allowance_minutes=allowance,
        consumed_minutes=round(consumed, 3),
        remaining_minutes=round(remaining, 3),
        consumed_pct=round(pct, 4),
        severity=sev,
        forecast_breach_at=forecast,
    )
