"""Scenario runner REST surface (Iter 9.2, 2026-06-01).

Per `docs_netgraph/02-scenarios_catalogue.md`:

  GET  /sim/scenarios                — list seed scenarios from data/scenarios/
  GET  /sim/scenarios/{id}           — single scenario detail
  POST /sim/scenarios/{id}/run       — start a run; returns ScenarioRun
  GET  /sim/scenarios/runs           — list all runs (most-recent first)
  GET  /sim/scenarios/runs/active    — currently-active runs
  GET  /sim/scenarios/runs/{run_id}  — single run state
  POST /sim/scenarios/runs/{run_id}/cancel — cancel an in-flight run

Scenarios are loaded once at import time via
`scenario_schema.load_scenarios(data/scenarios/)`. Restart-reload happens
in-process per call (cheap; the dir is small).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from src.sim.scenarios.runner import (
    ScenarioRun,
    get_runner,
    run_to_dict,
)
from src.sim.scenarios.scenario_schema import Scenario, load_scenarios

ROOT = Path(__file__).resolve().parents[3]
SCENARIOS_DIR = ROOT / "data" / "scenarios"

router = APIRouter(prefix="/sim/scenarios", tags=["sim", "scenarios"])


def _load() -> dict[str, Scenario]:
    """Re-read `data/scenarios/` on every request. Small dir; cheap."""
    return load_scenarios(SCENARIOS_DIR)


def _scenario_to_dict(s: Scenario) -> dict[str, Any]:
    return {
        "id": s.id,
        "name": s.name,
        "scope": s.scope,
        "description": s.description,
        "tags": list(s.tags),
        "step_count": len(s.steps),
        "default_target_kind": s.default_target.selector.kind,
    }


@router.get("")
async def list_scenarios() -> dict[str, Any]:
    scenarios = _load()
    return {
        "count": len(scenarios),
        "items": sorted(
            (_scenario_to_dict(s) for s in scenarios.values()),
            key=lambda d: d["id"],
        ),
    }


# ---- runs surface (MUST be registered before /{scenario_id} so FastAPI
# doesn't capture "runs" as a scenario_id path parameter) --------------


@router.get("/runs/active")
async def list_active_runs() -> dict[str, Any]:
    runner = get_runner()
    items = [run_to_dict(r) for r in runner.active_runs()]
    return {"count": len(items), "items": items}


@router.get("/runs")
async def list_runs() -> dict[str, Any]:
    runner = get_runner()
    items = [run_to_dict(r) for r in runner.list_runs()]
    return {"count": len(items), "items": items}


@router.get("/runs/{run_id}")
async def get_run(run_id: str) -> dict[str, Any]:
    runner = get_runner()
    run = runner.get_run(run_id)
    if run is None:
        raise HTTPException(404, {"error": "unknown_run", "run_id": run_id})
    return run_to_dict(run)


@router.post("/runs/{run_id}/cancel")
async def cancel_run(run_id: str) -> dict[str, Any]:
    runner = get_runner()
    result = await runner.cancel_run(run_id)
    if result == "not_found":
        raise HTTPException(404, {"error": "unknown_run", "run_id": run_id})
    if result == "run_already_terminated":
        raise HTTPException(409, {"error": "run_already_terminated", "run_id": run_id})
    return {"status": "cancelled", "run_id": run_id}


# ---- per-scenario routes (registered LAST so /{scenario_id} doesn't
# shadow /runs* paths above) ------------------------------------------


@router.get("/{scenario_id}")
async def get_scenario(scenario_id: str) -> dict[str, Any]:
    scenarios = _load()
    s = scenarios.get(scenario_id)
    if s is None:
        raise HTTPException(404, {"error": "unknown_scenario", "scenario_id": scenario_id})
    base = _scenario_to_dict(s)
    base["steps"] = [
        {
            "offset_seconds": step.offset_seconds,
            "fault_id": step.fault_id,
            "duration_seconds": step.duration_seconds,
            "selector": step.selector.model_dump(exclude_none=True),
        }
        for step in s.steps
    ]
    base["default_target"] = s.default_target.selector.model_dump(exclude_none=True)
    return base


class RunRequest(BaseModel):
    """Optional body fields for /run. All defaulted; POST with empty body
    is valid."""


@router.post("/{scenario_id}/run")
async def run_scenario(scenario_id: str) -> dict[str, Any]:
    scenarios = _load()
    s = scenarios.get(scenario_id)
    if s is None:
        raise HTTPException(404, {"error": "unknown_scenario", "scenario_id": scenario_id})
    runner = get_runner()
    run = await runner.start_run(s)
    return run_to_dict(run)


__all__ = ["router"]
