"""End-to-end tests per specialist agent — scripted StubLLM drives the loop.

Updated 2026-08-10 for the 5-agent consolidation. Tests now cover:
  - Feasibility (which absorbed sellable_bw + path + planning)
  - Mitigation  (which absorbed impact)
Compare, Generalist, Postsales have their own test files.
"""

from __future__ import annotations

import pytest

from src.agents._base.llm import FinalResponse, StubLLM, ToolCall
from src.agents.feasibility.agent import build_agent as build_feasibility
from src.agents.feasibility.customer_history import CreditRecord
from src.agents.feasibility.customer_history import store as credit_store
from src.agents.mitigation.agent import build_agent as build_mitigation
from src.agents.mitigation.lock_manager import manager as lock_mgr
from src.agents.mitigation.snow_store import seed_test_incident
from src.agents.mitigation.snow_store import store as snow_store_get
from src.solver.graph import topology


@pytest.fixture
def two_pe_devices() -> tuple[str, str]:
    view = topology()
    pe = [
        n for n, d in view.graph.nodes(data=True) if d.get("role") == "PE_VPN"
    ]
    if len(pe) < 2:
        pytest.skip("not enough PE_VPN devices")
    return pe[0], pe[1]


# ────────────────── Feasibility Agent (absorbs sellable_bw + path + planning) ─────


def test_feasibility_agent_registers_absorbed_tools() -> None:
    """Consolidation smoke — feasibility must expose the tools of all three
    former agents (sellable_bw, path, planning)."""
    agent = build_feasibility(StubLLM(script=[FinalResponse(markdown="x")]))
    tool_names = set(agent.tools.names())
    # Was on sellable_bw agent
    assert "solver.sellable_bw" in tool_names
    # Was on path agent
    assert "solver.paths" in tool_names
    # Was on planning agent
    assert "twin.upgrade_roadmap_scan" in tool_names
    assert "solver.upgrade_roadmap" in tool_names
    # Feasibility's own core
    assert "solver.feasibility" in tool_names
    assert "twin.schrems_check" in tool_names


def test_feasibility_path_only_answers_via_solver_paths(
    two_pe_devices: tuple[str, str],
) -> None:
    """A pure 'top paths' prompt used to route to the path agent; now
    feasibility handles it as a Job B."""
    src, dst = two_pe_devices
    llm = StubLLM(script=[
        ToolCall(name="solver.paths",
                 arguments={"src": src, "dst": dst, "k": 3}, tool_call_id="t1"),
        FinalResponse(markdown=f"Top paths from {src} to {dst}: ranked."),
    ])
    agent = build_feasibility(llm)
    resp = agent.run(f"Top paths from {src} to {dst}")
    assert resp.abstain is False
    assert resp.tool_call_log[0].tool == "solver.paths"


def test_feasibility_sellable_only_answers_via_solver_sellable_bw(
    two_pe_devices: tuple[str, str],
) -> None:
    """A pure 'how much can I sell' prompt used to route to sellable_bw
    agent; now feasibility handles it as a Job B."""
    src, dst = two_pe_devices
    llm = StubLLM(script=[
        ToolCall(
            name="solver.sellable_bw",
            arguments={"src": src, "dst": dst, "redundancy": "edge_disjoint"},
            tool_call_id="t1",
        ),
        FinalResponse(markdown="Per-class sellable: ..."),
    ])
    agent = build_feasibility(llm)
    resp = agent.run(f"how much can I sell {src} to {dst}?")
    assert resp.abstain is False
    assert resp.tool_call_log[0].tool == "solver.sellable_bw"


def test_feasibility_blocks_when_schrems_not_checked(
    two_pe_devices: tuple[str, str],
) -> None:
    """LLM CAN clarify without calling Schrems; the prompt says MUST-call-
    before-verdict but that gate is enforced by the response validator, not
    by static mandatory-tool status."""
    src, dst = two_pe_devices
    llm = StubLLM(script=[
        ToolCall(
            name="solver.feasibility",
            arguments={"src": src, "dst": dst, "demand_gbps": 10},
            tool_call_id="t1",
        ),
        FinalResponse(markdown="Which customer + cloud zone?"),
    ])
    agent = build_feasibility(llm)
    resp = agent.run("can I sell?")
    assert resp.abstain is False
    assert "cloud zone" in resp.markdown.lower() or "customer" in resp.markdown.lower()


def test_feasibility_customer_history_drives_srlg_recommendation(
    two_pe_devices: tuple[str, str],
) -> None:
    src, dst = two_pe_devices
    credit_store().reset()
    credit_store().record_credit(
        CreditRecord(
            customer_id="cust-001",
            corridor=f"{src}-{dst}",
            credits_eur=12000,
            incident_count=2,
            last_incident_iso="2026-04-01",
        )
    )
    llm = StubLLM(script=[
        ToolCall(
            name="twin.schrems_check",
            arguments={"customer_country": "FR", "cloud_zone_id": "eu_west_par"},
            tool_call_id="t0",
        ),
        ToolCall(
            name="customer_history",
            arguments={"customer_id": "cust-001", "corridor": f"{src}-{dst}"},
            tool_call_id="t1",
        ),
        FinalResponse(
            markdown=(
                "Past credits of 12000 EUR with 2 incidents — recommend "
                "SRLG-disjoint routing."
            ),
        ),
    ])
    agent = build_feasibility(llm)
    resp = agent.run("can I sell 10G to cust-001?")
    assert resp.abstain is False
    history_result = next(
        r for r in resp.tool_call_log if r.tool == "customer_history"
    ).result
    assert history_result["recommend_srlg_disjoint"] is True


# ────────────────── Mitigation Agent (absorbs impact) ──────────────────


def test_mitigation_agent_registers_absorbed_impact_tools() -> None:
    """Consolidation smoke — mitigation must expose the tools of the former
    impact agent (solver.impact + solver.impact_under_degradation +
    twin.services_on_path)."""
    agent = build_mitigation(StubLLM(script=[FinalResponse(markdown="x")]))
    tool_names = set(agent.tools.names())
    # Was on impact agent
    assert "solver.impact" in tool_names
    assert "solver.impact_under_degradation" in tool_names
    assert "twin.services_on_path" in tool_names
    # Mitigation's own guardrails
    assert "snow.check_incident" in tool_names
    assert "carrier.check_ticket" in tool_names
    assert "lock_manager.try_acquire" in tool_names
    # Shared cascade + history
    assert "twin.cascade_walk" in tool_names
    assert "twin.event_history_search" in tool_names


def test_mitigation_impact_hypothetical_uses_solver_impact(
    two_pe_devices: tuple[str, str],
) -> None:
    """Job B in the consolidated mitigation — 'what happens if X degrades?'"""
    src, dst = two_pe_devices
    llm = StubLLM(script=[
        ToolCall(
            name="solver.paths",
            arguments={"src": src, "dst": dst, "k": 3}, tool_call_id="t1",
        ),
        ToolCall(
            name="solver.impact",
            arguments={"service_class": "real_time", "latency_ms": 18},
            tool_call_id="t2",
        ),
        FinalResponse(markdown="Real-time customers see severity HIGH."),
    ])
    agent = build_mitigation(llm)
    resp = agent.run("what happens if PAR-FRA degrades")
    assert resp.abstain is False
    tools_called = [r.tool for r in resp.tool_call_log]
    assert "solver.impact" in tools_called


def test_mitigation_aborts_when_field_engineer_dispatched() -> None:
    snow_store_get().reset()
    lock_mgr().reset()
    seed_test_incident("INC-1", "L-PAR-LON", field_engineer_dispatched=True)
    llm = StubLLM(script=[
        ToolCall(
            name="snow.check_incident",
            arguments={"link_id": "L-PAR-LON"}, tool_call_id="t1",
        ),
        ToolCall(
            name="carrier.check_ticket",
            arguments={"link_id": "L-PAR-LON"}, tool_call_id="t2",
        ),
        ToolCall(
            name="lock_manager.try_acquire",
            arguments={"mitigation_id": "MIT-1", "link_ids": ["L-PAR-LON"]},
            tool_call_id="t3",
        ),
        FinalResponse(
            markdown="Field engineer on site (INC-1) — abstain.",
            abstain=True,
            abstain_reason="field_engineer_dispatched",
        ),
    ])
    agent = build_mitigation(llm)
    resp = agent.run("Mitigate the L-PAR-LON outage")
    assert resp.abstain is True
    snow_result = next(
        r for r in resp.tool_call_log if r.tool == "snow.check_incident"
    ).result
    assert snow_result["field_engineer_dispatched"] is True


def test_mitigation_lock_manager_rejects_overlap() -> None:
    snow_store_get().reset()
    lock_mgr().reset()
    lock_mgr().try_acquire("MIT-existing", frozenset({"L-1"}))
    llm = StubLLM(script=[
        ToolCall(
            name="snow.check_incident",
            arguments={"link_id": "L-1"}, tool_call_id="t1",
        ),
        ToolCall(
            name="carrier.check_ticket",
            arguments={"link_id": "L-1"}, tool_call_id="t2",
        ),
        ToolCall(
            name="lock_manager.try_acquire",
            arguments={"mitigation_id": "MIT-new", "link_ids": ["L-1"]},
            tool_call_id="t3",
        ),
        FinalResponse(
            markdown="Lock conflict — abstain.",
            abstain=True,
            abstain_reason="lock_conflict",
        ),
    ])
    agent = build_mitigation(llm)
    resp = agent.run("Mitigate L-1")
    assert resp.abstain is True
    lock_result = next(
        r for r in resp.tool_call_log if r.tool == "lock_manager.try_acquire"
    ).result
    assert lock_result["granted"] is False
    assert lock_result["conflict_with"] == "MIT-existing"


def test_mitigation_blast_radius_ranks_premium_customer_first() -> None:
    snow_store_get().reset()
    lock_mgr().reset()
    services = [
        {"service_id": "svc-bg-1", "customer_id": "ContentFlux",
         "tier": "background", "monthly_charge_eur": 100,
         "sla_availability_target": 0.99},
        {"service_id": "svc-pr-1", "customer_id": "Auralis",
         "tier": "premium", "monthly_charge_eur": 50000,
         "sla_availability_target": 0.9999},
    ]
    llm = StubLLM(script=[
        ToolCall(name="snow.check_incident",
                 arguments={"link_id": "L-7"}, tool_call_id="t1"),
        ToolCall(name="carrier.check_ticket",
                 arguments={"link_id": "L-7"}, tool_call_id="t2"),
        ToolCall(name="lock_manager.try_acquire",
                 arguments={"mitigation_id": "MIT-7", "link_ids": ["L-7"]},
                 tool_call_id="t3"),
        ToolCall(name="blast_radius", arguments={"services": services},
                 tool_call_id="t4"),
        FinalResponse(markdown=(
            "Auralis (premium, 50000 EUR MRC) tops blast_radius — "
            "ContentFlux background ranks last."
        )),
    ])
    agent = build_mitigation(llm)
    resp = agent.run("Mitigate L-7 outage")
    assert resp.abstain is False
    blast = next(r for r in resp.tool_call_log if r.tool == "blast_radius").result
    assert blast["top"][0]["customer_id"] == "Auralis"
