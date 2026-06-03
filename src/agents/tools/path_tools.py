"""Path / sellable-bandwidth tools for Iter 12 specialist agents.

Thin async wrappers around the C1 / C2 Iter 11 endpoints. Every tool:
  - Accepts `scope_devices: list[str] | None` (D5 fold-in)
  - Refuses src/dst that fall outside the scope when set (D5 hard filter)
  - Falls back to a Levenshtein fuzzy match on unknown hostnames (D6)
  - Threads `routing_mode` verbatim (ADR-0023)

The Path / SellableBandwidth specialist agents bind these into their
tool sets. Wiring lives in `src/agents/path/agent.py` +
`src/agents/sellable_bw/agent.py`.
"""

from __future__ import annotations

from typing import Any, Literal

from src.agents.llm.loop import ToolBinding
from src.agents.llm.schema import build_tool_decl
from src.agents.tools._clients import get_twin_client
from src.agents.tools.twin_tools import _fuzzy_suggest

RoutingMode = Literal["isis", "sr_policy", "flex_algo"]


def _scope_check(src: str, dst: str, scope_devices: list[str] | None) -> dict[str, Any] | None:
    if not scope_devices:
        return None
    for endpoint, label in ((src, "src"), (dst, "dst")):
        if endpoint not in scope_devices:
            return {
                "found": False,
                "reason": "endpoint_out_of_scope",
                "endpoint": endpoint,
                "label": label,
                "scope_devices": scope_devices,
            }
    return None


# ---- tools ----------------------------------------------------------


async def twin_k_shortest_paths(
    src: str,
    dst: str,
    *,
    k: int = 5,
    routing_mode: RoutingMode = "isis",
    flex_algo_id: int = 128,
    max_latency_ms: float | None = None,
    include: str = "metrics,bottlenecks,segments",
    scope_devices: list[str] | None = None,
) -> dict[str, Any]:
    """Iter 11 C1 wrapper. Returns NetoAI Top-N paths shape."""
    out_of_scope = _scope_check(src, dst, scope_devices)
    if out_of_scope is not None:
        out_of_scope["suggestions"] = await _fuzzy_suggest(
            out_of_scope["endpoint"], scope_devices,
        )
        return out_of_scope
    client = get_twin_client()
    params: dict[str, Any] = {
        "src": src, "dst": dst, "k": k,
        "routing_mode": routing_mode, "flex_algo_id": flex_algo_id,
        "include": include,
    }
    if max_latency_ms is not None:
        params["max_latency_ms"] = max_latency_ms
    resp = await client.get("/twin/paths", params=params)
    if resp.status_code == 400:
        return {"found": False, "reason": "bad_request", "detail": resp.json()}
    resp.raise_for_status()
    return resp.json()


async def twin_sellable_bandwidth(
    src: str,
    dst: str,
    *,
    redundancy: str = "none",
    min_reliability_pct: float | None = None,
    max_latency_ms: float | None = None,
    routing_mode: RoutingMode = "isis",
    scope_devices: list[str] | None = None,
) -> dict[str, Any]:
    """Iter 11 C2 wrapper. Returns honest sellable-bandwidth verdict."""
    out_of_scope = _scope_check(src, dst, scope_devices)
    if out_of_scope is not None:
        out_of_scope["suggestions"] = await _fuzzy_suggest(
            out_of_scope["endpoint"], scope_devices,
        )
        return out_of_scope
    client = get_twin_client()
    body: dict[str, Any] = {
        "src": src, "dst": dst, "redundancy": redundancy,
        "routing_mode": routing_mode,
    }
    if min_reliability_pct is not None:
        body["min_reliability_pct"] = min_reliability_pct
    if max_latency_ms is not None:
        body["max_latency_ms"] = max_latency_ms
    resp = await client.post("/twin/sellable-bandwidth", json=body)
    if resp.status_code == 400:
        return {"found": False, "reason": "bad_request", "detail": resp.json()}
    resp.raise_for_status()
    return resp.json()


async def twin_upgrade_roadmap(
    *,
    region: str | None = None,
    top_n: int = 20,
    scope_devices: list[str] | None = None,
) -> dict[str, Any]:
    """Iter 11 C6 wrapper. Returns priority-ranked upgrade list.

    `scope_devices` is informational only here — the roadmap is fleet-wide.
    """
    del scope_devices  # roadmap covers the whole fleet by design
    client = get_twin_client()
    params: dict[str, Any] = {"top_n": top_n}
    if region is not None:
        params["region"] = region
    resp = await client.get("/twin/upgrade-roadmap", params=params)
    resp.raise_for_status()
    return resp.json()


# ---- declarations --------------------------------------------------


_PATHS_PARAMS = {
    "type": "object",
    "additionalProperties": False,
    "required": ["src", "dst"],
    "properties": {
        "src": {"type": "string"},
        "dst": {"type": "string"},
        "k": {"type": "integer", "minimum": 1, "maximum": 20, "default": 5},
        "routing_mode": {
            "type": "string", "enum": ["isis", "sr_policy", "flex_algo"],
            "default": "isis",
        },
        "flex_algo_id": {"type": "integer", "minimum": 128, "maximum": 255},
        "max_latency_ms": {"type": "number", "minimum": 0},
        "include": {"type": "string"},
    },
}

_SELLABLE_PARAMS = {
    "type": "object",
    "additionalProperties": False,
    "required": ["src", "dst"],
    "properties": {
        "src": {"type": "string"},
        "dst": {"type": "string"},
        "redundancy": {"type": "string", "default": "none"},
        "min_reliability_pct": {"type": "number", "minimum": 0, "maximum": 100},
        "max_latency_ms": {"type": "number", "minimum": 0},
        "routing_mode": {
            "type": "string", "enum": ["isis", "sr_policy", "flex_algo"],
            "default": "isis",
        },
    },
}

_ROADMAP_PARAMS = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "region": {"type": "string"},
        "top_n": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20},
    },
}


PATH_TOOLS: dict[str, ToolBinding] = {
    "twin.k_shortest_paths": ToolBinding(
        name="twin.k_shortest_paths",
        impl=twin_k_shortest_paths,
        declaration=build_tool_decl(
            name="twin.k_shortest_paths",
            description=(
                "Top-K paths between two devices with per-segment + roll-up "
                "metrics. Wraps the Iter 11 C1 endpoint."
            ),
            parameters=_PATHS_PARAMS,
        ),
    ),
    "twin.sellable_bandwidth": ToolBinding(
        name="twin.sellable_bandwidth",
        impl=twin_sellable_bandwidth,
        declaration=build_tool_decl(
            name="twin.sellable_bandwidth",
            description=(
                "Honest sellable-bandwidth verdict with overlap cap. "
                "Wraps the Iter 11 C2 endpoint."
            ),
            parameters=_SELLABLE_PARAMS,
        ),
    ),
    "twin.upgrade_roadmap": ToolBinding(
        name="twin.upgrade_roadmap",
        impl=twin_upgrade_roadmap,
        declaration=build_tool_decl(
            name="twin.upgrade_roadmap",
            description=(
                "Priority-ranked link upgrade list. Wraps the Iter 11 C6 endpoint."
            ),
            parameters=_ROADMAP_PARAMS,
        ),
    ),
}


__all__ = [
    "PATH_TOOLS",
    "twin_k_shortest_paths",
    "twin_sellable_bandwidth",
    "twin_upgrade_roadmap",
]
