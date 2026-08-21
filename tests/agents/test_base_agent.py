"""BaseAgent runtime — tool loop, validator, abstain floor, time/tool caps."""

from __future__ import annotations

from typing import Any

from src.agents._base.agent import BaseAgent, collect_events
from src.agents._base.llm import FinalResponse, StubLLM, ToolCall
from src.agents._base.tools import Tool, ToolRegistry


def _stub_tool(name: str, result: dict[str, Any], mandatory: bool = False) -> Tool:
    return Tool(
        name=name,
        description=f"stub {name}",
        parameters_schema={"type": "object", "properties": {}},
        handler=lambda _args: result,
        mandatory=mandatory,
    )


def _agent_with(script, tools, **kwargs) -> BaseAgent:
    registry = ToolRegistry()
    for t in tools:
        registry.register(t)
    return BaseAgent(
        name=kwargs.pop("name", "test"),
        system_prompt="test",
        llm=StubLLM(script=list(script)),
        tools=registry,
        **kwargs,
    )


def test_simple_tool_then_final_returns_markdown() -> None:
    agent = _agent_with(
        script=[
            ToolCall(name="echo", arguments={}, tool_call_id="t1"),
            FinalResponse(markdown="Result is 42."),
        ],
        tools=[_stub_tool("echo", {"answer": 42})],
    )
    resp = agent.run("prompt")
    assert resp.markdown == "Result is 42."
    assert resp.abstain is False
    assert resp.validation is not None and resp.validation.ok is True
    assert len(resp.tool_call_log) == 1


def test_validator_rejects_unobserved_number_then_retry_succeeds() -> None:
    agent = _agent_with(
        script=[
            ToolCall(name="echo", arguments={}, tool_call_id="t1"),
            FinalResponse(markdown="The answer is 999."),  # not in tool result
            FinalResponse(markdown="The answer is 42."),
        ],
        tools=[_stub_tool("echo", {"answer": 42})],
    )
    resp = agent.run("prompt")
    assert resp.markdown == "The answer is 42."
    assert resp.validation is not None and resp.validation.ok is True


def test_validator_failure_after_retries_abstains() -> None:
    agent = _agent_with(
        script=[
            ToolCall(name="echo", arguments={}, tool_call_id="t1"),
            FinalResponse(markdown="The answer is 999."),
            FinalResponse(markdown="The answer is 888."),
        ],
        tools=[_stub_tool("echo", {"answer": 42})],
        max_validation_retries=1,
    )
    resp = agent.run("prompt")
    assert resp.abstain is True
    assert resp.abstain_reason == "validator_failed"


def test_tool_cap_exhausted_aborts() -> None:
    script = [ToolCall(name="echo", arguments={}, tool_call_id=f"t{i}") for i in range(20)]
    agent = _agent_with(
        script=script,
        tools=[_stub_tool("echo", {"v": 1})],
        tool_cap=3,
    )
    resp = agent.run("prompt")
    assert resp.abstain is True
    assert resp.abstain_reason == "tool_cap_exhausted"
    assert len(resp.tool_call_log) == 3


def test_abstain_below_floor_forces_retry() -> None:
    agent = _agent_with(
        script=[
            FinalResponse(markdown="", abstain=True, abstain_reason="dunno"),
            ToolCall(name="echo", arguments={}, tool_call_id="t1"),
            ToolCall(name="echo", arguments={}, tool_call_id="t2"),
            FinalResponse(markdown="OK."),
        ],
        tools=[_stub_tool("echo", {"x": 1})],
        abstain_floor=2,
    )
    resp = agent.run("prompt")
    assert resp.abstain is False
    assert len(resp.tool_call_log) == 2


def test_mandatory_tool_must_be_called_before_final() -> None:
    agent = _agent_with(
        script=[FinalResponse(markdown="Skipping the check.")],
        tools=[_stub_tool("must_call", {"ok": True}, mandatory=True)],
    )
    resp = agent.run("prompt")
    assert resp.abstain is True
    assert "mandatory_tools_not_called" in (resp.abstain_reason or "")


def test_mandatory_tool_called_then_final_succeeds() -> None:
    agent = _agent_with(
        script=[
            ToolCall(name="must_call", arguments={}, tool_call_id="t1"),
            FinalResponse(markdown="Verified."),
        ],
        tools=[_stub_tool("must_call", {"ok": True}, mandatory=True)],
    )
    resp = agent.run("prompt")
    assert resp.abstain is False
    assert resp.markdown == "Verified."


def test_streaming_events_emit_per_step() -> None:
    sink, events = collect_events()
    agent = _agent_with(
        script=[
            ToolCall(name="echo", arguments={"q": "x"}, tool_call_id="t1"),
            FinalResponse(markdown="Done."),
        ],
        tools=[_stub_tool("echo", {"answer": 42})],
    )
    agent.run("prompt", on_event=sink)
    kinds = [e.kind for e in events]
    assert "tool_call" in kinds
    assert "tool_result" in kinds
    assert kinds[-1] == "final"


def test_correction_loop_re_runs_with_context() -> None:
    """Operator says 'no — try Frankfurt instead'. The corrected run re-enters
    the loop with the original prompt + original answer + correction in context."""
    agent = _agent_with(
        script=[
            ToolCall(name="echo", arguments={}, tool_call_id="t1"),
            FinalResponse(markdown="Original answer 42."),
            ToolCall(name="echo", arguments={}, tool_call_id="t2"),
            FinalResponse(markdown="Corrected answer 42."),
        ],
        tools=[_stub_tool("echo", {"answer": 42})],
    )
    first = agent.run("first prompt")
    second = agent.step_with_correction(first, "use Frankfurt", "first prompt")
    assert first.markdown == "Original answer 42."
    assert second.markdown == "Corrected answer 42."


def test_proof_chain_collects_inner_proofs() -> None:
    """When a tool result carries a `proof` dict, the agent surfaces it on the
    response's `proof_chain` so the audit trail can verify."""
    inner_proof = {"function": "solve_x", "proof_hash": "deadbeef"}
    agent = _agent_with(
        script=[
            ToolCall(name="solver_call", arguments={}, tool_call_id="t1"),
            FinalResponse(markdown="Done."),
        ],
        tools=[_stub_tool("solver_call", {"answer": 7, "proof": inner_proof})],
    )
    resp = agent.run("prompt")
    assert resp.proof_chain == [inner_proof]


def test_response_to_dict_shape() -> None:
    agent = _agent_with(
        script=[FinalResponse(markdown="Hello.")],
        tools=[],
        tool_cap=1,
    )
    resp = agent.run("p")
    payload = resp.to_dict()
    assert payload["agent_name"] == "test"
    assert "response_id" in payload
    assert "duration_ms" in payload
    assert payload["validation"]["ok"] is True
