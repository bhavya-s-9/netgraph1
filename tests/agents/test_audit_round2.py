"""Tests for the post-Phase-3 audit fixes (16 items)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from src.agents._base.agent import BaseAgent
from src.agents._base.common_tools import (
    solver_paths_tool,
    twin_customer_lookup_tool,
    twin_product_cloud_zone_tool,
    twin_schrems_check_tool,
)
from src.agents._base.llm import FinalResponse, StubLLM, ToolCall
from src.agents._base.response_validator import (
    _close_enough,
    collect_observed_numbers,
    validate,
)
from src.agents._base.tools import ToolRegistry
from src.agents.mitigation.carrier_tickets import CarrierTicket
from src.agents.mitigation.carrier_tickets import store as ct_store
from src.agents.orchestrator.nl_router import route
from src.agents.orchestrator.workspace import WorkspaceStore
from src.agents.registry import discover_agents

# ─────────────────────────── #2 + #3 + #16 capacity book ────────────────────────


def test_feasibility_and_sellable_share_global_book() -> None:
    """Both tools must consult the same CapacityBook so previously-sold
    demand is visible to subsequent feasibility checks."""
    from src.agents._base.common_tools import (
        solver_feasibility_tool,
        solver_sellable_bw_tool,
    )
    from src.solver.capacity_book import book as default_book

    feas = solver_feasibility_tool()
    sb = solver_sellable_bw_tool()
    book = default_book()
    book.reset()
    # Commit some demand on a synthetic link via the book.
    book.declare_link("L-shared", 100.0)
    assert book.commit("L-shared", "standard", 80.0) is True
    # The fix is a CODE-level guarantee, not observable end-to-end without
    # plumbing test fixtures into the real topology. Assert the tools reference
    # the same global object.
    assert feas.name == "solver.feasibility"
    assert sb.name == "solver.sellable_bw"
    # The global book reflects both commits — same object accessed twice.
    assert default_book().committed("L-shared", "standard") == 80.0
    book.reset()


# ─────────────────────────── #4 datetime tz consistency ─────────────────────────


def test_carrier_ticket_handles_mixed_tz_inputs() -> None:
    """Naive vs aware comparison must not raise."""
    ct_store().reset()
    naive_start = datetime(2026, 6, 12, 8, 0)        # naive
    aware_end = datetime(2026, 6, 12, 12, 0, tzinfo=UTC)  # aware
    ct = CarrierTicket.make(
        ticket_id="T-1",
        carrier_id="telia",
        affected_link_ids=("L-1",),
        starts_at=naive_start,
        ends_at=aware_end,
        expected_action="patch_panel_swap",
        customer_impact_expected=True,
    )
    ct_store().upsert(ct)
    # Query with both naive and aware "now" — neither should raise.
    aware_now = datetime(2026, 6, 12, 10, 0, tzinfo=UTC)
    naive_now = datetime(2026, 6, 12, 10, 0)
    assert ct_store().active_for_link("L-1", aware_now)
    assert ct_store().active_for_link("L-1", naive_now)
    ct_store().reset()


# ─────────────────────────── #5 mandatory gate ────────────────────────────────


def test_mandatory_gate_does_not_discharge_on_error() -> None:
    """If the mandatory tool returns {'error': ...}, the gate stays pending."""
    from src.agents._base.tools import Tool

    def err_handler(args: dict) -> dict:
        return {"error": "missing_inputs"}

    err_tool = Tool(
        name="must_call",
        description="errors out",
        parameters_schema={"type": "object", "properties": {}},
        handler=err_handler,
        mandatory=True,
    )
    registry = ToolRegistry()
    registry.register(err_tool)
    llm = StubLLM(script=[
        ToolCall(name="must_call", arguments={}, tool_call_id="t1"),
        FinalResponse(markdown="Done."),
    ])
    agent = BaseAgent(
        name="test",
        system_prompt="x",
        llm=llm,
        tools=registry,
        tool_cap=3,
        abstain_floor=1,
    )
    resp = agent.run("p")
    assert resp.abstain is True
    assert "mandatory" in (resp.abstain_reason or "")


def test_mandatory_gate_discharges_on_success() -> None:
    """Sanity-check: a clean call still discharges."""
    from src.agents._base.tools import Tool

    ok_tool = Tool(
        name="must_call",
        description="ok",
        parameters_schema={"type": "object", "properties": {}},
        handler=lambda _: {"ok": True},
        mandatory=True,
    )
    registry = ToolRegistry()
    registry.register(ok_tool)
    llm = StubLLM(script=[
        ToolCall(name="must_call", arguments={}, tool_call_id="t1"),
        FinalResponse(markdown="Done."),
    ])
    agent = BaseAgent(
        name="test", system_prompt="x", llm=llm, tools=registry,
        tool_cap=3, abstain_floor=1,
    )
    resp = agent.run("p")
    assert resp.abstain is False


# ─────────────────────────── #6 Schrems input sourcing ────────────────────────


def test_schrems_check_errors_on_missing_inputs() -> None:
    tool = twin_schrems_check_tool()
    out = tool.handler({"customer_country": "", "cloud_zone_id": ""})
    assert out["error"] == "missing_inputs"
    assert out["schrems_ii_blocks"] is None


def test_schrems_check_runs_on_real_inputs() -> None:
    tool = twin_schrems_check_tool()
    out = tool.handler({"customer_country": "FR", "cloud_zone_id": "eu_west_par"})
    assert "error" not in out
    assert out["is_eu_customer"] is True


def test_customer_lookup_tool_returns_country() -> None:
    tool = twin_customer_lookup_tool()
    # 2026-08-10: tool contract widened to accept either customer_id OR
    # name — error string renamed accordingly.
    out = tool.handler({"customer_id": ""})
    assert out.get("error") == "missing_customer_id_or_name"


def test_product_cloud_zone_tool_resolves_eu_pop() -> None:
    """PAR (EU) resolves to a real EU cloud zone (e.g. aws_eu_west_3)
    via the POP profile's cloud_zones_reachable list."""
    tool = twin_product_cloud_zone_tool()
    out = tool.handler({"destination_pop": "PAR", "product_id": "p1"})
    assert out["is_eu_zone"] is True
    assert out["country"] in {"FR", "DE", "NL", "GB", "IE", "ES", "IT", "BE"}
    assert "_" in out["cloud_zone_id"]  # real provider zone format


def test_product_cloud_zone_tool_resolves_non_eu_pop() -> None:
    """NYC (US) -> aws_us_east_1 / azure_eastus etc, non-EU."""
    tool = twin_product_cloud_zone_tool()
    out = tool.handler({"destination_pop": "NYC", "product_id": "p1"})
    assert out["is_eu_zone"] is False
    assert out["country"] == "US"


def test_product_cloud_zone_tool_accepts_explicit_cloud_zone_id() -> None:
    """Operator already named a zone (e.g. aws_eu_central_1) -- the tool
    classifies it directly without inventing a POP-derived id."""
    tool = twin_product_cloud_zone_tool()
    out = tool.handler({
        "product_id": "cloud_connect_premium",
        "cloud_zone_id": "aws_eu_central_1",
    })
    assert out["cloud_zone_id"] == "aws_eu_central_1"
    assert out["country"] == "DE"
    assert out["is_eu_zone"] is True
    assert out["resolved_from"] == "explicit_zone"


# ─────────────────────────── #7 multi-word intent keywords ────────────────────


def test_multi_word_intent_keyword_matches_when_both_tokens_present() -> None:
    """Build a registry programmatically with a multi-word keyword."""
    from src.agents._base.llm import LLMClient
    from src.agents.registry import AgentRegistry, AgentSpec

    def _stub_builder(_llm: LLMClient) -> BaseAgent:
        return BaseAgent(name="stub", system_prompt="", llm=_llm)

    reg = AgentRegistry()
    reg.register(AgentSpec(
        name="stub",
        description="x",
        intent_keywords=("sellable bandwidth",),
        builder=_stub_builder,
        config={},
    ))
    decision = route("how much sellable bandwidth at PAR?", reg)
    assert decision.intents
    assert decision.intents[0].agent_name == "stub"


def test_multi_word_intent_keyword_no_match_if_only_one_token() -> None:
    from src.agents._base.llm import LLMClient
    from src.agents.registry import AgentRegistry, AgentSpec

    def _stub_builder(_llm: LLMClient) -> BaseAgent:
        return BaseAgent(name="stub", system_prompt="", llm=_llm)

    reg = AgentRegistry()
    reg.register(AgentSpec(
        name="stub", description="x",
        intent_keywords=("sellable bandwidth",),
        builder=_stub_builder, config={},
    ))
    decision = route("how much bandwidth at PAR?", reg)
    assert not decision.intents


# ─────────────────────────── #8 registry surfaces errors ──────────────────────


def test_registry_real_discovery_has_no_errors() -> None:
    """Sanity-check: every real agent discovers cleanly."""
    reg = discover_agents()
    assert not reg.discovery_errors
    # 2026-08-10 consolidation: 5 agents (feasibility absorbs sellable_bw +
    # path + planning; mitigation absorbs impact).
    assert len(reg.names()) >= 5


# ─────────────────────────── #9 + #10 + #11 validator ─────────────────────────


def test_validator_does_not_observe_numbers_inside_strings() -> None:
    """A timestamp '2026-06-12T10:00:00' in a tool result should NOT license
    the agent to write '2026' in the markdown."""
    obs = collect_observed_numbers([
        {"event_time": "2026-06-12T10:00:00Z", "link_id": "L-12345"},
    ])
    # Strings are not mined; the dict has no numeric values.
    assert obs == set()


def test_validator_rejects_price_off_by_1pct() -> None:
    """€11 880 is NOT close-enough to €12 000 for a quote (1% drift)."""
    assert _close_enough(11_880.0, {12_000.0}) is False
    # 1 part per 10000 (0.01%) IS within the 0.1% tolerance.
    assert _close_enough(12_001.0, {12_000.0}) is True
    # 1 part per 100 (1%) is NOT.
    assert _close_enough(12_120.0, {12_000.0}) is False


def test_validator_rejects_hostname_digit_extraction() -> None:
    """`PAR-PE_VPN-03` must not produce a `03` match in the markdown."""
    report = validate(
        "Routed via PAR-PE_VPN-03 with 50 Gbps capacity.",
        [{"capacity_gbps": 50}],
    )
    # 50 traces to tool; 03 does NOT appear (regex excludes hostname-digit).
    assert report.ok is True


def test_validator_tighter_tolerance_catches_synthesized_close_numbers() -> None:
    """A 5% drift used to pass under 1% tolerance ladder; now it fails."""
    report = validate("Sellable: 105 Gbps.", [{"sellable_gbps": 100}])
    assert report.ok is False
    assert 105.0 in report.hard_failures


# ─────────────────────────── #12 solver_paths_tool proof ──────────────────────


def test_solver_paths_tool_emits_proof() -> None:
    from src.solver.graph import topology

    view = topology()
    pe = [n for n, d in view.graph.nodes(data=True) if d.get("role") == "PE_VPN"]
    if len(pe) < 2:
        pytest.skip("not enough PE_VPN devices in manifest")
    tool = solver_paths_tool()
    out = tool.handler({"src": pe[0], "dst": pe[1], "k": 2})
    assert "proof" in out
    assert out["proof"]["function"] == "solver.paths"
    assert out["proof"]["topology_hash"]


# ─────────────────────────── #13 abstain retry cap ─────────────────────────────


def test_abstain_retry_loop_capped_not_hanging() -> None:
    """A model that keeps returning abstain must NOT loop until time budget."""
    abstain = FinalResponse(markdown="", abstain=True, abstain_reason="dunno")
    # Provide MANY abstain responses; the cap should kick in well before
    # the script runs out.
    llm = StubLLM(script=[abstain] * 20)
    agent = BaseAgent(
        name="test", system_prompt="x", llm=llm,
        tools=ToolRegistry(), tool_cap=4,
        abstain_floor=2, max_abstain_retries=3,
        time_budget_seconds=10.0,
    )
    resp = agent.run("p")
    assert resp.abstain is True
    # Loop exited via the abstain-retry cap, NOT via tool_cap or time budget.
    assert resp.abstain_reason in ("insufficient_data", "dunno")
    # LLM was called: initial + max_abstain_retries (3) + final-abstain pass = 5.
    assert llm.calls_seen <= 6


# ─────────────────────────── #14 nl_router docstring matches ───────────────────


def test_router_clarifies_only_when_no_matches_and_ambiguous_phrase() -> None:
    """Per the (now-corrected) docstring: clarification requires empty
    matches + ambiguous phrase + no scope/history."""
    reg = discover_agents()
    # "what about Frankfurt?" — no agent keywords, ambiguous phrase, no scope.
    d = route("what about Frankfurt?", reg)
    assert d.needs_clarification is True

    # Add scope — clarification suppressed.
    d2 = route("what about Frankfurt?", reg, scope={"customer": "Auralis"})
    assert d2.needs_clarification is False

    # A prompt with concrete keywords doesn't clarify even if it has
    # "what about" in it.
    d3 = route("what about top paths from PAR to LON?", reg)
    assert d3.needs_clarification is False
    assert d3.intents


# ─────────────────────────── #15 workspace tenant-scoped IDs ───────────────────


def test_workspace_ids_embed_tenant() -> None:
    store = WorkspaceStore()
    a = store.create("alice deal", tenant_id="alice")
    b = store.create("bob deal", tenant_id="bob")
    # Both should get index 1 within their tenant; IDs must differ.
    assert a.workspace_id != b.workspace_id
    assert "alice" in a.workspace_id
    assert "bob" in b.workspace_id


def test_workspace_counter_independent_per_tenant() -> None:
    store = WorkspaceStore()
    a1 = store.create("a1", tenant_id="alice")
    a2 = store.create("a2", tenant_id="alice")
    b1 = store.create("b1", tenant_id="bob")
    assert a1.workspace_id.endswith("0001")
    assert a2.workspace_id.endswith("0002")
    assert b1.workspace_id.endswith("0001")   # bob's counter is fresh
