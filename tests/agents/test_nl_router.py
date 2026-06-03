"""D1 NL-intent router acceptance + unit tests.

Per the Iter 12 brief:
    tests/agents/test_nl_router.py::test_classifies_demo_prompts
Feeds 6 NetoAI demo prompts; each must route to the listed specialist.

The LLM classifier path is bypassed (use_llm=False) so the keyword
fallback covers the test surface deterministically without needing a
LiteLLM proxy.
"""

from __future__ import annotations

import pytest

from src.agents.orchestrator.nl_router import (
    INTENT_TO_SPECIALIST,
    Intent,
    RoutedIntent,
    classify_intent,
)

DEMO_PROMPTS: list[tuple[str, Intent, str]] = [
    (
        "Top 5 paths from edge-par to edge-fra",
        "path", "PathAgent",
    ),
    (
        "Can we sell 30 Gbps from PAR to FRA with redundancy?",
        "sellable_bw", "SellableBandwidthAgent",
    ),
    (
        "What if we degrade the PAR-LON link by 50%?",
        "what_if", "PlanningAgent.what_if",
    ),
    (
        "Which customers are impacted if AMS-P-01 fails?",
        "impact", "CustomerOpsAgent",
    ),
    (
        "Plan the upgrade for the EU backbone",
        "planning", "PlanningAgent",
    ),
    (
        "Narrate the impact of yesterday's outage",
        "narration", "PlanningAgent.narrate",
    ),
]


@pytest.mark.fast
@pytest.mark.parametrize("prompt,expected_intent,expected_specialist", DEMO_PROMPTS)
async def test_classifies_demo_prompts(
    prompt: str,
    expected_intent: Intent,
    expected_specialist: str,
) -> None:
    """The acceptance bar from the Iter 12 brief."""
    routed = await classify_intent(prompt, use_llm=False)
    assert isinstance(routed, RoutedIntent)
    assert routed.intent == expected_intent, (
        f"prompt {prompt!r} → got {routed.intent} ({routed.reason}); "
        f"expected {expected_intent}"
    )
    assert routed.specialist == expected_specialist
    assert INTENT_TO_SPECIALIST[routed.intent] == routed.specialist


@pytest.mark.fast
async def test_falls_through_to_planning_for_unknown_prompt() -> None:
    routed = await classify_intent(
        "Tell me a joke about networking.", use_llm=False,
    )
    assert routed.intent == "planning"
    assert routed.source == "default"


@pytest.mark.fast
async def test_keyword_matches_log_a_reason() -> None:
    routed = await classify_intent(
        "Top 5 paths from A to B", use_llm=False,
    )
    assert routed.source == "keyword"
    assert routed.reason  # human-readable, for audit / observability


@pytest.mark.fast
async def test_returns_default_confidence_strings() -> None:
    routed = await classify_intent(
        "Plan the upgrade roadmap for Asia", use_llm=False,
    )
    assert routed.confidence in {"HIGH", "MEDIUM", "LOW"}
