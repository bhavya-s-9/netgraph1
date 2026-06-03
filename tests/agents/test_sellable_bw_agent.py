"""SellableBandwidthAgent (D3) end-to-end test.

Dispatches the agent with a fake LLM emitting a D7 shape that includes
both `## Final Verdict` and `### Sellable Bandwidth:` (per the schema's
markdown_response field description). Asserts the validator marks the
response as strict-passing.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from src.agents.audit.chain import AuditWriter
from src.agents.llm import LLMResponse
from src.agents.orchestrator import AgentResultStatus
from src.agents.orchestrator.bus import BusEvent
from src.agents.orchestrator.dispatcher import dispatch
from src.agents.sellable_bw import SellableBandwidthAgent

_MARKDOWN_RESPONSE = (
    "## Verdict at a Glance\n\n"
    "### Sellable Bandwidth: 10 Gbps\n"
    "- Binding constraint: shared bottleneck on PAR↔FRA.\n\n"
    "### Path 1 (primary)\n"
    "- edge-par/eth0 → edge-fra/eth0 — 10 Gbps available\n\n"
    "## Key Observations\n"
    "- Paths share bottleneck edge.\n\n"
    "## Recommendations\n"
    "- Sell up to 10 Gbps now.\n\n"
    "## Final Verdict\n"
    "10 Gbps is the honest answer."
)


class _ScriptedLLM:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._payload = payload
        self.calls: list[dict[str, Any]] = []

    async def complete(self, **kwargs: Any) -> LLMResponse:
        self.calls.append(kwargs)
        return LLMResponse(
            content=json.dumps(self._payload),
            prompt_tokens=10,
            completion_tokens=10,
            model="fake-explainable",
            parsed=self._payload,
            finish_reason="stop",
        )


@pytest.fixture
def writer(tmp_path: Path) -> AuditWriter:
    return AuditWriter(db_path=tmp_path / "audit.db")


@pytest.mark.fast
async def test_sellable_bw_agent_emits_markdown(
    monkeypatch: pytest.MonkeyPatch,
    writer: AuditWriter,
) -> None:
    payload = {
        "tool_calls": [],
        "final_output": {
            "src": "edge-par",
            "dst": "edge-fra",
            "redundancy": "full",
            "latency_max_ms": None,
            "service_class": None,
            "hostname_corrections": [],
            "max_sellable_gbps": 10.0,
            "binding_constraint": "primary_path_capacity",
            "bottleneck_leg": {"device": "edge-par", "interface": "eth0"},
            "paths_used": [
                {
                    "role": "primary",
                    "hops": [
                        {"device": "edge-par", "interface": "eth0"},
                        {"device": "edge-fra", "interface": "eth0"},
                    ],
                    "available_capacity_gbps": 10.0,
                    "latency_ms": 1.5,
                    "reliability_pct": 99.95,
                }
            ],
            "marginal_upgrade": None,
            "confidence": "HIGH",
            "markdown_response": _MARKDOWN_RESPONSE,
        },
    }
    fake_llm = _ScriptedLLM(payload)

    import src.agents.llm.loop as _loop_module
    monkeypatch.setattr(_loop_module, "get_writer", lambda: writer)
    import src.agents._base_agent as _base
    monkeypatch.setattr(_base, "get_writer", lambda: writer)
    import src.agents.orchestrator.dispatcher as _disp
    monkeypatch.setattr(_disp, "get_writer", lambda: writer)
    monkeypatch.setattr("src.agents.llm.loop.get_client", lambda: fake_llm)

    agent = SellableBandwidthAgent()
    event = BusEvent(
        topic="chat.sellable_bw",
        payload={
            "prompt": "can we sell 30 Gbps from PAR to FRA with redundancy?",
            "scope_devices": ["edge-par", "edge-fra"],
            "reasoning_mode": "explainable",
        },
    )
    result = await dispatch(agent, event)
    assert result.status is AgentResultStatus.OK
    assert result.markdown_response is not None
    assert "## Final Verdict" in result.markdown_response
    assert "### Sellable Bandwidth" in result.markdown_response
    assert result.summary["markdown_passes"] is True
    assert fake_llm.calls[0]["reasoning_mode"] == "explainable"


@pytest.mark.fast
async def test_sellable_bw_agent_subscription() -> None:
    agent = SellableBandwidthAgent()
    assert agent.name == "sellable_bandwidth"
    assert "chat.sellable_bw" in agent.topics
    assert agent.prompt_dir == "sellable_bandwidth"
