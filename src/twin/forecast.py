"""Capacity forecasting + slope-based breach prediction.

Per `docs_netgraph/06-algorithm_notes.md` § "Slope detection" + § "Capacity
forecasting":

1. Fetch trailing window from historian.
2. Linear regression slope (least squares) over the window.
3. Detect breach: extrapolate to 85% threshold; return breach ETA.
4. Recommend action from the canonical 4-tuple
   (`expand_capacity`, `re_engineer_traffic`, `redistribute_services`,
    `schedule_maintenance`).

Iter 4 decision #10: when no real history is available (sim just
started) the `synthetic_trend` query parameter lets callers pass
`(current, slope_per_hour)` and get an answer immediately.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

from src.twin.historian import fetch_history

DEFAULT_BREACH_PCT = 85.0
DEFAULT_WINDOW_HOURS = 24 * 7  # 7 days

Action = Literal[
    "expand_capacity",
    "re_engineer_traffic",
    "redistribute_services",
    "schedule_maintenance",
    "no_action",
]


@dataclass(slots=True)
class CapacityForecast:
    device: str
    metric: str
    current_value: float
    slope_per_hour: float
    r_squared: float
    breach_threshold_pct: float
    will_breach: bool
    eta_hours: float | None
    eta_iso: str | None
    recommended_action: Action


def linregress(xs: list[float], ys: list[float]) -> tuple[float, float, float]:
    """Return (slope, intercept, r²). Slope unit = same as input axis."""
    n = len(xs)
    if n < 2:
        return 0.0, ys[0] if ys else 0.0, 0.0
    mean_x = sum(xs) / n
    mean_y = sum(ys) / n
    num = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys, strict=False))
    den_x = sum((x - mean_x) ** 2 for x in xs)
    den_y = sum((y - mean_y) ** 2 for y in ys)
    if den_x == 0:
        return 0.0, mean_y, 0.0
    slope = num / den_x
    intercept = mean_y - slope * mean_x
    r2 = (num ** 2) / (den_x * den_y) if den_y > 0 else 0.0
    return slope, intercept, r2


def recommend(
    current_value: float, slope_per_hour: float, will_breach: bool,
) -> Action:
    if not will_breach:
        return "no_action"
    if slope_per_hour >= 5.0:
        return "expand_capacity"
    if slope_per_hour >= 2.0:
        return "re_engineer_traffic"
    if slope_per_hour >= 1.0:
        return "redistribute_services"
    return "schedule_maintenance"


def project_breach(
    current_value: float,
    slope_per_hour: float,
    threshold_pct: float = DEFAULT_BREACH_PCT,
) -> tuple[bool, float | None]:
    """Return (will_breach, eta_hours)."""
    if current_value >= threshold_pct:
        # Already at or above threshold — ETA is now (0.0) regardless of
        # slope direction. Returning None would mislead callers into thinking
        # no breach is imminent when it has already occurred.
        return True, 0.0
    if slope_per_hour <= 0:
        return False, None
    remaining = threshold_pct - current_value
    eta = remaining / slope_per_hour
    return True, eta


async def forecast_real(
    device: str,
    metric: str,
    *,
    window_hours: int = DEFAULT_WINDOW_HOURS,
    threshold_pct: float = DEFAULT_BREACH_PCT,
) -> CapacityForecast:
    """Use real historian samples + linear regression."""
    history = await fetch_history(device, metric, limit=10_000)
    samples = history.get("items", [])
    if not samples:
        return CapacityForecast(
            device=device, metric=metric, current_value=0.0,
            slope_per_hour=0.0, r_squared=0.0,
            breach_threshold_pct=threshold_pct, will_breach=False,
            eta_hours=None, eta_iso=None, recommended_action="no_action",
        )
    if len(samples) < 2:
        current_val = float(samples[0].get("value", 0))
        return CapacityForecast(
            device=device, metric=metric, current_value=current_val,
            slope_per_hour=0.0, r_squared=0.0,
            breach_threshold_pct=threshold_pct,
            will_breach=current_val >= threshold_pct,
            eta_hours=None, eta_iso=None, recommended_action="no_action",
        )
    # H28: telemetry_for now returns oldest-first; no client-side reverse needed.
    t0 = _parse_iso(samples[0]["ts"]).timestamp()
    xs = [(_parse_iso(s["ts"]).timestamp() - t0) / 3600.0 for s in samples]
    ys = [float(s["value"]) for s in samples]
    slope, _intercept, r2 = linregress(xs, ys)
    current = ys[-1]
    will_breach, eta_h = project_breach(current, slope, threshold_pct)
    eta_iso = (
        (datetime.now(tz=UTC) + timedelta(hours=eta_h)).isoformat()
        if eta_h is not None else None
    )
    return CapacityForecast(
        device=device, metric=metric, current_value=current,
        slope_per_hour=slope, r_squared=r2,
        breach_threshold_pct=threshold_pct, will_breach=will_breach,
        eta_hours=eta_h, eta_iso=eta_iso,
        recommended_action=recommend(current, slope, will_breach),
    )


def forecast_synthetic(
    device: str,
    metric: str,
    *,
    current_value: float,
    slope_per_hour: float,
    threshold_pct: float = DEFAULT_BREACH_PCT,
) -> CapacityForecast:
    """Caller provides slope + current; useful when no history exists."""
    will_breach, eta_h = project_breach(current_value, slope_per_hour, threshold_pct)
    eta_iso = (
        (datetime.now(tz=UTC) + timedelta(hours=eta_h)).isoformat()
        if eta_h is not None else None
    )
    return CapacityForecast(
        device=device, metric=metric, current_value=current_value,
        slope_per_hour=slope_per_hour, r_squared=1.0,
        breach_threshold_pct=threshold_pct, will_breach=will_breach,
        eta_hours=eta_h, eta_iso=eta_iso,
        recommended_action=recommend(current_value, slope_per_hour, will_breach),
    )


def serialize(forecast: CapacityForecast) -> dict[str, object]:
    return asdict(forecast)


def _parse_iso(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


__all__ = [
    "Action",
    "CapacityForecast",
    "DEFAULT_BREACH_PCT",
    "DEFAULT_WINDOW_HOURS",
    "forecast_real",
    "forecast_synthetic",
    "linregress",
    "project_breach",
    "recommend",
    "serialize",
]
