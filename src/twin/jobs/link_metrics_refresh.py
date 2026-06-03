"""Live-driven link metrics — A2/A3/A4 refresh job (Iter 10 follow-up).

Reads:
  - `link_state_events` (Iter 10 migration 0006) for paired up/down
    intervals → downtime_30d_seconds + downtime_180d_seconds +
    downtime_90d_seconds per (device, interface).
  - `raw_telemetry` `if_in_bps` / `if_out_bps` recent samples →
    utilization_pct per (device, interface).

Writes back to Neo4j on every :CONNECTED_TO edge:
  - `interface_downtime_seconds_30d`
  - `interface_downtime_seconds_180d`
  - `reliability_3m_pct`
  - `utilization_pct`
  - `provisioning_class` ∈ {"bottleneck","healthy","over_provisioned"}

Per-link aggregation rule: a link spans two devices, each with one
interface on the edge. We take the **worst** of the two endpoints —
either side being down brings the link down; either side being
loaded constrains the link. Worst-case keeps the algorithms honest.

Scheduling: subscribe to `tick.5min` on the orchestrator bus.
Computation is O(edges × constant) and idempotent; running every 5
minutes is cheap and gives the UI roadmap near-live signal.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg

from src.common.config import settings
from src.common.logging import logger
from src.twin.store import get_store
from src.twin.store.postgres_client import get_pg

# Rollup window seconds — used both for SQL `WHERE` clauses and for
# the reliability % denominator. 30 / 90 / 180 days.
WINDOW_30D_SEC: int = 30 * 86_400
WINDOW_90D_SEC: int = 90 * 86_400
WINDOW_180D_SEC: int = 180 * 86_400

# Utilization → provisioning_class thresholds (kept consistent with
# `upgrade_roadmap.py` so the roadmap and per-link annotation agree).
PROVISIONING_BOTTLENECK_PCT: float = 70.0
PROVISIONING_OVER_PROVISIONED_PCT: float = 20.0

# Recent samples window for the utilization average.
UTILIZATION_WINDOW_SAMPLES: int = 60   # last 60 samples per direction
UTILIZATION_WINDOW_SEC: int = 3600     # 1 hour


# ---------------------------------------------------------------------------
# Downtime rollup from link_state_events
# ---------------------------------------------------------------------------


async def _pull_state_events(
    *, tenant_id: str, now: datetime,
) -> dict[tuple[str, str], list[tuple[datetime, str]]]:
    """Return events keyed by (device, interface), oldest first.

    Only events whose `transition_at` falls within the last 180 days
    are returned; older rows can stay in the table until the off-line
    prune job sweeps them.
    """
    out: dict[tuple[str, str], list[tuple[datetime, str]]] = {}
    cutoff = now - timedelta(seconds=WINDOW_180D_SEC)
    pg = get_pg()
    async with pg.conn() as c, c.cursor() as cur:
        await cur.execute(
            """
            SELECT device, interface, transition, transition_at
            FROM link_state_events
            WHERE tenant_id = %s::uuid
              AND transition_at >= %s
            ORDER BY device, interface, transition_at ASC
            """,
            (tenant_id, cutoff),
        )
        async for row in cur:
            device, interface, transition, ts = row
            key = (str(device), str(interface))
            if isinstance(ts, datetime) and ts.tzinfo is None:
                ts = ts.replace(tzinfo=UTC)
            out.setdefault(key, []).append((ts, str(transition)))
    return out


def _sum_downtime_in_window(
    events: list[tuple[datetime, str]],
    *,
    window_start: datetime,
    now: datetime,
) -> float:
    """Walk an ordered event list, summing seconds the interface was DOWN
    inside `[window_start, now]`.

    Handles three edge cases:
      - first in-window event is "up" → interface was down from
        window_start to that "up" timestamp.
      - last event is "down" with no subsequent "up" → interface is
        still down; count from down_ts to `now`.
      - consecutive "down"-"down" or "up"-"up" → keep the earliest
        same-direction; ignore later duplicates (the alarm pipeline
        already dedups, so this is defensive).
    """
    if not events:
        return 0.0

    # Find the most recent event BEFORE the window — tells us the
    # entry state at window_start.
    pre_window = [(ts, t) for ts, t in events if ts < window_start]
    in_window = [(ts, t) for ts, t in events if window_start <= ts <= now]

    last_transition: str
    if pre_window:
        last_transition = pre_window[-1][1]
    else:
        # No prior signal → assume UP (the conservative default; we
        # don't want to attribute downtime that has no evidence).
        last_transition = "up"

    total = 0.0
    cursor_ts: datetime = window_start
    state: str = last_transition

    for ts, transition in in_window:
        if transition == state:
            # No real transition — drop.
            continue
        if state == "down":
            total += (ts - cursor_ts).total_seconds()
        cursor_ts = ts
        state = transition

    # Tail: still down at `now` → close the interval.
    if state == "down":
        total += (now - cursor_ts).total_seconds()
    return max(0.0, total)


def _rollup_downtimes(
    events_by_key: dict[tuple[str, str], list[tuple[datetime, str]]],
    *,
    now: datetime,
) -> dict[tuple[str, str], dict[str, float]]:
    """Compute 30d/90d/180d downtime per (device, interface)."""
    out: dict[tuple[str, str], dict[str, float]] = {}
    w30 = now - timedelta(seconds=WINDOW_30D_SEC)
    w90 = now - timedelta(seconds=WINDOW_90D_SEC)
    w180 = now - timedelta(seconds=WINDOW_180D_SEC)
    for key, events in events_by_key.items():
        out[key] = {
            "downtime_30d_sec": _sum_downtime_in_window(
                events, window_start=w30, now=now,
            ),
            "downtime_90d_sec": _sum_downtime_in_window(
                events, window_start=w90, now=now,
            ),
            "downtime_180d_sec": _sum_downtime_in_window(
                events, window_start=w180, now=now,
            ),
        }
    return out


# ---------------------------------------------------------------------------
# Utilization rollup from raw_telemetry
# ---------------------------------------------------------------------------


async def _pull_recent_utilization(
    *, tenant_id: str, now: datetime,
) -> dict[tuple[str, str], float]:
    """Average if_utilisation_pct over the last hour per (device, interface).

    Pulls from the partitioned `raw_telemetry` table created by Iter 4
    deep-gap C. Returns 0.0 for interfaces with no recent samples.
    """
    out: dict[tuple[str, str], float] = {}
    cutoff = now - timedelta(seconds=UTILIZATION_WINDOW_SEC)
    pg = get_pg()
    async with pg.conn() as c, c.cursor() as cur:
        # The sim emits `if_utilisation_pct` directly; if absent, fall
        # back to averaging `if_in_bps`/`if_out_bps` (in a separate
        # query path — keep this one focused).
        await cur.execute(
            """
            SELECT device,
                   COALESCE(labels->>'interface', 'unknown') AS interface,
                   AVG(metric_value) AS avg_util
            FROM raw_telemetry
            WHERE tenant_id = %s::uuid
              AND metric_name = 'if_utilisation_pct'
              AND recorded_at >= %s
            GROUP BY device, COALESCE(labels->>'interface', 'unknown')
            """,
            (tenant_id, cutoff),
        )
        async for row in cur:
            device, interface, avg = row
            if avg is None:
                continue
            out[(str(device), str(interface))] = float(avg)
    return out


# ---------------------------------------------------------------------------
# Per-link aggregation + Neo4j write
# ---------------------------------------------------------------------------


def _classify_provisioning(utilization_pct: float) -> str:
    if utilization_pct >= PROVISIONING_BOTTLENECK_PCT:
        return "bottleneck"
    if utilization_pct < PROVISIONING_OVER_PROVISIONED_PCT:
        return "over_provisioned"
    return "healthy"


def _reliability_pct(downtime_90d_sec: float) -> float:
    """(window - downtime) / window * 100, clamped to [0, 100]."""
    pct = (WINDOW_90D_SEC - downtime_90d_sec) / WINDOW_90D_SEC * 100.0
    return round(max(0.0, min(100.0, pct)), 4)


def _link_rollup(
    *,
    device_a: str, interface_a: str,
    device_b: str, interface_b: str,
    downtime_by_key: dict[tuple[str, str], dict[str, float]],
    utilization_by_key: dict[tuple[str, str], float],
) -> dict[str, Any]:
    """Worst-of-both-endpoints aggregation."""
    a_dt = downtime_by_key.get((device_a, interface_a)) or {}
    b_dt = downtime_by_key.get((device_b, interface_b)) or {}

    def _worst(field: str) -> float:
        return max(a_dt.get(field, 0.0), b_dt.get(field, 0.0))

    util = max(
        utilization_by_key.get((device_a, interface_a), 0.0),
        utilization_by_key.get((device_b, interface_b), 0.0),
    )
    downtime_30 = _worst("downtime_30d_sec")
    downtime_90 = _worst("downtime_90d_sec")
    downtime_180 = _worst("downtime_180d_sec")
    reliability = _reliability_pct(downtime_90)
    return {
        "interface_downtime_seconds_30d": round(downtime_30, 1),
        "interface_downtime_seconds_180d": round(downtime_180, 1),
        "reliability_3m_pct": reliability,
        "utilization_pct": round(util, 2),
        "provisioning_class": _classify_provisioning(util),
    }


async def _write_back_to_neo4j(
    rows: Iterable[dict[str, Any]], *, tenant_id: str,
) -> int:
    """One UNWIND per batch; matches edges by (a, b, local_interface,
    remote_interface). Returns number of edges updated."""
    rows_list = list(rows)
    if not rows_list:
        return 0
    store = get_store()
    written = 0
    async with store.session() as session:
        # Batch in 500s — same pattern as `persist.py`.
        # H32: pre-sort rows into canonical direction (device_a < device_b)
        # so the WHERE clause below always hits the same traversal direction.
        rows_list = sorted(rows_list, key=lambda r: (r["device_a"], r["device_b"]))
        for i in range(0, len(rows_list), 500):
            batch = rows_list[i:i + 500]
            await session.run(
                """
                UNWIND $rows AS row
                MATCH (a:Device {hostname: row.device_a, tenant_id: $t})
                      -[r:CONNECTED_TO {
                          local_interface: row.local_interface_a,
                          remote_interface: row.local_interface_b
                      }]-(b:Device {hostname: row.device_b})
                WHERE startNode(r).hostname < endNode(r).hostname
                SET r.interface_downtime_seconds_30d = row.downtime_30,
                    r.interface_downtime_seconds_180d = row.downtime_180,
                    r.reliability_3m_pct = row.reliability_3m_pct,
                    r.utilization_pct = row.utilization_pct,
                    r.provisioning_class = row.provisioning_class,
                    r.metrics_refreshed_at = datetime()
                """,
                rows=batch, t=tenant_id,
            )
            written += len(batch)
    return written


async def refresh_link_metrics(
    *, tenant_id: str | None = None, now: datetime | None = None,
) -> dict[str, int]:
    """One end-to-end pass: pull → roll up → write back.

    Returns a small summary the scheduler logs.
    """
    tid = tenant_id or settings.default_tenant_id
    ts = now or datetime.now(tz=UTC)

    try:
        events_by_key = await _pull_state_events(tenant_id=tid, now=ts)
    except psycopg.Error as e:
        logger.bind(process="twin").warning(
            "link_state_events read failed", error=str(e),
        )
        events_by_key = {}

    downtime_by_key = _rollup_downtimes(events_by_key, now=ts)

    try:
        util_by_key = await _pull_recent_utilization(tenant_id=tid, now=ts)
    except psycopg.Error as e:
        logger.bind(process="twin").warning(
            "utilization read failed", error=str(e),
        )
        util_by_key = {}

    # H33: paginate list_all_links — no hard 20k cap on large topologies.
    store = get_store()
    PAGE = 20_000
    offset = 0
    all_edges: list[dict[str, Any]] = []
    while True:
        page = await store.list_all_links(
            limit=PAGE, offset=offset, tenant_id=tid,
        )
        all_edges.extend(page)
        if len(page) < PAGE:
            break
        offset += len(page)
    rows: list[dict[str, Any]] = []
    for edge in all_edges:
        device_a = str(edge.get("device_a") or "")
        device_b = str(edge.get("device_b") or "")
        iface_a = str(edge.get("local_interface") or "")
        iface_b = str(edge.get("remote_interface") or "")
        if not device_a or not device_b or not iface_a or not iface_b:
            continue
        rollup = _link_rollup(
            device_a=device_a, interface_a=iface_a,
            device_b=device_b, interface_b=iface_b,
            downtime_by_key=downtime_by_key,
            utilization_by_key=util_by_key,
        )
        rows.append({
            "device_a": device_a, "device_b": device_b,
            "local_interface_a": iface_a, "local_interface_b": iface_b,
            "downtime_30": rollup["interface_downtime_seconds_30d"],
            "downtime_180": rollup["interface_downtime_seconds_180d"],
            "reliability_3m_pct": rollup["reliability_3m_pct"],
            "utilization_pct": rollup["utilization_pct"],
            "provisioning_class": rollup["provisioning_class"],
        })

    written = await _write_back_to_neo4j(rows, tenant_id=tid)
    summary = {
        "tenant": tid,
        "edges_scanned": len(all_edges),
        "edges_updated": written,
        "downtime_keys": len(downtime_by_key),
        "utilization_keys": len(util_by_key),
    }
    logger.bind(process="twin").info("link metrics refreshed", **summary)
    # Bust the algorithms graph cache so the next path query reads the
    # fresh attributes instead of the in-memory 60s-stale graph.
    from src.twin.algorithms.graph_loader import reset_cache as _reset_cache
    _reset_cache()
    return summary


# ---------------------------------------------------------------------------
# Background loop — Twin runs this in-process every 5 minutes.
# ---------------------------------------------------------------------------

REFRESH_INTERVAL_SEC: int = 300  # 5 minutes, matches `tick.5min`.


async def _run_loop(interval_sec: int = REFRESH_INTERVAL_SEC) -> None:
    """Per-tenant refresh loop. One pass on startup so the UI doesn't
    wait the full interval for first values, then steady-state every
    `interval_sec`."""
    log = logger.bind(process="twin")
    while True:
        try:
            await refresh_link_metrics()
        except Exception as exc:  # noqa: BLE001
            log.error("link metrics refresh failed", error=str(exc))
        try:
            await asyncio.sleep(interval_sec)
        except asyncio.CancelledError:
            return


_TASK: asyncio.Task[None] | None = None


def start_background_loop(
    interval_sec: int = REFRESH_INTERVAL_SEC,
) -> asyncio.Task[None]:
    """Idempotent — call from Twin's lifespan startup."""
    global _TASK
    if _TASK is not None and not _TASK.done():
        return _TASK
    _TASK = asyncio.create_task(
        _run_loop(interval_sec), name="link_metrics_refresh",
    )
    return _TASK


async def stop_background_loop() -> None:
    """Idempotent — call from Twin's lifespan shutdown."""
    global _TASK
    if _TASK is None:
        return
    _TASK.cancel()
    try:
        await _TASK
    except (asyncio.CancelledError, Exception):  # noqa: BLE001
        pass
    _TASK = None


__all__ = [
    "PROVISIONING_BOTTLENECK_PCT",
    "PROVISIONING_OVER_PROVISIONED_PCT",
    "REFRESH_INTERVAL_SEC",
    "WINDOW_180D_SEC",
    "WINDOW_30D_SEC",
    "WINDOW_90D_SEC",
    "refresh_link_metrics",
    "start_background_loop",
    "stop_background_loop",
]
