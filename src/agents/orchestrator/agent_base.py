"""Agent abstract base + lifecycle dataclasses.

Per `docs_netgraph/06-agent_orchestration.md` "Agent run lifecycle".

D5 fold-in (2026-06-01, Decision 2): `AgentState.scope_devices` is the
operator's per-tab / drag-drop scope. Every agent reads it; every tool
call MUST honour it as a hard filter (enforced in `src/agents/tools/`).

D7 fold-in (2026-06-01): `AgentResult.markdown_response` is the
NetoAI-shape long-form response the chat pane renders (per-section
drill-down + Final Verdict). The Markdown validator at
`src/agents/llm/markdown_validator.py` rejects results that don't
follow the shape.
"""

from __future__ import annotations

import abc
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import Enum
from typing import Any


class AgentResultStatus(str, Enum):
    """Outcome of one agent run."""

    OK = "ok"
    TIMEOUT = "timeout"
    ERROR = "error"
    ESCALATED = "escalated"


@dataclass(slots=True)
class AgentState:
    """Input state passed into `Agent.run()`.

    `scope_devices` (D5 fold-in) is the **mandatory** scope filter the
    operator selected. Agents pass this through to every tool call so the
    twin / napi / wiki / rag tools query only inside the scope. Empty
    list = "no scope filter; query the whole fleet" (only used for
    timer-driven agents like Capacity Mgmt).
    """

    run_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    agent_name: str = ""
    trigger_topic: str = ""
    trigger_payload: dict[str, Any] = field(default_factory=dict)
    tenant_id: str | None = None
    scope_devices: list[str] = field(default_factory=list)
    # Free-form session context (D4 ConversationSession lands in Iter 12).
    session: dict[str, Any] = field(default_factory=dict)
    started_at: datetime = field(default_factory=lambda: datetime.now(tz=UTC))


@dataclass(slots=True)
class AgentResult:
    """Output of one agent run."""

    status: AgentResultStatus
    summary: dict[str, Any] = field(default_factory=dict)
    structured_output: dict[str, Any] = field(default_factory=dict)
    # D7 fold-in (2026-06-01): NetoAI long-form Markdown response that
    # the chat pane renders. Populated by agents whose v1.md system
    # prompt mandates the "Response shape (MANDATORY)" section.
    markdown_response: str | None = None
    confidence: str | None = None  # HIGH | MEDIUM | LOW per 06-confidence_numeric_scoring.md
    error: str | None = None
    duration_sec: float | None = None

    @classmethod
    def ok(
        cls,
        *,
        summary: dict[str, Any] | None = None,
        structured_output: dict[str, Any] | None = None,
        markdown_response: str | None = None,
        confidence: str | None = None,
    ) -> AgentResult:
        return cls(
            status=AgentResultStatus.OK,
            summary=summary or {},
            structured_output=structured_output or {},
            markdown_response=markdown_response,
            confidence=confidence,
        )

    @classmethod
    def timeout(cls, *, after_sec: float) -> AgentResult:
        return cls(
            status=AgentResultStatus.TIMEOUT,
            summary={"timed_out_after_sec": after_sec},
            error="timeout",
            duration_sec=after_sec,
        )

    @classmethod
    def failure(cls, exc: BaseException) -> AgentResult:
        """Build an ERROR result from an exception.

        Named `failure` rather than `error` because `error` is also a field
        on this dataclass; `slots=True` would shadow the classmethod.
        """
        return cls(
            status=AgentResultStatus.ERROR,
            summary={"error_type": type(exc).__name__},
            error=str(exc),
        )

    @classmethod
    def escalated(cls, *, reason: str) -> AgentResult:
        return cls(
            status=AgentResultStatus.ESCALATED,
            summary={"reason": reason},
        )


class Agent(abc.ABC):
    """Abstract base for the seven agents.

    Subclasses live under `src/agents/<agent_name>/agent.py` per
    `docs_netgraph/06-agent_orchestration.md`. The orchestrator
    instantiates each subclass exactly once at startup.
    """

    #: Stable lowercase identifier — must match `prompts/<name>/` directory.
    name: str = ""

    #: Topics this agent subscribes to (per `06-agent_orchestration.md`
    #: § "Topic catalogue"). The bus delivers to `handle_event` per topic.
    topics: tuple[str, ...] = ()

    #: Per-agent timeout from `06-agent_orchestration.md` § "Agent run
    #: lifecycle". Hard-wrapped around `Agent.run`.
    run_timeout_sec: int = 60

    #: Per-agent inbound queue size before overflow drops. Defaults to 100
    #: per `06-agent_orchestration.md` § "Subscription contract".
    queue_size: int = 100

    #: When True, an uncaught exception inside `Agent.run` escalates the
    #: triggering Situation (e.g. Troubleshooting Agent failure → human).
    escalate_on_error: bool = False

    #: Intermediate base classes set this to opt out of the name/topics
    #: validation (e.g. `BaseLLMAgent` declares it because concrete agents
    #: subclass it). Concrete subclasses MUST leave it False.
    _abstract_subclass: bool = False

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        if cls.__dict__.get("_abstract_subclass", False):
            return
        if not cls.name:
            raise TypeError(f"{cls.__name__} must set `name`")
        if not cls.topics:
            raise TypeError(f"{cls.__name__} must declare at least one topic")

    @abc.abstractmethod
    async def run(self, state: AgentState) -> AgentResult:
        """Execute one run of the agent. Implementations populate
        `AgentResult.structured_output` per the agent's
        `prompts/<name>/v1_schema.json` and `markdown_response` per the
        D7 mandated shape."""
        raise NotImplementedError


__all__ = [
    "Agent",
    "AgentResult",
    "AgentResultStatus",
    "AgentState",
]
