"""Forecasting endpoints.

`/forecast/device/{hostname}` covers one device × metric.
`/forecast/capacity` is the top-N predicted breaches across the fleet.
"""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from src.common.logging import logger
from src.twin.forecast import (
    forecast_real,
    forecast_synthetic,
    serialize,
)
from src.twin.store import get_store

router = APIRouter(prefix="/forecast", tags=["twin", "forecast"])


@router.get("/device/{hostname}")
async def forecast_device(
    hostname: str,
    metric: str = Query(default="cpu_pct"),  # noqa: B008
    threshold: float = Query(default=85.0, ge=0.0, le=100.0),  # noqa: B008
    synthetic_current: float | None = Query(default=None, alias="synthetic_current"),  # noqa: B008
    synthetic_slope: float | None = Query(default=None, alias="synthetic_slope"),  # noqa: B008
) -> dict[str, Any]:
    """Per Iter 4 decision #10: `synthetic_current` + `synthetic_slope`
    let callers bypass the historian when no real data exists yet."""
    if synthetic_current is not None and synthetic_slope is not None:
        result = forecast_synthetic(
            hostname, metric,
            current_value=synthetic_current,
            slope_per_hour=synthetic_slope,
            threshold_pct=threshold,
        )
        return serialize(result)
    result = await forecast_real(hostname, metric, threshold_pct=threshold)
    return serialize(result)


@router.get("/capacity")
async def forecast_capacity(
    metric: str = Query(default="cpu_pct"),  # noqa: B008
    threshold: float = Query(default=85.0, ge=0.0, le=100.0),  # noqa: B008
    top: int = Query(default=10, ge=1, le=200),  # noqa: B008
) -> dict[str, Any]:
    """Top-N devices likely to breach for the chosen metric."""
    store = get_store()
    devices = await store.list_devices(limit=top * 10)
    if not devices:
        raise HTTPException(503, {"error": "no_devices_loaded"})
    hosts = [str(d["hostname"]) for d in devices if d.get("hostname")]
    # Fan out per-device forecasts concurrently. Earlier code awaited
    # sequentially, taking ~20s on /forecast/capacity at fleet scale.
    raw = await asyncio.gather(
        *(forecast_real(h, metric, threshold_pct=threshold) for h in hosts),
        return_exceptions=True,
    )
    forecasts: list[dict[str, Any]] = []
    for host, item in zip(hosts, raw, strict=True):
        if isinstance(item, BaseException):
            logger.bind(process="twin").warning(
                "forecast skipped", device=host, error=str(item),
            )
            continue
        forecasts.append(serialize(item))
    forecasts.sort(
        key=lambda f: (
            not f["will_breach"],
            f["eta_hours"] if f["eta_hours"] is not None else float("inf"),
        ),
    )
    return {"metric": metric, "threshold_pct": threshold, "items": forecasts[:top]}


__all__ = ["router"]
