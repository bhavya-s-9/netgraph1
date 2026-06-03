"""Twin historian — read-through to Ingest + 15-day synthetic backfill.

Per Iter 4 decision #4: Twin doesn't maintain a duplicate counter store.
`/twin/historian/{device}/{metric}` proxies to Ingest's existing
`/historian/{device}/{metric}` so there's a single source of truth.

Per Iter 4 decision #10: at Twin bootstrap we synthesise 15 days of
historian data per device × counter using the same mean-reverting walk
the live drift simulator uses. That way forecasting + capacity tests
have realistic-shaped data immediately instead of waiting for 15 days
of wall-clock soak.

The synth path POSTs into Ingest's `/ingest/telemetry` endpoint so the
data flows through the same path as live samples; no second writer.
"""

from __future__ import annotations

import asyncio
import math
import random
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from src.common.config import settings
from src.common.logging import logger

DEFAULT_DAYS = 15
DEFAULT_INTERVAL_SEC = 60


# Module-level singleton — opening a fresh `AsyncClient` per call (the
# pre-fix path) burned a TLS handshake + TCP connect per device-metric
# query, turning /forecast/capacity into a connection storm.
_CLIENT: httpx.AsyncClient | None = None
_CLIENT_LOCK = asyncio.Lock()


async def _client() -> httpx.AsyncClient:
    global _CLIENT
    if _CLIENT is None or _CLIENT.is_closed:
        async with _CLIENT_LOCK:
            if _CLIENT is None or _CLIENT.is_closed:
                _CLIENT = httpx.AsyncClient(
                    timeout=5.0,
                    base_url=settings.ingest_base,
                    limits=httpx.Limits(max_connections=64, max_keepalive_connections=32),
                )
    return _CLIENT


async def close_client() -> None:
    """Process shutdown hook — call from FastAPI lifespan teardown."""
    global _CLIENT
    if _CLIENT is not None and not _CLIENT.is_closed:
        await _CLIENT.aclose()
    _CLIENT = None


def _common_headers() -> dict[str, str]:
    return {
        "X-Inter-Service-Key": settings.inter_service_key,
        "X-Tenant-Id": settings.default_tenant_id,
    }


async def fetch_history(
    device: str, metric: str, *, limit: int = 1024,
) -> dict[str, Any]:
    """Proxy a history query to Ingest."""
    client = await _client()
    resp = await client.get(
        f"/historian/{device}/{metric}",
        params={"limit": limit},
        headers=_common_headers(),
    )
    resp.raise_for_status()
    data: dict[str, Any] = resp.json()
    return data


async def fetch_slope(
    device: str, metric: str, *, window: int = 3600,
) -> dict[str, Any]:
    """Proxy a slope query to Ingest."""
    client = await _client()
    resp = await client.get(
        f"/historian/{device}/slope/{metric}",
        params={"window": window},
        headers=_common_headers(),
    )
    resp.raise_for_status()
    data: dict[str, Any] = resp.json()
    return data


async def synthesise_history(
    devices: list[dict[str, Any]],
    *,
    metrics: tuple[str, ...] = ("cpu_pct", "mem_pct", "temperature_c"),
    days: int = DEFAULT_DAYS,
    interval_sec: int = DEFAULT_INTERVAL_SEC,
    seed: int = 42,
) -> int:
    """Fill Ingest's historian with `days` of mean-reverting drift.

    Returns the number of samples posted. Designed for one-shot use at
    Twin bootstrap; large fleets ⇒ thousands of samples per metric, so
    we batch into 500-sample HTTP POSTs.
    """
    rng = random.Random(seed)
    samples: list[dict[str, Any]] = []
    now = datetime.now(tz=UTC)
    start = now - timedelta(days=days)
    total_ticks = int(days * 86400 / interval_sec)

    for device in devices:
        hostname = device.get("hostname")
        if not hostname:
            continue
        for metric in metrics:
            spec = _spec_for_metric(metric)
            value = spec["baseline"]
            for tick in range(total_ticks):
                ts = start + timedelta(seconds=tick * interval_sec)
                value = _step(value, spec, tick, rng)
                samples.append({
                    "device": str(hostname),
                    "metric": metric,
                    "value": round(value, 3),
                    "ts": ts.isoformat(),
                })
    return await _post_batches(samples)


async def _post_batches(samples: list[dict[str, Any]]) -> int:
    """POST in 500-sample chunks. Raises RuntimeError if any batch fails."""
    posted = 0
    failed_batches: list[tuple[int, str]] = []
    async with httpx.AsyncClient(timeout=10.0) as client:
        for i in range(0, len(samples), 500):
            batch = samples[i:i + 500]
            try:
                resp = await client.post(
                    f"{settings.ingest_base}/ingest/telemetry",
                    json={"samples": batch},
                    headers={
                        "X-Inter-Service-Key": settings.inter_service_key,
                        "X-Tenant-Id": settings.default_tenant_id,
                    },
                )
                resp.raise_for_status()
                payload = resp.json()
                posted += int(payload.get("written", 0))
            except asyncio.CancelledError:
                raise
            except (httpx.HTTPError, TimeoutError) as e:
                logger.bind(process="twin").warning(
                    "historian backfill batch failed", error=str(e),
                    batch_offset=i, batch_size=len(batch),
                )
                failed_batches.append((i, str(e)))
    if failed_batches:
        offsets = ", ".join(str(o) for o, _ in failed_batches[:5])
        raise RuntimeError(
            f"historian backfill: {len(failed_batches)} batch(es) failed "
            f"(offsets {offsets}); {posted} samples written before first failure",
        )
    return posted


def _spec_for_metric(metric: str) -> dict[str, float]:
    """Mirror `src/sim/telemetry/counters.py` defaults so synthesised
    series matches the live drift profile."""
    if metric == "cpu_pct":
        return {"baseline": 30.0, "amplitude": 15.0, "noise": 2.0,
                "min": 0.0, "max": 100.0, "drift_pull": 0.1}
    if metric == "mem_pct":
        return {"baseline": 50.0, "amplitude": 5.0, "noise": 1.0,
                "min": 0.0, "max": 100.0, "drift_pull": 0.1}
    if metric == "temperature_c":
        return {"baseline": 38.0, "amplitude": 5.0, "noise": 0.5,
                "min": 10.0, "max": 80.0, "drift_pull": 0.1}
    return {"baseline": 50.0, "amplitude": 10.0, "noise": 1.0,
            "min": 0.0, "max": 100.0, "drift_pull": 0.1}


def _step(value: float, spec: dict[str, float], tick: int,
          rng: random.Random) -> float:
    """One drift step — same formula as `src/sim/telemetry/counters.py`."""
    seasonal = spec["baseline"] + spec["amplitude"] * math.sin(
        2 * math.pi * tick / 1440.0   # 1440 ticks/day @ 60s interval
    )
    drift = spec["drift_pull"] * (seasonal - value)
    noise = rng.gauss(0.0, spec["noise"])
    return max(spec["min"], min(spec["max"], value + drift + noise))


__all__ = [
    "DEFAULT_DAYS",
    "DEFAULT_INTERVAL_SEC",
    "close_client",
    "fetch_history",
    "fetch_slope",
    "synthesise_history",
]
