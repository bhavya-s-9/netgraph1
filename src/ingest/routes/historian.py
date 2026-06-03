"""Historian read endpoints — counter time-series + slope."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from src.ingest.historian_backend import get_backend

router = APIRouter(prefix="/historian", tags=["ingest", "historian"])


@router.get("/{device}/{metric}")
async def get_history(
    device: str,
    metric: str,
    limit: int = Query(default=1024, ge=1, le=10_000),
) -> dict[str, Any]:
    samples = get_backend().telemetry_for(device, metric, limit=limit)
    return {
        "device": device,
        "metric": metric,
        "count": len(samples),
        "items": [
            {
                "ts": s.recorded_at.isoformat(),
                "value": s.metric_value,
                "labels": s.labels,
            }
            for s in samples
        ],
    }


@router.get("/{device}/slope/{metric}")
async def get_slope(
    device: str,
    metric: str,
    window: int = Query(default=3600, ge=60, le=86400),
) -> dict[str, Any]:
    """Linear regression slope per `06-algorithm_notes.md` § Slope detection.

    Iter 3 returns naive least-squares slope over the historian window;
    the predictive agent (Iter 6) layers on top. Backend selected per
    ``settings.telemetry_backend`` (Iter 4 deep-gap C).
    """
    samples = get_backend().telemetry_for(device, metric, limit=4096)
    if len(samples) < 2:
        return {"device": device, "metric": metric, "slope": 0.0, "n": len(samples)}
    # H28: telemetry_for returns oldest-first; no reverse needed.
    t0 = samples[0].recorded_at.timestamp()
    xs = [s.recorded_at.timestamp() - t0 for s in samples]
    ys = [s.metric_value for s in samples]
    slope = _slope(xs, ys)
    return {
        "device": device,
        "metric": metric,
        "slope_per_sec": slope,
        "slope_per_hour": slope * 3600.0,
        "n": len(samples),
        "window": window,
    }


def _slope(xs: list[float], ys: list[float]) -> float:
    n = len(xs)
    if n < 2:
        return 0.0
    mean_x = sum(xs) / n
    mean_y = sum(ys) / n
    num = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys, strict=False))
    den = sum((x - mean_x) ** 2 for x in xs)
    if den == 0:
        return 0.0
    return num / den


__all__ = ["router"]
