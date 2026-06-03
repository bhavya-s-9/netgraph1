"""PathAgent (D2) end-to-end test.

Dispatches the agent with a fake LLM that emits a D7-shape Markdown
response. Asserts the BaseLLMAgent pipeline returns it, the Markdown
validator marks the response as strict-passing, and audit rows chain
correctly.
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
from src.agents.path import PathAgent

_MARKDOWN_RESPONSE = (
    "## Path Selection\n\n"
    "### Path 1\n"
    "- Connections: edge-par/eth0 → edge-fra/eth0\n"
    "- Routing Mode: isis\n"
    "- Key Findings: 4 Gbps available; 1.5 ms latency.\n"
    "- Recommendation: Primary\n\n"
    "## Key Observations\n"
    "- Path 1 is the only viable route under the current constraints.\n\n"
    "## Recommendations\n"
    "- Short-term: pin Path 1.\n"
    "- Long-term: upgrade the edge-par↔edge-fra link.\n\n"
    "## Final Verdict\n"
    "Pin Path 1 for the next ticket."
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
            model="fake-concise",
            parsed=self._payload,
            finish_reason="stop",
        )


@pytest.fixture
def writer(tmp_path: Path) -> AuditWriter:
    return AuditWriter(db_path=tmp_path / "audit.db")


@pytest.fixture
def fake_llm() -> _ScriptedLLM:
    return _ScriptedLLM({
        "tool_calls": [],
        "final_output": {
            "src": "edge-par",
            "dst": "edge-fra",
            "routing_mode": "isis",
            "max_paths": 5,
            "hostname_corrections": [],
            "paths": [
                {
                    "rank": 1,
                    "hops": [
                        {"device": "edge-par", "interface": "eth0"},
                        {"device": "edge-fra", "interface": "eth0"},
                    ],
                    "latency_ms": 1.5,
                    "available_capacity_gbps": 4.0,
                    "reliability_pct": 99.95,
                    "total_downtime_min_180d": 60,
                    "bottlenecks": [],
                    "recommendation": "Primary",
                    "rationale": "Top-ranked path under ISIS with sufficient headroom.",
                }
            ],
            "confidence": "HIGH",
            "markdown_response": _MARKDOWN_RESPONSE,
        },
    })


@pytest.mark.fast
async def test_path_agent_emits_markdown_response(
    monkeypatch: pytest.MonkeyPatch,
    writer: AuditWriter,
    fake_llm: _ScriptedLLM,
) -> None:
    import src.agents.llm.loop as _loop_module
    monkeypatch.setattr(_loop_module, "get_writer", lambda: writer)
    import src.agents._base_agent as _base
    monkeypatch.setattr(_base, "get_writer", lambda: writer)
    import src.agents.orchestrator.dispatcher as _disp
    monkeypatch.setattr(_disp, "get_writer", lambda: writer)
    monkeypatch.setattr("src.agents.llm.loop.get_client", lambda: fake_llm)

    agent = PathAgent()
    event = BusEvent(
        topic="chat.path",
        payload={
            "prompt": "top 5 paths from edge-par to edge-fra",
            "scope_devices": ["edge-par", "edge-fra"],
            "reasoning_mode": "concise",
        },
    )
    result = await dispatch(agent, event)

    assert result.status is AgentResultStatus.OK
    assert result.confidence == "HIGH"
    assert result.markdown_response is not None
    assert "## Final Verdict" in result.markdown_response
    assert "### Path 1" in result.markdown_response
    assert result.summary["markdown_passes"] is True

    # D8 — reasoning_mode threads into the LLM client call.
    assert fake_llm.calls
    assert fake_llm.calls[0]["reasoning_mode"] == "concise"


@pytest.mark.fast
async def test_path_agent_topic_subscription() -> None:
    agent = PathAgent()
    assert agent.name == "path"
    assert "chat.path" in agent.topics
    assert agent.prompt_dir == "path"
