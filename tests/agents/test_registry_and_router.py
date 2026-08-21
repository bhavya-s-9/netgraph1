"""Agent registry discovery + NL router.

Updated 2026-08-10 for the 5-agent consolidation:
  - feasibility (absorbs sellable_bw + path + planning)
  - mitigation  (absorbs impact)
  - compare, generalist, postsales — unchanged.
"""

from __future__ import annotations

from src.agents.orchestrator.nl_router import route
from src.agents.registry import discover_agents


def test_discover_all_agents() -> None:
    registry = discover_agents()
    names = registry.names()
    expected = {"compare", "feasibility", "generalist", "mitigation", "postsales"}
    assert expected <= set(names)


def test_deleted_agents_not_discovered() -> None:
    """Sanity check — sellable_bw / path / impact / planning were folded into
    feasibility + mitigation on 2026-08-10 and their directories deleted."""
    registry = discover_agents()
    names = set(registry.names())
    assert not ({"sellable_bw", "path", "impact", "planning"} & names)


def test_each_spec_has_intent_keywords() -> None:
    registry = discover_agents()
    for spec in registry.all():
        assert spec.intent_keywords  # non-empty
        assert spec.description


def test_router_picks_feasibility_for_can_i_sell() -> None:
    registry = discover_agents()
    decision = route("Can I sell 200G from PAR to FRA?", registry)
    assert decision.needs_clarification is False
    assert decision.intents
    assert decision.intents[0].agent_name == "feasibility"


def test_router_picks_feasibility_for_sellable_bandwidth() -> None:
    """`sellable bandwidth` used to route to its own agent; now it's a
    Feasibility sub-question."""
    registry = discover_agents()
    decision = route("What's the sellable bandwidth from PAR to LON?", registry)
    assert decision.intents
    assert decision.intents[0].agent_name == "feasibility"


def test_router_picks_feasibility_for_paths() -> None:
    """`path` used to be its own agent; now a Feasibility sub-question."""
    registry = discover_agents()
    decision = route("Top 5 paths PAR to LON?", registry)
    assert decision.intents
    assert decision.intents[0].agent_name == "feasibility"


def test_router_picks_mitigation_for_outage() -> None:
    registry = discover_agents()
    decision = route("Propose mitigation for the link outage on L-99", registry)
    names = {i.agent_name for i in decision.intents}
    assert "mitigation" in names


def test_router_picks_feasibility_for_upgrade_roadmap() -> None:
    """`planning` used to be its own agent; now a Feasibility sub-question."""
    registry = discover_agents()
    decision = route("What upgrades should I plan in the next 12 months?", registry)
    assert decision.intents
    assert decision.intents[0].agent_name == "feasibility"


def test_router_picks_mitigation_for_impact() -> None:
    """`impact` used to be its own agent; now a Mitigation sub-question."""
    registry = discover_agents()
    decision = route("What breaks if PAR-LIS fiber cuts?", registry)
    names = {i.agent_name for i in decision.intents}
    assert "mitigation" in names


def test_router_clarifies_on_ambiguous_phrase() -> None:
    registry = discover_agents()
    decision = route("what about Frankfurt?", registry)
    assert decision.needs_clarification is True
    assert decision.clarification_question is not None


def test_router_no_clarification_when_workspace_scope() -> None:
    """`what about Frankfurt?` inside a workspace with customer scope routes
    on the workspace context, not the ambiguous prompt alone."""
    registry = discover_agents()
    decision = route("what about Frankfurt?", registry, scope={"customer": "Auralis"})
    assert decision.needs_clarification is False


def test_router_dominant_top1_no_fanout() -> None:
    """When one agent dominates the intent score, only top-1 is returned.
    This kills the 'feasibility answered twice + sellable_bw ran too' bug."""
    registry = discover_agents()
    decision = route(
        "Can I sell 40G LON→FRA critical_data, cust-001, avoid Telia?", registry,
    )
    assert len(decision.intents) == 1
    assert decision.intents[0].agent_name == "feasibility"
