"""Agents process.

Seven LangGraph agents, event bus, audit hash chain, plan approval lifecycle.
Per `docs_netgraph/06-agent_orchestration.md`.

Use `bootstrap_agents()` at process startup to instantiate + register all
seven agents on the singleton EventBus.
"""

from __future__ import annotations

from src.agents.capacity import CapacityManagementAgent
from src.agents.config_mgmt import ConfigManagementAgent
from src.agents.customer_ops import CustomerOpsAgent
from src.agents.orchestrator import AgentRegistry, get_registry
from src.agents.path import PathAgent
from src.agents.planning import PlanningAgent
from src.agents.prediction import AlarmPredictionAgent
from src.agents.sellable_bw import SellableBandwidthAgent
from src.agents.troubleshooting import TroubleshootingAgent
from src.agents.wiki_maintainer import WikiMaintainerAgent

# Iter 12 (2026-06-01) adds two NetoAI-parity specialists for the
# chat-pane flow (D2 PathAgent + D3 SellableBandwidthAgent). They join
# the original seven agents — the seven count in
# `docs_netgraph/00-architecture_overview.md:134` reflects the
# situation-driven set, and the new pair are conversational specialists
# routed by D1 `nl_router`, not new situation handlers.
AGENT_CLASSES = (
    TroubleshootingAgent,
    AlarmPredictionAgent,
    CapacityManagementAgent,
    ConfigManagementAgent,
    CustomerOpsAgent,
    PlanningAgent,
    WikiMaintainerAgent,
    PathAgent,
    SellableBandwidthAgent,
)


def bootstrap_agents(registry: AgentRegistry | None = None) -> AgentRegistry:
    """Instantiate every agent + register on the bus.

    Returns the registry so `main.py` can `await registry.start()`.
    Idempotent: guards against duplicate registration by checking
    `reg.names()` before each `reg.register()` call — Registry.register
    itself raises on duplicates.
    """
    reg = registry or get_registry()
    existing = set(reg.names())
    for cls in AGENT_CLASSES:
        if cls.name in existing:
            continue
        reg.register(cls())
    return reg


__all__ = [
    "AGENT_CLASSES",
    "AlarmPredictionAgent",
    "CapacityManagementAgent",
    "ConfigManagementAgent",
    "CustomerOpsAgent",
    "PathAgent",
    "PlanningAgent",
    "SellableBandwidthAgent",
    "TroubleshootingAgent",
    "WikiMaintainerAgent",
    "bootstrap_agents",
]
