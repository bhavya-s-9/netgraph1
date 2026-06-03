"""Fault injection / clear / catalogue / preview / active endpoints + sim grader.

Per `docs_netgraph/09-api_reference.md` Sim endpoints:
- GET  /sim/faults/catalogue
- POST /sim/faults/inject     (Iter 9: optional `duration_seconds`)
- POST /sim/faults/clear      (Iter 9: optional `fault_id` for specific clear)
- GET  /sim/faults/active     (Iter 9: gated behind X-Inter-Service-Key)
- POST /sim/faults/preview    (Iter 9: vendor-specific syslog/SNMP/gNMI render)
- POST /sim/remediate         (Iter 5 implementation)
"""

from __future__ import annotations

import asyncio
import secrets
from typing import Any

from fastapi import APIRouter, Header, HTTPException, status
from pydantic import BaseModel, Field

from src.common.config import settings
from src.common.logging import logger
from src.sim.device_registry import get_registry
from src.sim.scenarios.engine import (
    FaultAlreadyActive,
    TargetInterfaceMissing,
    UnknownDevice,
    get_engine,
)
from src.sim.scenarios.loader import all_fault_ids, fault as fault_by_id, load_catalogue

router = APIRouter(prefix="/sim", tags=["sim", "scenarios"])

# `asyncio.create_task` only holds a weak reference — without an
# explicit strong reference the task can be GC'd mid-execution. Every
# fire-and-forget task launched from this module is parked here and
# auto-removed on completion.
_BACKGROUND_TASKS: set[asyncio.Task[Any]] = set()


def _spawn(coro: Any, *, name: str | None = None) -> asyncio.Task[Any]:
    task = asyncio.create_task(coro, name=name)
    _BACKGROUND_TASKS.add(task)
    task.add_done_callback(_BACKGROUND_TASKS.discard)
    return task


class InjectRequest(BaseModel):
    fault_id: str
    target_hostname: str
    target_interface: str | None = None
    # Iter 9.6 (2026-06-01) — auto-clear the fault after this many seconds.
    # `None` = use the catalogue's `recovery_cascade` timing (default).
    duration_seconds: float | None = Field(default=None, ge=0.0, le=86_400.0)


class ClearRequest(BaseModel):
    target_hostname: str
    # Iter 9.1 (2026-06-01) — when provided, clear only this specific fault.
    # When omitted, clear ALL active faults on the device.
    fault_id: str | None = None
    cleared_by: str = "operator_clear"


class PreviewRequest(BaseModel):
    fault_id: str
    target_hostname: str
    target_interface: str | None = None
    vendor: str | None = Field(
        default=None,
        description=(
            "Restrict preview to one vendor's templates. When omitted, "
            "renders for every applicable vendor."
        ),
    )


class RemediateRequest(BaseModel):
    device: str
    vendor: str
    protocol: str = "ssh_cli"
    intent: str
    commands: list[str] = Field(min_length=1)


@router.get("/faults/catalogue")
async def faults_catalogue() -> dict[str, Any]:
    cat = load_catalogue()
    return {
        "version": cat.version,
        "count": len(cat.faults),
        "fault_ids": list(all_fault_ids()),
        "faults": [
            {
                "fault_id": f.fault_id,
                "category": f.category,
                "severity": f.severity,
                "urgency": f.urgency,
                "applicable_roles": list(f.applicable_roles),
                "applicable_vendors": list(f.applicable_vendors),
                "primary_alarm": f.primary_alarm.model_dump(),
                "intent_for_resolution": f.intent_for_resolution,
                "description": f.description,
            }
            for f in cat.faults
        ],
    }


async def _schedule_auto_clear(
    target_hostname: str, fault_id: str, duration_seconds: float,
) -> None:
    """Iter 9.6 helper — wait `duration_seconds` then clear the specific fault."""
    try:
        await asyncio.sleep(duration_seconds)
    except asyncio.CancelledError:
        return
    engine = get_engine()
    cleared = await engine.clear(
        target_hostname=target_hostname,
        fault_id=fault_id,
        cleared_by="auto_clear_duration",
        registry=get_registry(),
    )
    if cleared:
        logger.bind(process="sim").info(
            "auto-clear fired", device=target_hostname, fault_id=fault_id,
            duration_seconds=duration_seconds,
        )


@router.post("/faults/inject")
async def faults_inject(req: InjectRequest) -> dict[str, Any]:
    registry = get_registry()
    if registry.get(req.target_hostname) is None:
        raise HTTPException(404, {"error": "unknown_device", "device": req.target_hostname})
    engine = get_engine()
    try:
        injection = await engine.inject(
            fault_id=req.fault_id,
            target_hostname=req.target_hostname,
            target_interface=req.target_interface,
            registry=registry,
        )
    except KeyError as e:
        raise HTTPException(404, {"error": "unknown_fault_id", "fault_id": req.fault_id}) from e
    except UnknownDevice as e:
        raise HTTPException(404, {"error": "unknown_device", "device": req.target_hostname}) from e
    except TargetInterfaceMissing as e:
        raise HTTPException(422, {"error": "target_interface_missing", "detail": str(e)}) from e
    except FaultAlreadyActive as e:
        # Iter 9 multi-fault: this only fires when the SAME (device, fault_id)
        # combination is already active. Different fault_ids on the same
        # device coexist.
        raise HTTPException(
            409, {"error": "fault_already_active", "device": req.target_hostname,
                  "fault_id": req.fault_id},
        ) from e

    if req.duration_seconds is not None:
        _spawn(
            _schedule_auto_clear(
                req.target_hostname, req.fault_id, req.duration_seconds,
            ),
            name=f"auto-clear:{req.target_hostname}:{req.fault_id}",
        )

    return {
        "status": "injected",
        "fault_id": injection.fault_id,
        "primary_device": injection.primary_device,
        "primary_interface": injection.primary_interface,
        "injected_at": injection.injected_at.isoformat(),
        "scheduled_cascade_fires": len(injection.cascade_fires),
        "auto_clear_seconds": req.duration_seconds,
    }


@router.post("/faults/clear")
async def faults_clear(req: ClearRequest) -> dict[str, Any]:
    engine = get_engine()
    cleared = await engine.clear(
        target_hostname=req.target_hostname,
        fault_id=req.fault_id,
        cleared_by=req.cleared_by,
        registry=get_registry(),
    )
    if not cleared:
        return {
            "status": "no_active_fault",
            "device": req.target_hostname,
            "fault_id": req.fault_id,
        }
    return {
        "status": "cleared",
        "count": len(cleared),
        "items": [
            {
                "fault_id": inj.fault_id,
                "primary_device": inj.primary_device,
                "cleared_at": inj.cleared_at.isoformat() if inj.cleared_at else None,
                "cleared_by": inj.cleared_by,
            }
            for inj in cleared
        ],
    }


def _require_inter_service_key(
    x_inter_service_key: str | None = Header(default=None),
) -> None:
    """Iter 9.3 gate — `/sim/faults/active` is cheat-channel data; only
    callers that hold the inter-service shared key may read it.

    The Sim Console UI calls this with the same header it uses for every
    other inter-service request; operator-side UIs (port 3030) do NOT.
    """
    if not secrets.compare_digest(
        x_inter_service_key or "", settings.inter_service_key or ""
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "error": "inter_service_key_required",
                "hint": "X-Inter-Service-Key header must match the configured shared key",
            },
        )


@router.get("/faults/active")
async def faults_active(
    x_inter_service_key: str | None = Header(default=None),
) -> dict[str, Any]:
    """Cheat-channel view of currently-active faults. Sim Console only.

    Iter 9.3 (2026-06-01) — gated behind `X-Inter-Service-Key`.
    Operator-side UIs MUST NOT see this — fault truth lives in sim only
    per the CLAUDE.md zero-cheat rule + ADR-0019.
    """
    _require_inter_service_key(x_inter_service_key)
    engine = get_engine()
    return {
        "count": engine.active_fault_count,
        "items": [
            {
                "fault_id": inj.fault_id,
                "primary_device": inj.primary_device,
                "primary_interface": inj.primary_interface,
                "injected_at": inj.injected_at.isoformat(),
                "cascade_scheduled": len(inj.cascade_fires),
            }
            for inj in engine.active_faults()
        ],
    }


@router.post("/faults/preview")
async def faults_preview(req: PreviewRequest) -> dict[str, Any]:
    """Iter 9.5 — server-side render of the per-vendor syslog / SNMP / gNMI
    templates a fault would emit, without actually injecting it.

    Used by the Sim Console fault-inject form's Preview pane so operators
    can read what the alarm would look like before committing.
    """
    try:
        spec = fault_by_id(req.fault_id)
    except KeyError as e:
        raise HTTPException(
            404, {"error": "unknown_fault_id", "fault_id": req.fault_id},
        ) from e
    reg = get_registry()
    device = reg.get(req.target_hostname)
    if device is None:
        raise HTTPException(
            404, {"error": "unknown_device", "device": req.target_hostname},
        )
    if req.target_interface is not None and req.target_interface not in device.interfaces:
        raise HTTPException(
            422,
            {
                "error": "target_interface_missing",
                "device": req.target_hostname,
                "interface": req.target_interface,
            },
        )

    vendors = (
        [req.vendor] if req.vendor is not None
        else list(spec.applicable_vendors)
    )
    interface_name = req.target_interface or next(iter(device.interfaces.keys()), "GigE0/0/0")

    # Severity + template tables live on the parent Fault, not the
    # PrimaryAlarm node (per src/sim/scenarios/schema.py).
    ctx: dict[str, Any] = {
        "hostname": req.target_hostname,
        "device": req.target_hostname,
        "interface": interface_name,
        "fault_id": req.fault_id,
        "severity": spec.severity,
        "alarm_type": spec.primary_alarm.type,
        "vendor": device.vendor,
    }

    snmp_by_vendor: dict[str, dict[str, Any]] = {}
    for entry in spec.snmp_oids:
        snmp_by_vendor[entry.vendor] = {
            "oid": entry.oid,
            "varbinds": dict(entry.varbinds),
        }

    syslog_per_vendor: dict[str, str] = {}
    snmp_per_vendor: dict[str, dict[str, Any]] = {}
    for v in vendors:
        tmpl = spec.syslog_templates.get(v)
        if tmpl is not None:
            try:
                syslog_per_vendor[v] = tmpl.format_map({**ctx, "vendor": v})
            except (KeyError, ValueError):
                # Template references a key we didn't bind; fall back to
                # the raw template so the operator still sees the shape.
                syslog_per_vendor[v] = tmpl
        if v in snmp_by_vendor:
            snmp_per_vendor[v] = {
                **snmp_by_vendor[v],
                "alarm_type": spec.primary_alarm.type,
                "severity": spec.severity,
            }

    return {
        "fault_id": req.fault_id,
        "target_hostname": req.target_hostname,
        "target_interface": interface_name,
        "fault_severity": spec.severity,
        "primary_alarm": {
            "type": spec.primary_alarm.type,
            "target": spec.primary_alarm.target,
            "primacy": spec.primary_alarm.primacy,
            "syslog_per_vendor": syslog_per_vendor,
            "snmp_per_vendor": snmp_per_vendor,
        },
        "cascade_steps": [
            {
                "alarm": s.alarm,
                "primacy": s.primacy,
                "delay_ms": s.delay_ms,
                "target_selector": s.target,
                "conditional": s.conditional,
            }
            for s in spec.cascade
        ],
        "applicable_vendors": list(spec.applicable_vendors),
    }


@router.post("/remediate")
async def sim_remediate(req: RemediateRequest) -> dict[str, Any]:
    """Iter 5 sim grader — strict vendor-grammar + intent-sequence verification.

    Canonical implementation in `src/sim/scenarios/grader.py`.
    """
    from src.sim.scenarios.grader import grade

    result = grade(
        device=req.device, vendor=req.vendor, intent=req.intent,
        commands=req.commands, apply_changes=True,
    )
    payload = {
        "graded": result.graded,
        "intent": result.intent,
        "vendor": result.vendor,
        "device": result.device,
        "matched_steps": result.matched_steps,
        "unmatched_commands": result.unmatched_commands,
        "applied_changes": result.applied_changes,
        "reason": result.reason,
    }
    if not result.accepted:
        raise HTTPException(422, payload)
    return payload


@router.post("/remediate/dry-run")
async def sim_remediate_dry_run(req: RemediateRequest) -> dict[str, Any]:
    """Render + validate without applying state changes."""
    from src.sim.scenarios.grader import grade

    result = grade(
        device=req.device, vendor=req.vendor, intent=req.intent,
        commands=req.commands, apply_changes=False,
    )
    payload = {
        "graded": result.graded,
        "intent": result.intent,
        "vendor": result.vendor,
        "device": result.device,
        "matched_steps": result.matched_steps,
        "unmatched_commands": result.unmatched_commands,
        "reason": result.reason,
        "dry_run": True,
    }
    if not result.accepted:
        raise HTTPException(422, payload)
    return payload


__all__ = ["router"]
