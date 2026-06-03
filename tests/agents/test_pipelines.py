"""Iter 6.5 agent-pipeline tests.

Verifies:
- All 7 agents instantiate and register cleanly on the bus
- Each agent's `prompts/<dir>/v1.md` + `v1_schema.json` are loadable
- Customer Ops A9 backfill turns missing/invalid impact_severity into
  one of {high, medium, low} via the per-class threshold table
- Customer Ops D11 backfill turns missing sla_renegotiation_proposals
  into [] (never None)
- BaseLLMAgent end-to-end with a fake LLM emits AgentResult with
  markdown_response + confidence + audit rows
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from src.agents import (
    AGENT_CLASSES,
    CustomerOpsAgent,
    TroubleshootingAgent,
    bootstrap_agents,
)
from src.agents.audit.chain import AuditWriter
from src.agents.customer_ops.agent import _derive_severity
from src.agents.llm import LLMResponse, ToolBinding, build_tool_decl
from src.agents.orchestrator import EventBus, AgentRegistry, AgentResultStatus, AgentState
from src.agents.orchestrator.bus import BusEvent
from src.agents.orchestrator.dispatcher import dispatch


# ---- registration -----------------------------------------------------


@pytest.mark.fast
def test_all_agents_register() -> None:
    bus = EventBus()
    reg = AgentRegistry(bus=bus)
    bootstrap_agents(reg)
    names = reg.names()
    # Iter 12 added PathAgent + SellableBandwidthAgent for the chat-pane
    # flow (D2 + D3). Original seven situation-driven agents remain.
    assert set(names) == {
        "troubleshooting", "prediction", "capacity", "config_mgmt",
        "customer_ops", "planning", "wiki_maintainer",
        "path", "sellable_bandwidth",
    }


@pytest.mark.fast
def test_bootstrap_is_idempotent() -> None:
    bus = EventBus()
    reg = AgentRegistry(bus=bus)
    bootstrap_agents(reg)
    bootstrap_agents(reg)  # second call must not raise
    assert len(reg.names()) == len(AGENT_CLASSES)


@pytest.mark.fast
def test_each_agent_has_loadable_prompts() -> None:
    for cls in AGENT_CLASSES:
        agent = cls()
        assert agent.system_prompt, f"{cls.name}: empty system prompt"
        schema = agent.output_schema
        assert isinstance(schema, dict)


@pytest.mark.fast
def test_topic_coverage_matches_orchestration_doc() -> None:
    """Per docs_netgraph/06-agent_orchestration.md § "Topic catalogue"."""
    expected = {
        "troubleshooting": {"situation.promoted"},
        "customer_ops": {"situation.promoted"},
        "planning": {"what_if.requested"},
        "prediction": {"tick.5min"},
        "capacity": {"tick.5min"},
        "config_mgmt": {"tick.5min", "drift.detected"},
        "wiki_maintainer": {"situation.closed", "tick.weekly"},
        # Iter 12 chat-pane specialists (D2 + D3) — invoked synchronously
        # via /agents/chat rather than published on the bus.
        "path": {"chat.path"},
        "sellable_bandwidth": {"chat.sellable_bw"},
    }
    for cls in AGENT_CLASSES:
        a = cls()
        assert set(a.topics) == expected[a.name], (
            f"{a.name} topics {a.topics} != expected {expected[a.name]}"
        )


# ---- Customer Ops A9 + D11 fold-ins ----------------------------------


@pytest.mark.fast
async def test_customer_ops_a9_backfills_missing_severity() -> None:
    agent = CustomerOpsAgent()
    state = AgentState(agent_name="customer_ops")
    final = {
        "impacted_customers": [
            {
                "customer_id": "cust_x",
                "sensitivity_profile": {
                    "latency_warn_ms": 50, "latency_critical_ms": 100,
                },
                "projected_latency_ms": 150,
                # impact_severity intentionally missing
            },
            {
                "customer_id": "cust_y",
                "sensitivity_profile": {
                    "latency_warn_ms": 50, "latency_critical_ms": 100,
                },
                "projected_latency_ms": 60,
                "impact_severity": "HIGH",  # casing must normalise
            },
        ],
    }
    out = await agent.post_validate(state, final, {})
    rows = out["impacted_customers"]
    assert rows[0]["impact_severity"] == "high"
    assert rows[1]["impact_severity"] == "high"


@pytest.mark.fast
async def test_customer_ops_a9_loss_threshold() -> None:
    agent = CustomerOpsAgent()
    state = AgentState(agent_name="customer_ops")
    final = {
        "impacted_customers": [
            {
                "sensitivity_profile": {"loss_warn_pct": 0.1, "loss_critical_pct": 1.0},
                "projected_loss_pct": 0.5,
            },
        ],
    }
    out = await agent.post_validate(state, final, {})
    assert out["impacted_customers"][0]["impact_severity"] == "medium"


@pytest.mark.fast
async def test_customer_ops_d11_normalises_renegotiation_to_list() -> None:
    agent = CustomerOpsAgent()
    state = AgentState(agent_name="customer_ops")
    # LLM omitted the key entirely.
    out = await agent.post_validate(state, {"impacted_customers": []}, {})
    assert out["sla_renegotiation_proposals"] == []
    # LLM emitted null.
    out = await agent.post_validate(
        state, {"sla_renegotiation_proposals": None}, {},
    )
    assert out["sla_renegotiation_proposals"] == []


@pytest.mark.fast
def test_derive_severity_falls_back_to_low_when_no_metrics() -> None:
    assert _derive_severity({}) == "low"
    assert _derive_severity({"sensitivity_profile": {}}) == "low"


# ---- end-to-end BaseLLMAgent run ------------------------------------


class _FakeLLM:
    """Replays a scripted sequence of `LLMResponse` objects."""

    def __init__(self, responses: list[dict[str, Any]]) -> None:
        self._queue = list(responses)
        self.calls: list[dict[str, Any]] = []

    async def complete(self, **kwargs: Any) -> LLMResponse:
        self.calls.append(kwargs)
        parsed = self._queue.pop(0)
        return LLMResponse(
            content=json.dumps(parsed),
            prompt_tokens=10,
            completion_tokens=5,
            model="fake",
            parsed=parsed,
            finish_reason="stop",
        )


@pytest.mark.fast
async def test_base_agent_end_to_end_with_fake_llm(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    writer = AuditWriter(db_path=tmp_path / "audit.db")

    import src.agents.llm.loop as _loop_module
    monkeypatch.setattr(_loop_module, "get_writer", lambda: writer)
    import src.agents._base_agent as _base
    monkeypatch.setattr(_base, "get_writer", lambda: writer)
    import src.agents.orchestrator.dispatcher as _disp
    monkeypatch.setattr(_disp, "get_writer", lambda: writer)

    fake = _FakeLLM([
        {
            "tool_calls": [],
            "final_output": {
                "markdown_response": (
                    "## Key Observations\nfound a fault\n\n"
                    "## Recommendations\nupgrade x\n\n## Final Verdict\nresolved"
                ),
                "confidence": "HIGH",
                "diagnosis": "fault X on edge-par",
            },
        }
    ])
    monkeypatch.setattr(
        "src.agents.llm.loop.get_client", lambda: fake,
    )

    agent = TroubleshootingAgent()
    event = BusEvent(
        topic="situation.promoted",
        payload={
            "situation_id": "sit-1",
            "scope_devices": ["edge-par"],
        },
    )
    result = await dispatch(agent, event)
    assert result.status is AgentResultStatus.OK
    assert result.confidence == "HIGH"
    assert result.markdown_response and "Final Verdict" in result.markdown_response
    assert result.summary["markdown_passes"] is True

    import sqlite3
    with sqlite3.connect(str(writer._db_path)) as conn:
        types = [
            r[0] for r in conn.execute(
                "SELECT event_type FROM audit_chain ORDER BY seq"
            ).fetchall()
        ]
    # AGENT_STARTED + LLM_CALL + DIAGNOSIS_EMITTED + DIAGNOSIS_VALIDATED + AGENT_COMPLETED
    for t in ("AGENT_STARTED", "LLM_CALL", "DIAGNOSIS_EMITTED",
              "DIAGNOSIS_VALIDATED", "AGENT_COMPLETED"):
        assert t in types, f"missing audit event {t}; got {types}"
