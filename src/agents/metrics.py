"""Per-agent SLO metrics — Iter 14 G4 (2026-06-01).

Exposes Prometheus instruments the agents process scrapes at
`/metrics`. The Histogram lets a dashboard plot **p50 / p95 / p99
agent_response_seconds per agent name + outcome** so each agent class
has its own published SLO line, not a fleet-wide average.

Wiring:
  - `register(registry)` is called from `src/agents/main.py` lifespan
    against `app.state.registry`; this attaches the instruments to the
    agents process's own registry, not the global one.
  - `BaseLLMAgent.run()` wraps its work in `observe_run(...)` so every
    agent invocation contributes a sample.

Bucket choice: 0.1s up to 120s. NetoAI-shape Markdown responses
typically land in 3-15s; outliers we care about start at 30s+.
"""

from __future__ import annotations

import time
from contextlib import contextmanager
from typing import Any, Awaitable, Iterator, Literal

from prometheus_client import CollectorRegistry, Counter, Histogram

# Histogram buckets (seconds) — tuned for LLM-driven agent latencies.
_BUCKETS: tuple[float, ...] = (
    0.1, 0.25, 0.5, 1.0, 2.0, 3.0, 5.0, 8.0, 13.0, 21.0,
    34.0, 55.0, 89.0, 120.0,
)

# Lazily allocated at register() time so importing this module from
# tests doesn't poison the default Prometheus registry.
_HISTOGRAM: Histogram | None = None
_COUNTER: Counter | None = None

AgentOutcome = Literal["success", "failure"]


def register(registry: CollectorRegistry) -> None:
    """Idempotent — registers the agent SLO metrics onto `registry`.

    Safe to call multiple times in the same process; subsequent calls
    are no-ops once instruments exist.
    """
    global _HISTOGRAM, _COUNTER
    if _HISTOGRAM is not None and _COUNTER is not None:
        return
    _HISTOGRAM = Histogram(
        "agent_response_seconds",
        "Per-agent end-to-end run latency (entry → exit).",
        labelnames=("agent", "outcome"),
        buckets=_BUCKETS,
        registry=registry,
    )
    _COUNTER = Counter(
        "agent_runs_total",
        "Total agent invocations by outcome.",
        labelnames=("agent", "outcome"),
        registry=registry,
    )


def reset() -> None:
    """Test-only: drop module-level handles so the next `register()`
    re-attaches against a fresh registry."""
    global _HISTOGRAM, _COUNTER
    _HISTOGRAM = None
    _COUNTER = None


def _observe(agent: str, outcome: AgentOutcome, duration_sec: float) -> None:
    if _HISTOGRAM is None or _COUNTER is None:
        # Never registered (e.g. unit test running BaseLLMAgent without
        # going through `create_app`). Drop silently — measurement is
        # observability, not correctness.
        return
    _HISTOGRAM.labels(agent, outcome).observe(duration_sec)
    _COUNTER.labels(agent, outcome).inc()


@contextmanager
def observe_run(agent: str) -> Iterator[None]:
    """Context manager — wraps an agent invocation, records latency +
    outcome. Re-raises any exception unchanged after recording."""
    start = time.perf_counter()
    outcome: AgentOutcome = "success"
    try:
        yield
    except BaseException:
        outcome = "failure"
        raise
    finally:
        _observe(agent, outcome, time.perf_counter() - start)


async def observe_run_result(agent: str, coro: Awaitable[Any]) -> Any:
    """Async variant that inspects the awaited result.

    An `AgentResult` whose `status != OK` is treated as `failure` for
    the SLO label. Raised exceptions are also `failure` and re-raised.
    Returns whatever `coro` returned.
    """
    # Local import — agent_base imports this module transitively; lazy
    # import avoids the cycle on first load.
    from src.agents.orchestrator.agent_base import (
        AgentResult, AgentResultStatus,
    )
    start = time.perf_counter()
    outcome: AgentOutcome = "success"
    try:
        result = await coro
        if isinstance(result, AgentResult) and result.status != AgentResultStatus.OK:
            outcome = "failure"
        return result
    except BaseException:
        outcome = "failure"
        raise
    finally:
        _observe(agent, outcome, time.perf_counter() - start)


__all__ = ["observe_run", "observe_run_result", "register", "reset"]
