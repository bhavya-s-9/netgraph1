"""Cross-phase audit-round-1 regression tests."""

from __future__ import annotations

from src.agents._base.agent import BaseAgent
from src.agents._base.llm import FinalResponse, StubLLM, ToolCall
from src.agents._base.tools import Tool, ToolRegistry
from src.agents.mitigation.lock_manager import manager as lock_mgr

# ───────────────────────────── #3.3 dynamic mandatory ───────────────────────


def test_arms_mandatory_blocks_final_until_armed_tool_called() -> None:
    """Audit 3.3 — a tool that returns `arms_mandatory: [...]` makes the
    listed tools mandatory; finaling without calling them abstains."""
    armed_calls: list[str] = []

    def arming_handler(_args):
        return {"granted": True, "arms_mandatory": ["committed.tool"]}

    def committed_handler(_args):
        armed_calls.append("committed.tool")
        return {"ok": True}

    tools = ToolRegistry()
    tools.register(Tool(
        name="arming.tool",
        description="arms committed.tool as mandatory on success",
        parameters_schema={"type": "object", "properties": {}, "required": []},
        handler=arming_handler,
    ))
    tools.register(Tool(
        name="committed.tool",
        description="must be called once arming.tool fired",
        parameters_schema={"type": "object", "properties": {}, "required": []},
        handler=committed_handler,
    ))

    # Script: call arming.tool, then immediately final → must abstain.
    llm = StubLLM(script=[
        ToolCall(name="arming.tool", arguments={}, tool_call_id="t1"),
        FinalResponse(markdown="ok"),
    ])
    agent = BaseAgent(name="dyn-test", system_prompt="", llm=llm,
                      tools=tools, tool_cap=5, abstain_floor=0,
                      max_abstain_retries=0)
    resp = agent.run("hi")
    assert resp.abstain is True
    assert "committed.tool" in (resp.abstain_reason or "")


def test_arms_mandatory_discharged_when_armed_tool_called() -> None:
    """Same setup, but the agent calls committed.tool after arming —
    finals successfully."""

    def arming_handler(_args):
        return {"granted": True, "arms_mandatory": ["committed.tool"]}

    def committed_handler(_args):
        return {"ok": True}

    tools = ToolRegistry()
    tools.register(Tool(
        name="arming.tool", description="x",
        parameters_schema={"type": "object", "properties": {}, "required": []},
        handler=arming_handler,
    ))
    tools.register(Tool(
        name="committed.tool", description="x",
        parameters_schema={"type": "object", "properties": {}, "required": []},
        handler=committed_handler,
    ))
    llm = StubLLM(script=[
        ToolCall(name="arming.tool", arguments={}, tool_call_id="t1"),
        ToolCall(name="committed.tool", arguments={}, tool_call_id="t2"),
        FinalResponse(markdown="ok"),
    ])
    agent = BaseAgent(name="dyn-test", system_prompt="", llm=llm,
                      tools=tools, tool_cap=5, abstain_floor=0,
                      max_abstain_retries=0)
    resp = agent.run("hi")
    assert resp.abstain is False


def test_arms_mandatory_not_set_when_tool_failed() -> None:
    """Failed arming tool MUST NOT arm anything — otherwise a failed
    lock-acquire would still demand emit-intent."""

    def arming_handler(_args):
        return {"granted": False, "arms_mandatory": ["committed.tool"],
                "error": "denied"}  # error key short-circuits mandatory discharge

    def committed_handler(_args):
        return {"ok": True}

    tools = ToolRegistry()
    tools.register(Tool(
        name="arming.tool", description="x",
        parameters_schema={"type": "object", "properties": {}, "required": []},
        handler=arming_handler,
    ))
    tools.register(Tool(
        name="committed.tool", description="x",
        parameters_schema={"type": "object", "properties": {}, "required": []},
        handler=committed_handler,
    ))
    llm = StubLLM(script=[
        ToolCall(name="arming.tool", arguments={}, tool_call_id="t1"),
        FinalResponse(markdown="ok"),
    ])
    agent = BaseAgent(name="dyn-test", system_prompt="", llm=llm,
                      tools=tools, tool_cap=5, abstain_floor=0,
                      max_abstain_retries=0)
    resp = agent.run("hi")
    # Tool failed, so no arming → final allowed.
    assert resp.abstain is False


# ───────────────────────────── #3.4 NL router lowercase tag ─────────────────


def test_nl_router_detects_lowercase_trailing_tag() -> None:
    """Audit 3.4 — `...and srlg?` (lowercase) must also fire the
    ambiguous-trailing-tag trigger."""
    from src.agents.orchestrator.nl_router import _AMBIGUOUS_TRIGGERS
    matches = [
        pat.search("what about reliability and srlg?")
        for pat in _AMBIGUOUS_TRIGGERS
    ]
    assert any(m is not None for m in matches)


# ───────────────────────────── #4.3 lock manager prune ──────────────────────


def test_lock_manager_prune_drops_expired_holders() -> None:
    from src.agents.mitigation.lock_manager import LockManager
    mgr = LockManager(ttl_seconds=0.05)
    mgr.try_acquire("CHG-A", frozenset({"L-1"}))
    mgr.try_acquire("CHG-B", frozenset({"L-2"}))
    import time as _t
    _t.sleep(0.2)
    dropped = mgr.prune()
    assert dropped == 2
    # And the holders list is empty.
    assert mgr.active() == []


# ───────────────────────────── #2.3 + #2.4 k_shortest fail-closed ───────────


def test_path_is_invalid_when_segments_missing() -> None:
    from src.solver.kshortest import Path
    # Path with 3 nodes but only 1 segment → not walkable.
    p = Path(nodes=("A", "B", "C"), segments=())
    assert p.is_valid is False
    # bottleneck for an empty path is +inf (caller knows the path is
    # invalid and ignores the value), NOT 0.0 (which would have flagged
    # real-capacity paths as infeasible).
    assert p.bottleneck_gbps == float("inf")


def test_materialise_returns_empty_segments_for_filtered_hop() -> None:
    """If `link_roles` filter drops every parallel edge of a hop, the
    materialised Path is marked invalid via empty segments."""
    import networkx as nx

    from src.solver.kshortest import _materialise_path

    g: nx.MultiGraph = nx.MultiGraph()
    g.add_node("A")
    g.add_node("B")
    # Add a control-plane-only edge — data_plane link_roles will drop it.
    g.add_edge("A", "B", link_id="L-1", link_role="ibgp_rr",
               capacity_gbps=100.0, latency_ms=1.0, isis_metric=10)
    p = _materialise_path(g, ["A", "B"], "isis_metric")
    assert p.is_valid is False


# ───────────────────────────── #0.1 bootstrap hard_reset ────────────────────


def test_bootstrap_main_accepts_hard_reset_kwarg() -> None:
    """Audit 0.1 — bootstrap's CLI uses hard_reset=True; the library
    default is False (additive)."""
    import inspect

    from src.sim import bootstrap
    sig = inspect.signature(bootstrap.main)
    assert "hard_reset" in sig.parameters
    assert sig.parameters["hard_reset"].default is False


def test_lock_manager_module_import_smoke() -> None:
    """Sanity — keep the lock_mgr import warm for the regression suite."""
    assert lock_mgr is not None
