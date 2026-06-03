"""Agent run lifecycle wrapper.

Per `docs_netgraph/06-agent_orchestration.md` § "Agent run lifecycle":

```
async def run_agent(agent, event):
    run_id = uuid4()
    audit.write(AGENT_STARTED, agent=agent.name, run_id=run_id, trigger=event)
    state = AgentState(situation=event.payload, ...)
    try:
        async with timeout(agent.run_timeout_sec):
            result = await agent.run(state)
        audit.write(AGENT_COMPLETED, ...)
    except TimeoutError:
        audit.write(AGENT_TIMEOUT, ...)
    except Exception as e:
        audit.write(AGENT_FAILED, ...)
        if agent.escalate_on_error:
            escalate(state.situation)
```

This module wraps that lifecycle so `bus.py` (and any direct caller)
can dispatch an agent against a `BusEvent` with one async call.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

from src.agents.audit import AuditEvent, get_writer
from src.agents.audit.events import (
    AGENT_COMPLETED,
    AGENT_FAILED,
    AGENT_STARTED,
    AGENT_TIMEOUT,
    SITUATION_ESCALATED,
)
from src.agents.orchestrator.agent_base import (
    Agent,
    AgentResult,
    AgentResultStatus,
    AgentState,
)
from src.agents.orchestrator.bus import BusEvent
from src.common.logging import logger


def _extract_scope_devices(payload: dict[str, Any]) -> list[str]:
    """Pull `scope_devices` out of the event payload (D5 fold-in).

    Conventions accepted:
      - `scope_devices: list[str]`   (preferred)
      - `device: str`                (single-device shorthand)
      - `devices: list[str]`         (alias)
    Empty list = no scope filter.
    """
    if "scope_devices" in payload:
        v = payload["scope_devices"]
        if isinstance(v, list):
            return [str(x) for x in v if isinstance(x, str)]
    if "devices" in payload:
        v = payload["devices"]
        if isinstance(v, list):
            return [str(x) for x in v if isinstance(x, str)]
    if "device" in payload and isinstance(payload["device"], str):
        return [payload["device"]]
    return []


def _extract_tenant_id(payload: dict[str, Any]) -> str | None:
    raw = payload.get("tenant_id")
    return str(raw) if isinstance(raw, str) else None


def _extract_situation_id(payload: dict[str, Any]) -> str | None:
    raw = payload.get("situation_id") or payload.get("id")
    return str(raw) if isinstance(raw, str) else None


def _safe_summary(value: Any, *, key: str) -> dict[str, Any]:
    """Trim a summary for audit — avoid writing megabytes of structured output
    into every AGENT_COMPLETED row. Real structured_output is persisted
    elsewhere (`agent_runs` table in Iter 6.5)."""
    if not isinstance(value, dict):
        return {key: repr(value)[:200]}
    _MAX_ITEMS = 5
    out: dict[str, Any] = {}
    for k, v in value.items():
        if isinstance(v, (str, int, float, bool)) or v is None:
            out[k] = v
        elif isinstance(v, (list, tuple)):
            trimmed = list(v[:_MAX_ITEMS])
            out[k] = trimmed if len(v) <= _MAX_ITEMS else trimmed + [f"…+{len(v) - _MAX_ITEMS} more"]
        elif isinstance(v, dict):
            trimmed_d = dict(list(v.items())[:_MAX_ITEMS])
            out[k] = trimmed_d if len(v) <= _MAX_ITEMS else {**trimmed_d, "…": f"+{len(v) - _MAX_ITEMS} more keys"}
        else:
            out[k] = f"<{type(v).__name__}>"
    return out


async def dispatch(agent: Agent, event: BusEvent) -> AgentResult:
    """Run `agent` once against `event`, with the full audit lifecycle.

    Returns the `AgentResult` (never raises — exceptions become
    `AgentResult.error()`). Caller is responsible for any further
    persistence; this layer only chains audit rows.

    D5 fold-in (2026-06-01): `scope_devices` extracted from the event
    payload and placed on the AgentState so every downstream tool call
    can enforce it.
    """
    writer = get_writer()
    state = AgentState(
        agent_name=agent.name,
        trigger_topic=event.topic,
        trigger_payload=event.payload,
        tenant_id=_extract_tenant_id(event.payload),
        scope_devices=_extract_scope_devices(event.payload),
    )
    situation_id = _extract_situation_id(event.payload)
    log = logger.bind(
        process="agents",
        agent=agent.name,
        run_id=state.run_id,
        topic=event.topic,
        event_id=event.event_id,
    )
    log.info("agent dispatch starting")

    import datetime as _dt
    started_at_iso = _dt.datetime.now(tz=_dt.UTC).isoformat()
    await writer.write(
        AuditEvent(
            event_type=AGENT_STARTED,
            agent=agent.name,
            tenant_id=state.tenant_id,
            situation_id=situation_id,
            payload={
                "run_id": state.run_id,
                "started_at": started_at_iso,
                "trigger_topic": event.topic,
                "trigger_event_id": event.event_id,
                "scope_devices": state.scope_devices,
            },
        )
    )

    started_at = time.monotonic()
    result: AgentResult
    try:
        result = await asyncio.wait_for(
            agent.run(state),
            timeout=agent.run_timeout_sec,
        )
        result.duration_sec = time.monotonic() - started_at
        await writer.write(
            AuditEvent(
                event_type=AGENT_COMPLETED,
                agent=agent.name,
                tenant_id=state.tenant_id,
                situation_id=situation_id,
                payload={
                    "run_id": state.run_id,
                    "status": result.status.value,
                    "duration_sec": round(result.duration_sec, 3),
                    "confidence": result.confidence,
                    "summary": _safe_summary(result.summary, key="result"),
                },
            )
        )
        log.info(
            "agent dispatch completed",
            status=result.status.value,
            duration_sec=round(result.duration_sec, 3),
        )
        return result
    except TimeoutError:
        duration = time.monotonic() - started_at
        await writer.write(
            AuditEvent(
                event_type=AGENT_TIMEOUT,
                agent=agent.name,
                tenant_id=state.tenant_id,
                situation_id=situation_id,
                payload={
                    "run_id": state.run_id,
                    "timeout_sec": agent.run_timeout_sec,
                    "duration_sec": round(duration, 3),
                },
            )
        )
        log.warning("agent timed out", timeout_sec=agent.run_timeout_sec)
        if agent.escalate_on_error and situation_id is not None:
            await writer.write(
                AuditEvent(
                    event_type=SITUATION_ESCALATED,
                    agent=agent.name,
                    tenant_id=state.tenant_id,
                    situation_id=situation_id,
                    payload={
                        "reason": "agent_timeout",
                        "run_id": state.run_id,
                    },
                )
            )
        return AgentResult.timeout(after_sec=duration)
    except asyncio.CancelledError:
        # Close the AGENT_STARTED row so the chain doesn't have unclosed runs.
        # Use shield so the write itself isn't immediately cancelled.
        duration = time.monotonic() - started_at
        try:
            await asyncio.shield(writer.write(
                AuditEvent(
                    event_type=AGENT_FAILED,
                    agent=agent.name,
                    tenant_id=state.tenant_id,
                    situation_id=situation_id,
                    payload={
                        "run_id": state.run_id,
                        "error": "CancelledError",
                        "error_type": "CancelledError",
                        "duration_sec": round(duration, 3),
                    },
                )
            ))
        except Exception:  # noqa: BLE001
            pass
        raise
    except Exception as exc:  # noqa: BLE001 — agent failure must not kill bus
        duration = time.monotonic() - started_at
        await writer.write(
            AuditEvent(
                event_type=AGENT_FAILED,
                agent=agent.name,
                tenant_id=state.tenant_id,
                situation_id=situation_id,
                payload={
                    "run_id": state.run_id,
                    "error": str(exc),
                    "error_type": type(exc).__name__,
                    "duration_sec": round(duration, 3),
                },
            )
        )
        log.error("agent failed", error=str(exc))
        if agent.escalate_on_error and situation_id is not None:
            await writer.write(
                AuditEvent(
                    event_type=SITUATION_ESCALATED,
                    agent=agent.name,
                    tenant_id=state.tenant_id,
                    situation_id=situation_id,
                    payload={
                        "reason": "agent_failed",
                        "error": str(exc),
                        "run_id": state.run_id,
                    },
                )
            )
        return AgentResult.failure(exc)


__all__ = ["dispatch"]
