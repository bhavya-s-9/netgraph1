"""Twin-facing tools for the agent tool loop.

Every tool:
  - Accepts `scope_devices: list[str] | None` (D5 fold-in)
  - Falls back to a Levenshtein fuzzy match on unknown hostnames (D6)
  - Threads `routing_mode ∈ {isis, sr_policy, flex_algo}` where relevant

Returns plain dicts so the LLM tool-call result step can `json.dumps`.
"""

from __future__ import annotations

from typing import Any, Literal

from src.agents.llm.schema import build_tool_decl
from src.agents.llm.loop import ToolBinding
from src.agents.tools._clients import get_twin_client

RoutingMode = Literal["isis", "sr_policy", "flex_algo"]

# Maximum edit distance for D6 typo fuzzy match. Higher = more permissive
# but more noise; 2 is what NetoAI's demo behaves like for "edge-par" vs
# "edge-pat".
_FUZZY_MAX_EDIT_DISTANCE: int = 2


# ---- D6 helper -------------------------------------------------------


def _levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    curr = [0] * (len(b) + 1)
    for i, ca in enumerate(a, start=1):
        curr[0] = i
        for j, cb in enumerate(b, start=1):
            cost = 0 if ca == cb else 1
            curr[j] = min(curr[j - 1] + 1, prev[j] + 1, prev[j - 1] + cost)
        prev, curr = curr, prev
    return prev[-1]


async def _fuzzy_suggest(unknown: str, scope_devices: list[str] | None) -> list[str]:
    """If `unknown` is in scope, look for hostnames within edit distance 2."""
    if not scope_devices:
        return []
    suggestions: list[tuple[int, str]] = []
    for host in scope_devices:
        d = _levenshtein(unknown.lower(), host.lower())
        if 0 < d <= _FUZZY_MAX_EDIT_DISTANCE:
            suggestions.append((d, host))
    suggestions.sort()
    return [h for _d, h in suggestions[:3]]


def _filter_scope(items: list[dict[str, Any]], scope_devices: list[str] | None) -> list[dict[str, Any]]:
    """If scope is set, keep only items whose `hostname` is in scope."""
    if not scope_devices:
        return items
    allowed = set(scope_devices)
    return [it for it in items if str(it.get("hostname", "")) in allowed]


# ---- tools ----------------------------------------------------------


async def twin_get_device(
    hostname: str,
    *,
    scope_devices: list[str] | None = None,
) -> dict[str, Any]:
    """Fetch one device record from the twin.

    D5: when `scope_devices` is non-empty, refuses devices outside scope.
    D6: when rejected (out-of-scope or 404), still surface up to 3
    in-scope hostnames within edit-distance 2 so the operator sees
    "did you mean…?" without dropping the scope lock.
    """
    if scope_devices and hostname not in scope_devices:
        return {
            "found": False,
            "reason": "out_of_scope",
            "scope_devices": scope_devices,
            "requested": hostname,
            "suggestions": await _fuzzy_suggest(hostname, scope_devices),
        }
    client = get_twin_client()
    resp = await client.get(f"/topology/device/{hostname}")
    if resp.status_code == 404:
        suggestions = await _fuzzy_suggest(hostname, scope_devices)
        return {
            "found": False,
            "reason": "unknown_hostname",
            "requested": hostname,
            "suggestions": suggestions,
        }
    resp.raise_for_status()
    return {"found": True, "device": resp.json()}


async def twin_neighbours(
    hostname: str,
    depth: int = 1,
    *,
    scope_devices: list[str] | None = None,
) -> dict[str, Any]:
    """N-hop neighbours. Output filtered to `scope_devices` when set."""
    if scope_devices and hostname not in scope_devices:
        return {
            "found": False, "reason": "out_of_scope",
            "scope_devices": scope_devices, "requested": hostname,
        }
    client = get_twin_client()
    resp = await client.get(f"/topology/neighbors/{hostname}", params={"depth": depth})
    if resp.status_code == 404:
        return {
            "found": False, "reason": "unknown_hostname",
            "requested": hostname,
            "suggestions": await _fuzzy_suggest(hostname, scope_devices),
        }
    resp.raise_for_status()
    body = resp.json()
    body["items"] = _filter_scope(body.get("items", []), scope_devices)
    body["count"] = len(body["items"])
    return body


async def twin_impact(
    hostname: str,
    *,
    scope_devices: list[str] | None = None,
) -> dict[str, Any]:
    """Blast radius for a device — services + customers + revenue."""
    if scope_devices and hostname not in scope_devices:
        return {
            "found": False, "reason": "out_of_scope",
            "scope_devices": scope_devices, "requested": hostname,
        }
    client = get_twin_client()
    resp = await client.get(f"/topology/impact/{hostname}")
    if resp.status_code == 404:
        return {
            "found": False, "reason": "unknown_hostname",
            "requested": hostname,
            "suggestions": await _fuzzy_suggest(hostname, scope_devices),
        }
    resp.raise_for_status()
    return resp.json()


async def twin_shortest_path(
    src: str,
    dst: str,
    *,
    routing_mode: RoutingMode | None = None,
    flex_algo_id: int = 128,
    scope_devices: list[str] | None = None,
) -> dict[str, Any]:
    """Single shortest path A→B with routing_mode honoured.

    routing_mode: "isis" | "sr_policy" | "flex_algo". Decision 2 (2026-06-01).
    """
    for host in (src, dst):
        if scope_devices and host not in scope_devices:
            return {
                "found": False, "reason": "endpoint_out_of_scope",
                "endpoint": host, "scope_devices": scope_devices,
            }
    client = get_twin_client()
    params: dict[str, Any] = {"src": src, "dst": dst}
    if routing_mode is not None:
        params["routing_mode"] = routing_mode
        if routing_mode == "flex_algo":
            params["flex_algo_id"] = flex_algo_id
    resp = await client.get("/topology/path", params=params)
    if resp.status_code == 404:
        return {"found": False, "reason": "no_path", "src": src, "dst": dst}
    resp.raise_for_status()
    return resp.json()


async def twin_alternate_paths(
    src: str,
    dst: str,
    k: int = 5,
    *,
    routing_mode: RoutingMode | None = None,
    flex_algo_id: int = 128,
    scope_devices: list[str] | None = None,
) -> dict[str, Any]:
    """Top-K alternate paths A→B. Surfaces NetoAI "Top 5 Paths Summary" data."""
    for host in (src, dst):
        if scope_devices and host not in scope_devices:
            return {
                "found": False, "reason": "endpoint_out_of_scope",
                "endpoint": host, "scope_devices": scope_devices,
            }
    client = get_twin_client()
    params: dict[str, Any] = {"src": src, "dst": dst, "k": k}
    if routing_mode is not None:
        params["routing_mode"] = routing_mode
        if routing_mode == "flex_algo":
            params["flex_algo_id"] = flex_algo_id
    resp = await client.get("/topology/paths", params=params)
    resp.raise_for_status()
    return resp.json()


async def twin_what_if(
    mutations: list[dict[str, Any]],
    *,
    scope_devices: list[str] | None = None,
) -> dict[str, Any]:
    """Apply a list of what-if mutations and return the structured impact.

    `mutations` is a list of mutation dicts conforming to
    `src/twin/whatif/mutations.py:Mutation`. Examples:
        {"kind": "link_down", "link_a": "...", "link_b": "..."}
        {"kind": "service_provisioning", "service_src": "edge-par",
         "service_dst": "edge-fra", "requested_bandwidth_gbps": 50,
         "routing_mode": "isis"}
    """
    if scope_devices:
        _DEVICE_KEYS = ("device", "link_a", "link_b", "service_src", "service_dst")
        for m in mutations:
            for k in _DEVICE_KEYS:
                val = m.get(k)
                if isinstance(val, str) and val and val not in scope_devices:
                    return {
                        "ok": False, "reason": "mutation_device_out_of_scope",
                        "key": k, "device": val, "scope_devices": scope_devices,
                    }
    client = get_twin_client()
    body: dict[str, Any] = {"mutations": mutations}
    if scope_devices:
        body["scope_devices"] = scope_devices
    resp = await client.post("/whatif/evaluate", json=body)
    resp.raise_for_status()
    return resp.json()


async def twin_services_on_device(
    hostname: str,
    *,
    scope_devices: list[str] | None = None,
) -> dict[str, Any]:
    """Services traversing a device (uses /noc endpoint)."""
    if scope_devices and hostname not in scope_devices:
        return {
            "found": False, "reason": "out_of_scope",
            "scope_devices": scope_devices, "requested": hostname,
        }
    client = get_twin_client()
    resp = await client.get(f"/noc/services-traversing/{hostname}")
    if resp.status_code == 404:
        return {
            "found": False, "reason": "unknown_hostname",
            "requested": hostname,
            "suggestions": await _fuzzy_suggest(hostname, scope_devices),
        }
    resp.raise_for_status()
    return resp.json()


async def twin_customer_services(
    customer_id: str,
    *,
    scope_devices: list[str] | None = None,
) -> dict[str, Any]:
    """All services for a customer. Service-class taxonomy attached (A5)."""
    client = get_twin_client()
    resp = await client.get(
        "/tmf638/serviceInventoryManagement/v4/service",
        params={"customer.id": customer_id},
    )
    resp.raise_for_status()
    body = resp.json()
    # If scope is set, filter to services whose primary_path intersects.
    if scope_devices and isinstance(body, list):
        scope_set = set(scope_devices)
        filtered = []
        for svc in body:
            path = svc.get("primary_path") or svc.get("service_path") or []
            if any(h in scope_set for h in path):
                filtered.append(svc)
        return {"items": filtered, "count": len(filtered)}
    return {"items": body, "count": len(body) if isinstance(body, list) else 0}


# ---- tool declarations -----------------------------------------------


_DEVICE_PARAM = {
    "type": "object",
    "additionalProperties": False,
    "required": ["hostname"],
    "properties": {"hostname": {"type": "string"}},
}

_DEVICE_AND_DEPTH = {
    "type": "object",
    "additionalProperties": False,
    "required": ["hostname"],
    "properties": {
        "hostname": {"type": "string"},
        "depth": {"type": "integer", "minimum": 1, "maximum": 4, "default": 1},
    },
}

_PATH_PARAMS = {
    "type": "object",
    "additionalProperties": False,
    "required": ["src", "dst"],
    "properties": {
        "src": {"type": "string"},
        "dst": {"type": "string"},
        "k": {"type": "integer", "minimum": 1, "maximum": 20, "default": 5},
        "routing_mode": {
            "type": "string",
            "enum": ["isis", "sr_policy", "flex_algo"],
        },
        "flex_algo_id": {"type": "integer", "minimum": 128, "maximum": 255},
    },
}

_WHAT_IF_PARAMS = {
    "type": "object",
    "additionalProperties": False,
    "required": ["mutations"],
    "properties": {
        "mutations": {
            "type": "array",
            "items": {"type": "object"},
            "minItems": 1,
        },
    },
}

_CUSTOMER_PARAM = {
    "type": "object",
    "additionalProperties": False,
    "required": ["customer_id"],
    "properties": {"customer_id": {"type": "string"}},
}


TWIN_TOOLS: dict[str, ToolBinding] = {
    "twin.get_device": ToolBinding(
        name="twin.get_device",
        impl=twin_get_device,
        declaration=build_tool_decl(
            name="twin.get_device",
            description="Fetch one device record from the digital twin.",
            parameters=_DEVICE_PARAM,
        ),
    ),
    "twin.neighbours": ToolBinding(
        name="twin.neighbours",
        impl=twin_neighbours,
        declaration=build_tool_decl(
            name="twin.neighbours",
            description="N-hop neighbours of a device (depth 1-4).",
            parameters=_DEVICE_AND_DEPTH,
        ),
    ),
    "twin.impact": ToolBinding(
        name="twin.impact",
        impl=twin_impact,
        declaration=build_tool_decl(
            name="twin.impact",
            description="Blast radius — services + customers + revenue at risk.",
            parameters=_DEVICE_PARAM,
        ),
    ),
    "twin.shortest_path": ToolBinding(
        name="twin.shortest_path",
        impl=twin_shortest_path,
        declaration=build_tool_decl(
            name="twin.shortest_path",
            description=(
                "Shortest path A→B. routing_mode selects isis (default), "
                "sr_policy, or flex_algo (with flex_algo_id 128-255)."
            ),
            parameters=_PATH_PARAMS,
        ),
    ),
    "twin.alternate_paths": ToolBinding(
        name="twin.alternate_paths",
        impl=twin_alternate_paths,
        declaration=build_tool_decl(
            name="twin.alternate_paths",
            description=(
                "Top-K alternate paths A→B. Surfaces NetoAI 'Top 5 Paths' "
                "data with min_capacity + downtime + bottleneck flags."
            ),
            parameters=_PATH_PARAMS,
        ),
    ),
    "twin.what_if": ToolBinding(
        name="twin.what_if",
        impl=twin_what_if,
        declaration=build_tool_decl(
            name="twin.what_if",
            description=(
                "Apply a list of what-if mutations (link_down, "
                "service_provisioning, link_metric_change, …) and return "
                "the structured impact report."
            ),
            parameters=_WHAT_IF_PARAMS,
        ),
    ),
    "twin.services_on_device": ToolBinding(
        name="twin.services_on_device",
        impl=twin_services_on_device,
        declaration=build_tool_decl(
            name="twin.services_on_device",
            description="Services traversing a given device.",
            parameters=_DEVICE_PARAM,
        ),
    ),
    "twin.customer_services": ToolBinding(
        name="twin.customer_services",
        impl=twin_customer_services,
        declaration=build_tool_decl(
            name="twin.customer_services",
            description=(
                "All services for one customer (with service_class + "
                "sensitivity_profile from A5 taxonomy)."
            ),
            parameters=_CUSTOMER_PARAM,
        ),
    ),
}


__all__ = [
    "TWIN_TOOLS",
    "twin_alternate_paths",
    "twin_customer_services",
    "twin_get_device",
    "twin_impact",
    "twin_neighbours",
    "twin_services_on_device",
    "twin_shortest_path",
    "twin_what_if",
]
