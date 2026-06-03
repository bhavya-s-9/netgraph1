"""Agent-metrics tile data — Iter 14 F5 (2026-06-01).

Reads `noc_ops_summary` (populated every 5 min by
`src.agents.background.dashboard_writer`). Returns one row per agent
class plus a small `totals` block the UI tile renders.

Response shape (frozen so the Iter 13 UI tile can map straight into
its <AgentMetricsTile> props):

  {
    "agents": [
      {
        "agent_class": "troubleshooting",
        "runs_last_5min": 14,
        "errors_last_5min": 0,
        "avg_runtime_sec": 6.4,
        "active_situations": 3,
        "csat_score_avg": null,
        "trending_topics": [],
        "updated_at": "2026-06-01T15:00:00Z"
      },
      ...
    ],
    "totals": {
      "total_runs_last_5min": 47,
      "total_errors_last_5min": 1,
      "agent_class_count": 7,
      "newest_update_at": "2026-06-01T15:00:00Z"
    }
  }

NOT the full NetoAI admin platform — per Decision spec F5 is a
"lightweight tile", not a console. Heavy admin features stay out of
scope.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Request

from src.common.config import settings
from src.common.logging import logger
from src.twin.store.postgres_client import get_pg

router = APIRouter(tags=["agents", "metrics"])


@router.get("/agents/health/metrics")
async def agent_health_metrics(request: Request) -> dict[str, Any]:
    """Return the latest noc_ops_summary snapshot for the tenant."""
    tenant_id = (
        getattr(request.state, "tenant_id", None)
        or settings.default_tenant_id
    )
    pg = get_pg()
    rows: list[dict[str, Any]] = []
    try:
        async with pg.conn() as c, c.cursor() as cur:
            await cur.execute(
                """
                SELECT agent_class,
                       runs_last_5min,
                       errors_last_5min,
                       avg_runtime_sec,
                       active_situations,
                       csat_score_avg,
                       trending_topics,
                       updated_at
                FROM noc_ops_summary
                WHERE tenant_id = %s
                ORDER BY agent_class
                """,
                (tenant_id,),
            )
            async for row in cur:
                (agent_class, runs, errors, avg_rt, active_sits,
                 csat, trending, updated) = row
                rows.append({
                    "agent_class": str(agent_class),
                    "runs_last_5min": int(runs or 0),
                    "errors_last_5min": int(errors or 0),
                    "avg_runtime_sec": float(avg_rt or 0.0),
                    "active_situations": int(active_sits or 0),
                    "csat_score_avg": (
                        float(csat) if csat is not None else None
                    ),
                    "trending_topics": (
                        trending if isinstance(trending, list)
                        else (json.loads(trending) if trending else [])
                    ),
                    "updated_at": (
                        updated.isoformat() if isinstance(updated, datetime)
                        else str(updated) if updated else None
                    ),
                })
    except Exception as e:  # noqa: BLE001
        # Empty DB / table missing → return zero-state rather than 500.
        logger.bind(process="agents").warning(
            "noc_ops_summary read failed", error=str(e),
        )

    totals = {
        "total_runs_last_5min": sum(r["runs_last_5min"] for r in rows),
        "total_errors_last_5min": sum(r["errors_last_5min"] for r in rows),
        "agent_class_count": len(rows),
        "newest_update_at": (
            max((r["updated_at"] for r in rows if r["updated_at"]), default=None)
        ),
    }
    return {"agents": rows, "totals": totals}


__all__ = ["router"]
