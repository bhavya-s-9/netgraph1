"""Agents process orchestration layer.

Per `docs_netgraph/06-agent_orchestration.md`. Components:

- `bus`        — in-process event bus (asyncio.Queue per topic, FIFO,
                 overflow drops oldest + audit EVENT_DROPPED)
- `agent_base` — Agent ABC + AgentState / AgentResult dataclasses
- `dispatcher` — run-lifecycle wrapper (audit AGENT_STARTED/COMPLETED/
                 TIMEOUT/FAILED, per-agent timeout, escalation hook)
- `registry`   — process-singleton agent registry; agents register their
                 topic subscriptions at startup

D5 NetoAI parity fold-in (2026-06-01): `AgentState.scope_devices` carries
the operator's drag-drop / per-tab scope all the way through every
tool call.
"""

from __future__ import annotations

from src.agents.orchestrator.agent_base import (
    Agent,
    AgentResult,
    AgentResultStatus,
    AgentState,
)
from src.agents.orchestrator.bus import EventBus, BusEvent, get_bus, reset_bus
from src.agents.orchestrator.dispatcher import dispatch
from src.agents.orchestrator.registry import (
    AgentRegistry,
    get_registry,
    register,
    reset_registry,
)

__all__ = [
    "Agent",
    "AgentRegistry",
    "AgentResult",
    "AgentResultStatus",
    "AgentState",
    "BusEvent",
    "EventBus",
    "dispatch",
    "get_bus",
    "get_registry",
    "register",
    "reset_bus",
    "reset_registry",
]
