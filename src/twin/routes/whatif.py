"""POST /twin/what-if + scenarios persist.

Deterministic engine lives in `src.twin.whatif.engine`. The `/what-if/narrate`
endpoint moved to `iter11_narrate.py` (deterministic Markdown skeleton; real
LLM wiring lands in Iter 12 via the Planning Agent).
"""

from __future__ import annotations

import uuid as _uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field

from src.twin.whatif import Mutation, get_engine

router = APIRouter(prefix="/twin", tags=["twin", "what-if"])


class WhatIfRequest(BaseModel):
    mutations: list[Mutation] = Field(min_length=1)


class ScenarioBody(BaseModel):
    name: str
    mutations: list[Mutation] = Field(min_length=1)


# In-memory saved scenarios (deferred persistence — Iter 6 may move to Postgres).
# WARNING: multi-worker uvicorn (--workers N) gives each worker its own dict;
# scenario saves are not shared across workers. Run with --workers 1 until
# this migrates to Postgres.
_SCENARIOS: dict[str, dict[str, Any]] = {}


@router.post("/what-if", status_code=status.HTTP_200_OK)
async def what_if(body: WhatIfRequest) -> dict[str, Any]:
    engine = get_engine()
    report = await engine.evaluate(body.mutations)
    return report.to_dict()


@router.get("/scenarios")
async def list_scenarios(
    limit: int = Query(default=100, ge=1, le=1000),  # noqa: B008
) -> dict[str, Any]:
    items = list(_SCENARIOS.values())
    items.sort(key=lambda s: s["created_at"], reverse=True)
    return {"count": len(items), "items": items[:limit]}


@router.post("/scenarios")
async def save_scenario(body: ScenarioBody) -> dict[str, Any]:
    sid = f"scn_{_uuid.uuid4().hex[:12]}"
    record = {
        "id": sid,
        "name": body.name,
        "mutations": [m.model_dump(exclude_none=True) for m in body.mutations],
        "created_at": datetime.now(tz=UTC).isoformat(),
    }
    _SCENARIOS[sid] = record
    return record


@router.get("/scenarios/{scenario_id}")
async def get_scenario(scenario_id: str) -> dict[str, Any]:
    record = _SCENARIOS.get(scenario_id)
    if record is None:
        raise HTTPException(404, {"error": "not_found", "id": scenario_id})
    return record


__all__ = ["router"]
