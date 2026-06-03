"""NAPI-facing tools.

Used by the Planning Agent + the safety/HITL gate to translate intents
to vendor commands and stage plans for approval. Every execute path is
HITL-gated downstream — these tools only prepare and inspect.
"""

from __future__ import annotations

from typing import Any

from src.agents.llm.loop import ToolBinding
from src.agents.llm.schema import build_tool_decl
from src.agents.tools._clients import get_napi_client


async def napi_list_intents(
    *,
    scope_devices: list[str] | None = None,
) -> dict[str, Any]:
    """Return the intent catalogue (24 intents post-2026-06-01 SR retrofit)."""
    del scope_devices  # global catalogue read; no scope filter
    client = get_napi_client()
    resp = await client.get("/napi/intents")
    resp.raise_for_status()
    return resp.json()


_DEVICE_PARAM_ALIASES = ("device", "target", "hostname", "node_id")


def _scope_device(params: dict[str, Any]) -> str | None:
    """Return the device param using all known alias keys."""
    for alias in _DEVICE_PARAM_ALIASES:
        val = params.get(alias)
        if isinstance(val, str) and val:
            return val
    return None


async def napi_render(
    intent_id: str,
    params: dict[str, Any],
    *,
    scope_devices: list[str] | None = None,
) -> dict[str, Any]:
    """Render `intent_id` with `params` into vendor commands (no execution)."""
    if scope_devices:
        device = _scope_device(params)
        if isinstance(device, str) and device not in scope_devices:
            return {
                "ok": False, "reason": "device_out_of_scope",
                "device": device, "scope_devices": scope_devices,
            }
    client = get_napi_client()
    resp = await client.post(
        "/napi/render",
        json={"intent": intent_id, "params": params},
    )
    if resp.status_code >= 400:
        return {"ok": False, "status": resp.status_code, "body": resp.text[:500]}
    return {"ok": True, "result": resp.json()}


async def napi_dry_run(
    intent_id: str,
    params: dict[str, Any],
    *,
    scope_devices: list[str] | None = None,
) -> dict[str, Any]:
    """Render + safety-evaluate without writing a plan row."""
    if scope_devices:
        device = _scope_device(params)
        if isinstance(device, str) and device not in scope_devices:
            return {
                "ok": False, "reason": "device_out_of_scope",
                "device": device, "scope_devices": scope_devices,
            }
    client = get_napi_client()
    resp = await client.post(
        "/napi/dry-run",
        json={"intent": intent_id, "params": params},
    )
    if resp.status_code >= 400:
        return {"ok": False, "status": resp.status_code, "body": resp.text[:500]}
    return {"ok": True, "result": resp.json()}


async def napi_create_plan(
    intent_id: str,
    params: dict[str, Any],
    *,
    scope_devices: list[str] | None = None,
) -> dict[str, Any]:
    """Create a PROPOSED plan row. HITL approval lands downstream."""
    if scope_devices:
        device = _scope_device(params)
        if isinstance(device, str) and device not in scope_devices:
            return {
                "ok": False, "reason": "device_out_of_scope",
                "device": device, "scope_devices": scope_devices,
            }
    client = get_napi_client()
    resp = await client.post(
        "/napi/plans",
        json={"intent": intent_id, "params": params},
    )
    if resp.status_code >= 400:
        return {"ok": False, "status": resp.status_code, "body": resp.text[:500]}
    return {"ok": True, "plan": resp.json()}


_INTENT_PARAMS = {
    "type": "object",
    "additionalProperties": False,
    "required": ["intent_id", "params"],
    "properties": {
        "intent_id": {"type": "string"},
        "params": {"type": "object"},
    },
}


NAPI_TOOLS: dict[str, ToolBinding] = {
    "napi.list_intents": ToolBinding(
        name="napi.list_intents",
        impl=napi_list_intents,
        declaration=build_tool_decl(
            name="napi.list_intents",
            description="List all intents in the NAPI catalogue.",
            parameters={"type": "object", "additionalProperties": False},
        ),
    ),
    "napi.render": ToolBinding(
        name="napi.render",
        impl=napi_render,
        declaration=build_tool_decl(
            name="napi.render",
            description="Render an intent into vendor commands (no execution).",
            parameters=_INTENT_PARAMS,
        ),
    ),
    "napi.dry_run": ToolBinding(
        name="napi.dry_run",
        impl=napi_dry_run,
        declaration=build_tool_decl(
            name="napi.dry_run",
            description="Render + safety-check an intent without creating a plan.",
            parameters=_INTENT_PARAMS,
        ),
    ),
    "napi.create_plan": ToolBinding(
        name="napi.create_plan",
        impl=napi_create_plan,
        declaration=build_tool_decl(
            name="napi.create_plan",
            description=(
                "Create a PROPOSED plan row; HITL operator approval is "
                "required before execution."
            ),
            parameters=_INTENT_PARAMS,
        ),
    ),
}


__all__ = [
    "NAPI_TOOLS",
    "napi_create_plan",
    "napi_dry_run",
    "napi_list_intents",
    "napi_render",
]
