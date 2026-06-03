"""Iter 6.1 LLM client + tool loop + Markdown validator tests.

No real network calls — every test stubs `LLMClient.complete()` with a
fixture sequence so the tool loop can be exercised deterministically.
The audit chain is real (isolated SQLite).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from src.agents.audit.chain import AuditWriter
from src.agents.llm import (
    LLMResponse,
    MarkdownReport,
    TOOL_CALL_ENVELOPE_SCHEMA,
    ToolBinding,
    ToolLoopExhausted,
    UnknownToolError,
    build_tool_decl,
    tool_loop,
    validate_markdown,
)
from src.agents.orchestrator.agent_base import AgentState


# ---- schema -----------------------------------------------------------


@pytest.mark.fast
def test_envelope_schema_shape() -> None:
    """Envelope must require tool_calls + final_output keys."""
    assert TOOL_CALL_ENVELOPE_SCHEMA["required"] == ["tool_calls", "final_output"]
    assert TOOL_CALL_ENVELOPE_SCHEMA["additionalProperties"] is False


@pytest.mark.fast
def test_build_tool_decl_matches_openai_shape() -> None:
    decl = build_tool_decl(
        name="twin.get_neighbours",
        description="N-hop neighbours",
        parameters={"type": "object"},
    )
    assert decl["type"] == "function"
    assert decl["function"]["name"] == "twin.get_neighbours"


# ---- Markdown validator (D7) -----------------------------------------


@pytest.mark.fast
def test_markdown_strict_pass_minimum() -> None:
    md = "## Key Observations\nstuff\n\n## Final Verdict\nverdict"
    rep = validate_markdown(md)
    assert rep.passes_strict
    assert rep.has_final_verdict
    assert rep.has_key_findings


@pytest.mark.fast
def test_markdown_missing_final_verdict_fails_strict() -> None:
    md = "## Key Findings\nstuff\n"
    rep = validate_markdown(md)
    assert not rep.passes_strict
    assert any("Final Verdict" in i or "Conclusion" in i for i in rep.issues)


@pytest.mark.fast
def test_markdown_full_pass_with_drilldown_and_recs() -> None:
    md = (
        "## Path 1: Paris → London\nhops, capacity\n"
        "## Key Observations\nstuff\n"
        "## Recommendations\n- upgrade x\n"
        "## Final Verdict\ndone"
    )
    rep = validate_markdown(md)
    assert rep.passes_full


@pytest.mark.fast
def test_markdown_rejects_non_string() -> None:
    rep = validate_markdown(None)  # type: ignore[arg-type]
    assert isinstance(rep, MarkdownReport)
    assert "not a string" in rep.issues[0]


# ---- tool_loop --------------------------------------------------------


class _FakeLLM:
    """Replays a scripted sequence of `LLMResponse` objects."""

    def __init__(self, responses: list[dict[str, Any]]) -> None:
        # Each entry is the parsed envelope dict for one call.
        self._queue: list[dict[str, Any]] = list(responses)
        self.calls: list[dict[str, Any]] = []

    async def complete(self, **kwargs: Any) -> LLMResponse:
        self.calls.append(kwargs)
        if not self._queue:
            raise RuntimeError("_FakeLLM exhausted")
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
async def test_tool_loop_short_circuits_on_final_output(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    writer = AuditWriter(db_path=tmp_path / "audit.db")
    import src.agents.llm.loop as _loop_module
    monkeypatch.setattr(_loop_module, "get_writer", lambda: writer)

    fake = _FakeLLM([{"tool_calls": [], "final_output": {"answer": "hi"}}])
    state = AgentState(agent_name="t", scope_devices=["edge-par"])

    result = await tool_loop(
        state=state,
        system_prompt="sys",
        user_prompt="usr",
        tools={},
        llm=fake,  # type: ignore[arg-type]
    )
    assert result.final_output == {"answer": "hi"}
    assert result.rounds == 1
    assert result.tool_calls_made == 0


@pytest.mark.fast
async def test_tool_loop_runs_one_tool_then_finalises(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    writer = AuditWriter(db_path=tmp_path / "audit.db")
    import src.agents.llm.loop as _loop_module
    monkeypatch.setattr(_loop_module, "get_writer", lambda: writer)

    seen_kwargs: list[dict[str, Any]] = []

    async def fake_get_neighbours(
        hostname: str, *, scope_devices: list[str] | None = None,
    ) -> dict[str, Any]:
        seen_kwargs.append(
            {"hostname": hostname, "scope_devices": scope_devices}
        )
        return {"neighbours": ["edge-lon"]}

    binding = ToolBinding(
        name="twin.get_neighbours",
        impl=fake_get_neighbours,
        declaration=build_tool_decl(
            name="twin.get_neighbours",
            description="N-hop",
            parameters={"type": "object"},
        ),
    )
    fake = _FakeLLM(
        [
            {
                "tool_calls": [
                    {
                        "id": "c1",
                        "name": "twin.get_neighbours",
                        "arguments": {"hostname": "edge-par"},
                    }
                ],
                "final_output": None,
            },
            {"tool_calls": [], "final_output": {"summary": "ok"}},
        ]
    )
    state = AgentState(agent_name="t", scope_devices=["edge-par", "edge-lon"])

    result = await tool_loop(
        state=state,
        system_prompt="sys",
        user_prompt="usr",
        tools={"twin.get_neighbours": binding},
        llm=fake,  # type: ignore[arg-type]
    )
    assert result.final_output == {"summary": "ok"}
    assert result.rounds == 2
    assert result.tool_calls_made == 1
    # D5 fold-in: scope_devices auto-injected into the tool call.
    assert seen_kwargs[0]["scope_devices"] == ["edge-par", "edge-lon"]


@pytest.mark.fast
async def test_tool_loop_handles_tool_without_scope_kwarg(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    """A tool that doesn't accept scope_devices still gets called."""
    writer = AuditWriter(db_path=tmp_path / "audit.db")
    import src.agents.llm.loop as _loop_module
    monkeypatch.setattr(_loop_module, "get_writer", lambda: writer)

    async def plain_tool(x: int) -> dict[str, Any]:
        return {"x_doubled": x * 2}

    binding = ToolBinding(
        name="math.double",
        impl=plain_tool,
        declaration=build_tool_decl(
            name="math.double", description="double",
            parameters={"type": "object"},
        ),
    )
    fake = _FakeLLM(
        [
            {
                "tool_calls": [{"id": "c1", "name": "math.double", "arguments": {"x": 5}}],
                "final_output": None,
            },
            {"tool_calls": [], "final_output": {"final": True}},
        ]
    )
    state = AgentState(agent_name="t", scope_devices=["only-host"])
    result = await tool_loop(
        state=state,
        system_prompt="s", user_prompt="u",
        tools={"math.double": binding},
        llm=fake,  # type: ignore[arg-type]
    )
    assert result.final_output == {"final": True}


@pytest.mark.fast
async def test_tool_loop_raises_on_unknown_tool(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    writer = AuditWriter(db_path=tmp_path / "audit.db")
    import src.agents.llm.loop as _loop_module
    monkeypatch.setattr(_loop_module, "get_writer", lambda: writer)

    fake = _FakeLLM(
        [
            {
                "tool_calls": [{"id": "c", "name": "nonexistent", "arguments": {}}],
                "final_output": None,
            }
        ]
    )
    state = AgentState(agent_name="t")
    with pytest.raises(UnknownToolError, match="nonexistent"):
        await tool_loop(
            state=state, system_prompt="s", user_prompt="u",
            tools={}, llm=fake,  # type: ignore[arg-type]
        )


@pytest.mark.fast
async def test_tool_loop_exhausts_after_max_rounds(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    writer = AuditWriter(db_path=tmp_path / "audit.db")
    import src.agents.llm.loop as _loop_module
    monkeypatch.setattr(_loop_module, "get_writer", lambda: writer)

    async def echo_tool() -> dict[str, Any]:
        return {"k": "v"}

    binding = ToolBinding(
        name="echo", impl=echo_tool,
        declaration=build_tool_decl(
            name="echo", description="", parameters={"type": "object"},
        ),
    )
    # 5 responses all request a tool call, never finalise.
    fake = _FakeLLM(
        [
            {
                "tool_calls": [{"id": str(i), "name": "echo", "arguments": {}}],
                "final_output": None,
            }
            for i in range(5)
        ]
    )
    state = AgentState(agent_name="t")
    with pytest.raises(ToolLoopExhausted):
        await tool_loop(
            state=state, system_prompt="s", user_prompt="u",
            tools={"echo": binding}, llm=fake,  # type: ignore[arg-type]
            max_rounds=3,
        )


@pytest.mark.fast
async def test_tool_loop_audits_llm_call_and_tool_call(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    writer = AuditWriter(db_path=tmp_path / "audit.db")
    import src.agents.llm.loop as _loop_module
    monkeypatch.setattr(_loop_module, "get_writer", lambda: writer)

    async def t() -> dict[str, Any]:
        return {}

    binding = ToolBinding(
        name="t", impl=t,
        declaration=build_tool_decl(name="t", description="", parameters={}),
    )
    fake = _FakeLLM(
        [
            {
                "tool_calls": [{"id": "1", "name": "t", "arguments": {}}],
                "final_output": None,
            },
            {"tool_calls": [], "final_output": {"done": True}},
        ]
    )
    state = AgentState(agent_name="ta")
    await tool_loop(
        state=state, system_prompt="s", user_prompt="u",
        tools={"t": binding}, llm=fake,  # type: ignore[arg-type]
    )

    import sqlite3
    with sqlite3.connect(str(writer._db_path)) as conn:
        types = [
            r[0] for r in conn.execute(
                "SELECT event_type FROM audit_chain ORDER BY seq"
            ).fetchall()
        ]
    # Two LLM rounds + one tool-call round.
    assert types.count("LLM_CALL") == 2
    assert types.count("TOOL_CALL") == 1
