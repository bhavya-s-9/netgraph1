"""Process-singleton agent registry.

Each of the seven agents instantiates exactly once at process startup
and registers via `register(agent)`. The registry then wires the
agent's declared topics to the EventBus, and every bus delivery flows
through `dispatch(agent, event)` so the audit lifecycle is uniform.

Per `docs_netgraph/06-agent_orchestration.md` § "Subscription contract"
+ § "Agent run lifecycle".
"""

from __future__ import annotations

from src.agents.orchestrator.agent_base import Agent
from src.agents.orchestrator.bus import BusEvent, EventBus, get_bus
from src.agents.orchestrator.dispatcher import dispatch
from src.common.logging import logger


class AgentRegistry:
    """Holds every registered agent and tracks which topics it serves."""

    def __init__(self, *, bus: EventBus | None = None) -> None:
        self._bus = bus or get_bus()
        self._agents: dict[str, Agent] = {}

    @property
    def bus(self) -> EventBus:
        return self._bus

    def register(self, agent: Agent) -> None:
        """Register `agent`, subscribing it to all of its declared topics.

        Duplicate names raise; topics are deduped per-agent. Each
        agent gets its own per-topic queue + reader task on the bus.
        """
        if agent.name in self._agents:
            raise ValueError(f"agent {agent.name!r} already registered")
        self._agents[agent.name] = agent

        async def _handler(event: BusEvent, *, _agent: Agent = agent) -> None:
            await dispatch(_agent, event)

        seen: set[str] = set()
        for topic in agent.topics:
            if topic in seen:
                continue
            seen.add(topic)
            self._bus.subscribe(
                topic,
                _handler,
                queue_size=agent.queue_size,
                handler_name=f"{agent.name}.handle({topic})",
            )
        logger.bind(process="agents").info(
            "agent registered",
            agent=agent.name,
            topics=list(seen),
            queue_size=agent.queue_size,
            run_timeout_sec=agent.run_timeout_sec,
        )

    def get(self, name: str) -> Agent:
        """Return the registered agent named `name`; raises if unknown."""
        try:
            return self._agents[name]
        except KeyError as exc:
            raise KeyError(f"unknown agent: {name!r}") from exc

    def names(self) -> list[str]:
        """Sorted list of registered agent names — for /agents/health etc."""
        return sorted(self._agents)

    async def start(self) -> None:
        """Start the underlying bus. Idempotent."""
        await self._bus.start()

    async def stop(self) -> None:
        """Stop the underlying bus. Idempotent."""
        await self._bus.stop()


# ---- process-singleton ------------------------------------------------

_REGISTRY: AgentRegistry | None = None


def get_registry() -> AgentRegistry:
    global _REGISTRY
    if _REGISTRY is None:
        _REGISTRY = AgentRegistry()
    return _REGISTRY


def register(agent: Agent) -> None:
    """Convenience: register `agent` on the process-singleton registry."""
    get_registry().register(agent)


def reset_registry() -> None:
    """Drop the singleton (test helper)."""
    global _REGISTRY
    _REGISTRY = None


__all__ = [
    "AgentRegistry",
    "get_registry",
    "register",
    "reset_registry",
]
