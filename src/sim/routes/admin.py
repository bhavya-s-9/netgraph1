"""Sim admin routes — fault injection + reset for demos and tests.

Audit #5: the Marie demo script referenced `POST /sim/fault/inject` and
`POST /sim/reset` which didn't exist. Both implemented here.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from src.napi.read.health_prober import fault_injector, link_fault_injector

router = APIRouter(prefix="/sim/admin", tags=["sim", "admin"])


@router.post("/fault/inject-device-down")
def inject_device_down(payload: dict[str, Any]) -> dict[str, Any]:
    """Mark a device down so every link touching it inherits the fault and
    every service whose path runs through it goes red. Matches the
    Scenario-5 "adjacency_down" intent."""
    device = str(payload.get("device", "")).strip()
    if not device:
        return {"ok": False, "reason": "device required"}
    link_fault_injector().down_device(device)
    return {"ok": True, "device": device, "kind": "device_down"}


@router.post("/fault/inject-link-down")
def inject_link_down(payload: dict[str, Any]) -> dict[str, Any]:
    link_id = str(payload.get("link_id", "")).strip()
    if not link_id:
        return {"ok": False, "reason": "link_id required"}
    link_fault_injector().down_link(link_id)
    return {"ok": True, "link_id": link_id, "kind": "link_down"}


@router.post("/fault/inject-link-degraded")
def inject_link_degraded(payload: dict[str, Any]) -> dict[str, Any]:
    link_id = str(payload.get("link_id", "")).strip()
    if not link_id:
        return {"ok": False, "reason": "link_id required"}
    link_fault_injector().degrade_link(link_id)
    return {"ok": True, "link_id": link_id, "kind": "link_degraded"}


@router.post("/fault/heal-link")
def heal_link(payload: dict[str, Any]) -> dict[str, Any]:
    link_id = str(payload.get("link_id", "")).strip()
    link_fault_injector().heal_link(link_id)
    return {"ok": True, "link_id": link_id}


@router.post("/fault/heal-device")
def heal_device(payload: dict[str, Any]) -> dict[str, Any]:
    device = str(payload.get("device", "")).strip()
    link_fault_injector().heal_device(device)
    return {"ok": True, "device": device}


@router.post("/reset")
def reset() -> dict[str, Any]:
    """Wipe per-service + per-link fault injection state. Use between
    demo runs to get a clean slate."""
    fault_injector().reset()
    link_fault_injector().reset()
    return {"ok": True, "scope": "sim_fault_injectors"}
