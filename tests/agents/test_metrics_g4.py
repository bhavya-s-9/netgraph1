"""Iter 14 G4 — per-agent-class agent_response_seconds_p95 metric.

Pin the labelling + outcome flip so dashboards built against the
`agent_response_seconds{agent="...",outcome="success|failure"}` series
don't break silently when an agent path changes.
"""

from __future__ import annotations

import pytest
from prometheus_client import CollectorRegistry

from src.agents.metrics import (
    observe_run,
    observe_run_result,
    register,
    reset,
)
from src.agents.orchestrator.agent_base import (
    AgentResult,
    AgentResultStatus,
)


@pytest.fixture(autouse=True)
def _fresh_registry() -> CollectorRegistry:
    """Each test gets a fresh registry — metric instruments are
    module-globals so `reset()` is mandatory between tests."""
    reset()
    reg = CollectorRegistry()
    register(reg)
    yield reg
    reset()


def _hist_sample(
    reg: CollectorRegistry, agent: str, outcome: str,
) -> dict[str, float]:
    """Pull histogram count + sum for one (agent, outcome) label pair."""
    out: dict[str, float] = {"count": 0.0, "sum": 0.0}
    for metric in reg.collect():
        if metric.name != "agent_response_seconds":
            continue
        for sample in metric.samples:
            if (
                sample.labels.get("agent") == agent
                and sample.labels.get("outcome") == outcome
            ):
                if sample.name.endswith("_count"):
                    out["count"] = sample.value
                elif sample.name.endswith("_sum"):
                    out["sum"] = sample.value
    return out


def _counter_value(
    reg: CollectorRegistry, agent: str, outcome: str,
) -> float:
    for metric in reg.collect():
        if metric.name != "agent_runs":
            continue
        for sample in metric.samples:
            if (
                sample.name == "agent_runs_total"
                and sample.labels.get("agent") == agent
                and sample.labels.get("outcome") == outcome
            ):
                return sample.value
    return 0.0


@pytest.mark.fast
def test_register_is_idempotent() -> None:
    """Calling register() twice in the same process must not raise
    Prometheus's "Duplicated timeseries" error."""
    reset()
    reg = CollectorRegistry()
    register(reg)
    register(reg)  # second call is a no-op
    register(reg)


@pytest.mark.fast
def test_observe_run_records_success_outcome(
    _fresh_registry: CollectorRegistry,
) -> None:
    reg = _fresh_registry
    with observe_run("troubleshooting"):
        pass
    sample = _hist_sample(reg, "troubleshooting", "success")
    assert sample["count"] == 1.0
    assert sample["sum"] > 0.0
    assert _counter_value(reg, "troubleshooting", "success") == 1.0


@pytest.mark.fast
def test_observe_run_records_failure_on_exception(
    _fresh_registry: CollectorRegistry,
) -> None:
    reg = _fresh_registry
    with pytest.raises(RuntimeError):
        with observe_run("planning"):
            raise RuntimeError("simulated tool failure")
    # Failure path increments the failure-labelled series.
    assert _hist_sample(reg, "planning", "failure")["count"] == 1.0
    assert _counter_value(reg, "planning", "failure") == 1.0
    # The success-labelled series remains untouched.
    assert _hist_sample(reg, "planning", "success")["count"] == 0.0


@pytest.mark.fast
async def test_observe_run_result_flips_to_failure_on_error_status(
    _fresh_registry: CollectorRegistry,
) -> None:
    """AgentResult with status != OK must register as `outcome=failure`
    even though no exception was raised."""
    reg = _fresh_registry

    async def _agent_returns_error() -> AgentResult:
        return AgentResult(
            status=AgentResultStatus.ERROR,
            summary={"reason": "tool loop exhausted"},
        )

    result = await observe_run_result(
        "customer_ops", _agent_returns_error(),
    )
    assert result.status == AgentResultStatus.ERROR
    assert _hist_sample(reg, "customer_ops", "failure")["count"] == 1.0
    assert _hist_sample(reg, "customer_ops", "success")["count"] == 0.0


@pytest.mark.fast
async def test_observe_run_result_records_success_on_ok(
    _fresh_registry: CollectorRegistry,
) -> None:
    reg = _fresh_registry

    async def _agent_returns_ok() -> AgentResult:
        return AgentResult.ok(summary={"rounds": 2})

    result = await observe_run_result("prediction", _agent_returns_ok())
    assert result.status == AgentResultStatus.OK
    assert _hist_sample(reg, "prediction", "success")["count"] == 1.0


@pytest.mark.fast
def test_per_agent_labels_are_independent(
    _fresh_registry: CollectorRegistry,
) -> None:
    """G4 specifically wants per-agent p95 — labels must NOT collapse
    across agent names."""
    reg = _fresh_registry
    with observe_run("troubleshooting"):
        pass
    with observe_run("planning"):
        pass
    with observe_run("planning"):
        pass
    assert _counter_value(reg, "troubleshooting", "success") == 1.0
    assert _counter_value(reg, "planning", "success") == 2.0


@pytest.mark.fast
def test_observe_without_registration_is_silent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If a unit test exercises BaseLLMAgent without going through
    `create_app`, the metrics module must drop samples silently
    (observability, not correctness)."""
    reset()
    # No `register()` call.
    with observe_run("not_registered"):
        pass
    # No exception expected. Counter doesn't exist.
