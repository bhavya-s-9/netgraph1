"""D1 NL-intent router.

Classifies a free-text operator prompt into one of the NetoAI specialist
intents and dispatches to the matching agent. Foundational unlock for
Iter 12 — every chat-pane prompt routes through here.

Two layers, in this order:
1. LLM classifier (`src.agents.llm.client`) — uses a tiny system prompt
   to coerce the model into one of the six labels. Falls back to (2) on
   any failure.
2. Deterministic keyword matcher — covers the demo prompts even when
   the LLM proxy is unreachable; ensures the test acceptance bar
   (`tests/agents/test_nl_router.py::test_classifies_demo_prompts`)
   passes off-line.

Intents map to specialists per the Iter 12 brief:

    path        → PathAgent
    sellable_bw → SellableBandwidthAgent
    what_if     → PlanningAgent.what_if
    impact      → CustomerOpsAgent
    planning    → PlanningAgent
    narration   → PlanningAgent.narrate
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Literal

from src.agents.llm.client import LLMError, get_client
from src.common.logging import logger

Intent = Literal[
    "path", "sellable_bw", "what_if", "impact", "planning", "narration",
]

INTENT_TO_SPECIALIST: dict[Intent, str] = {
    "path": "PathAgent",
    "sellable_bw": "SellableBandwidthAgent",
    "what_if": "PlanningAgent.what_if",
    "impact": "CustomerOpsAgent",
    "planning": "PlanningAgent",
    "narration": "PlanningAgent.narrate",
}

CLASSIFY_SYSTEM_PROMPT = (
    "You are an intent classifier for a network operations chat. Read the "
    "operator's prompt and emit a JSON object with two keys: "
    "`intent` (one of: path, sellable_bw, what_if, impact, planning, "
    "narration) and `confidence` (HIGH | MEDIUM | LOW).\n\n"
    "Rules:\n"
    " - path: questions asking for top-N paths between two devices.\n"
    " - sellable_bw: questions about how much bandwidth can be sold / "
    "provisioned, including redundancy concerns.\n"
    " - what_if: hypothetical mutation analysis (link failure, degradation, "
    "rerouting) other than service provisioning.\n"
    " - impact: which customers / services are affected by a failure.\n"
    " - planning: open-ended upgrade or capacity planning prompts.\n"
    " - narration: explain / narrate an outage or scenario.\n\n"
    "Respond with ONLY the JSON object."
)


@dataclass(slots=True)
class RoutedIntent:
    """Classification outcome.

    `intent` and `specialist` are stable contract fields. `source`
    distinguishes LLM-classified from keyword-fallback for observability;
    `reason` is human-readable for the audit row.
    """

    intent: Intent
    specialist: str
    confidence: Literal["HIGH", "MEDIUM", "LOW"]
    source: Literal["llm", "keyword", "default"]
    reason: str


# ---- keyword fallback ---------------------------------------------------


def _normalise(prompt: str) -> str:
    return re.sub(r"\s+", " ", prompt.strip().lower())


_KEYWORD_RULES: list[tuple[Intent, re.Pattern[str], str]] = [
    # Order matters — first match wins.
    (
        "narration",
        re.compile(r"\b(narrate|explain (?:the )?(impact|outage)|summari[sz]e .*outage)\b"),
        "narration verb present",
    ),
    (
        "sellable_bw",
        re.compile(r"\b(sell|sellable|provision\s+\d+\s*gb)\b"),
        "sellable / provisioning verb",
    ),
    (
        "path",
        re.compile(r"\b(top\s+\d+\s+paths?|best\s+paths?|paths?\s+from)\b"),
        "top-N paths phrase",
    ),
    (
        "what_if",
        re.compile(r"\b(what(?:[- ])?if|degrade|degradation|if we (fail|lose))\b"),
        "what-if / degradation verb",
    ),
    (
        "impact",
        re.compile(r"\b(impact|impacted|affected|which customers|blast radius)\b"),
        "impact / customers phrase",
    ),
    (
        "planning",
        re.compile(r"\b(plan|upgrade roadmap|capacity plan|roadmap)\b"),
        "planning / roadmap phrase",
    ),
]


def _keyword_match(prompt: str) -> tuple[Intent, str] | None:
    norm = _normalise(prompt)
    for intent, pattern, reason in _KEYWORD_RULES:
        if pattern.search(norm):
            return intent, reason
    return None


# ---- LLM classifier -----------------------------------------------------


_VALID_INTENTS: frozenset[Intent] = frozenset(INTENT_TO_SPECIALIST.keys())  # type: ignore[arg-type]


async def _classify_with_llm(prompt: str) -> RoutedIntent | None:
    """Call the LLM proxy to classify the prompt. Returns None on any failure."""
    llm = get_client()
    try:
        resp = await llm.complete(
            messages=[
                {"role": "system", "content": CLASSIFY_SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
            response_format="json",
            reasoning_mode="concise",
            temperature=0.0,
        )
    except Exception as exc:
        logger.bind(process="agents").info(
            "nl_router LLM classify failed — falling back to keywords",
            error=str(exc),
        )
        return None
    parsed = resp.parsed or {}
    intent_raw = parsed.get("intent")
    conf_raw = str(parsed.get("confidence") or "MEDIUM").upper()
    if intent_raw not in _VALID_INTENTS:
        return None
    if conf_raw not in {"HIGH", "MEDIUM", "LOW"}:
        conf_raw = "MEDIUM"
    intent: Intent = intent_raw  # type: ignore[assignment]
    return RoutedIntent(
        intent=intent,
        specialist=INTENT_TO_SPECIALIST[intent],
        confidence=conf_raw,  # type: ignore[arg-type]
        source="llm",
        reason="llm classifier",
    )


# ---- public surface -----------------------------------------------------


async def classify_intent(
    prompt: str,
    scope_devices: list[str] | None = None,
    *,
    use_llm: bool = True,
) -> RoutedIntent:
    """Classify `prompt` → `(intent, confidence, specialist)`.

    `scope_devices` is unused at classification time — but accepted for
    forward-compat because future versions may rank intents differently
    when a scope is locked (e.g. weighting `impact` when many customer
    devices are in scope).

    When `use_llm=False` the keyword path is taken exclusively. Tests
    that don't want to mock the LLM client pass `use_llm=False`.
    """
    del scope_devices  # reserved (D5 fold-in for ranking; not used in v1)

    if use_llm:
        verdict = await _classify_with_llm(prompt)
        if verdict is not None:
            return verdict

    match = _keyword_match(prompt)
    if match is not None:
        intent, reason = match
        return RoutedIntent(
            intent=intent,
            specialist=INTENT_TO_SPECIALIST[intent],
            confidence="MEDIUM",
            source="keyword",
            reason=reason,
        )

    # Last-resort default: send open-ended prompts to PlanningAgent.
    return RoutedIntent(
        intent="planning",
        specialist=INTENT_TO_SPECIALIST["planning"],
        confidence="LOW",
        source="default",
        reason="no keyword match — default to planning",
    )


__all__ = [
    "CLASSIFY_SYSTEM_PROMPT",
    "INTENT_TO_SPECIALIST",
    "Intent",
    "RoutedIntent",
    "classify_intent",
]


# Quick self-test — useful for smoke runs.
if __name__ == "__main__":  # pragma: no cover
    import asyncio

    prompts = [
        "Top 5 paths from edge-par to edge-fra",
        "Can we sell 30 Gbps from PAR to FRA with redundancy?",
        "What if we degrade the PAR-LON link by 50%?",
        "Which customers are impacted if AMS-P-01 fails?",
        "Plan the upgrade for the EU backbone",
        "Narrate the impact of yesterday's outage",
    ]
    for p in prompts:
        out = asyncio.run(classify_intent(p, use_llm=False))
        print(f"{p!r:60s} → {out.intent:12s} ({out.source}, {out.reason})")
