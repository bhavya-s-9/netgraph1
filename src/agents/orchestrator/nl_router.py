"""NL intent router.

Classifies a user prompt to one or more agents. Keyword-scoring fallback
when no LLM is configured (the v2 default for tests).

Behaviour (rewritten 2026-08-10 for the 5-agent consolidation):
  - **Dominant top-1 wins.** If the highest-scoring agent scores >= 2x the
    second highest, only top-1 is returned. Kills the fanout bug where
    "Can I sell 40G ..." fired feasibility twice + sellable_bw once.
  - **Deduplicate identical intents** so no agent runs more than once per
    prompt.
  - Multi-intent fan-out (top-3) only when scores are close (within the
    dominance band).
  - Clarification fires when the prompt is empty of any matched intent AND
    contains an ambiguous phrase ("what about X?", "also", "then") AND no
    scope or workspace history disambiguates it.
  - Workspace scope inheritance is handled by the caller; the router
    accepts scope and folds it into the matched intent's context.

Audit #7: multi-word intent_keywords tokenise on whitespace, so a keyword
like `"sellable bandwidth"` matches a prompt containing both tokens in any
order (not just adjacent).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from src.agents.registry import AgentRegistry


@dataclass(frozen=True, slots=True)
class IntentMatch:
    agent_name: str
    score: int
    matched_keywords: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class RoutingDecision:
    intents: tuple[IntentMatch, ...]
    needs_clarification: bool
    clarification_question: str | None = None
    scope: dict[str, Any] = field(default_factory=dict)


_WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9_-]*")


def _tokens(s: str) -> set[str]:
    return {m.lower() for m in _WORD_RE.findall(s)}


_AMBIGUOUS_TRIGGERS = (
    re.compile(r"\bwhat about\b", re.IGNORECASE),
    # Audit 3.4: regex was uppercase-only — "...and srlg?" failed to
    # match the trailing-tag pattern. Now case-insensitive with a
    # broader character class so lowercase tags ("srlg", "frr") and
    # mixed-case ("SrLg") all trigger the ambiguity prompt.
    re.compile(r"\band ([A-Za-z][A-Za-z0-9_-]+)\??\s*$", re.IGNORECASE),
    re.compile(r"^\s*(?:also|then)\b", re.IGNORECASE),
)


def route(
    prompt: str,
    registry: AgentRegistry,
    *,
    scope: dict[str, Any] | None = None,
    clarification_band: int = 1,
    workspace_history: list[dict[str, Any]] | None = None,
) -> RoutingDecision:
    """Score every agent's intent_keywords against the prompt; return the
    matches above threshold sorted by score."""
    prompt_tokens = _tokens(prompt)
    matches: list[IntentMatch] = []
    for spec in registry.all():
        kw_hits: list[str] = []
        for kw in spec.intent_keywords:
            # Audit #7: tokenise the keyword too so "sellable bandwidth" can
            # match a prompt containing both tokens. Multi-word keywords
            # require ALL tokens present (AND-match) — keeps precision.
            kw_tokens = {t for t in kw.lower().split() if t}
            if kw_tokens and kw_tokens <= prompt_tokens:
                kw_hits.append(kw)
        if not kw_hits:
            continue
        matches.append(
            IntentMatch(
                agent_name=spec.name,
                score=len(kw_hits),
                matched_keywords=tuple(kw_hits),
            )
        )
    # 2026-08-10 fix: Generalist USED TO be filtered out entirely — only used
    # as a no-match fallback. Result: "what are the current faults" matched
    # `outage`/`incident` in Mitigation's keywords and got routed there, but
    # Mitigation doesn't have twin.events.recent registered so it correctly
    # abstained "I don't have a tool for that." Only Generalist has the live
    # event tool. So: Generalist now competes for keyword scoring like any
    # specialist. It still acts as the deterministic fallback below when
    # nothing at all matches.
    generalist_spec = next((s for s in registry.all() if s.name == "generalist"), None)
    matches.sort(key=lambda m: (-m.score, m.agent_name))

    # 2026-08-10: LIVE-STATUS keywords collapse to Generalist. Words like
    # "faults / broken / firing / happening" are read-only questions about
    # what's happening right now — only Generalist has twin.events.recent
    # registered. Kills the "faults question routed to Mitigation which then
    # abstains 'I have no tool for that'" bug.
    LIVE_STATUS_TOKENS = {
        "fault", "faults", "broken", "broke", "firing", "active",
        "happening", "wrong", "problem", "problems", "issue", "issues",
        "alarms", "alarm", "events", "event",
    }
    has_live_status_hit = bool(prompt_tokens & LIVE_STATUS_TOKENS)
    if has_live_status_hit and generalist_spec is not None:
        matches = [IntentMatch(
            agent_name="generalist",
            score=99,
            matched_keywords=tuple(sorted(prompt_tokens & LIVE_STATUS_TOKENS)),
        )]

    # 2026-08-11: HYPOTHETICAL-IMPACT collapse to Mitigation (Job B).
    # "What if AMS drops for 8 hours" was routing to Generalist because
    # "what if" isn't in any specialist's keyword set. Generalist has the
    # what_if_pop_down tool AND the mitigation prompt with the money-first
    # skeleton is stricter than Generalist's free-form narrative — same
    # question, more deterministic answer.
    WHAT_IF_TOKENS = {
        "breaks", "drops", "cuts", "fails", "outage", "goes",
    }
    WHAT_IF_HINTS = {"what", "if"}
    mitigation_spec = next((s for s in registry.all() if s.name == "mitigation"), None)
    # Fire when the prompt has BOTH `what`/`if` AND a "goes down" verb —
    # keeps it from stealing "what alarms" (Generalist) or "if you sell"
    # (Feasibility).
    has_what_if = (
        bool(prompt_tokens & WHAT_IF_HINTS)
        and bool(prompt_tokens & WHAT_IF_TOKENS)
        and not has_live_status_hit
        and mitigation_spec is not None
    )
    if has_what_if:
        matches = [IntentMatch(
            agent_name="mitigation",
            score=99,
            matched_keywords=tuple(sorted(prompt_tokens & (WHAT_IF_HINTS | WHAT_IF_TOKENS))),
        )]

    # 2026-08-10: NETWORK-WIDE UPGRADE PLANNING collapses to Feasibility.
    # "Which links need upgrading (across the network)" was routing to Compare
    # (via `which`) → Feasibility now wins. But bare "upgrade" is also a
    # Postsales word ("upgrade svc-000042 to 20G" / "upgrade customer X"), so
    # we ONLY collapse when the prompt shows a NETWORK-SCOPE signal:
    # `roadmap`, `capex`, `over-utilised`, `network` / `across` / `network-wide`,
    # OR pure discovery words `which links` / `what upgrades`. Prompts with
    # a service_id or customer reference are left to Postsales.
    UPGRADE_TOKENS = {
        "upgrade", "upgrades", "upgrading", "upgraded",
        "roadmap", "capex", "over-utilised", "over-utilized", "overutilized",
    }
    NETWORK_SCOPE_TOKENS = {
        "network", "across", "networkwide", "network-wide",
        "roadmap", "capex", "planning",
        # Discovery scope: "which links need upgrading", "what upgrades to plan"
        "links", "corridors", "backbone",
    }
    # A service-id / customer-id / "svc-*" reference means this is a
    # per-service upgrade — leave it to Postsales.
    import re as _re
    per_service_hint = bool(_re.search(r"\b(svc-\S+|cust-\S+|service\s+\S+|customer\s+\S+)\b", prompt, _re.IGNORECASE))
    feasibility_spec = next((s for s in registry.all() if s.name == "feasibility"), None)
    has_upgrade_hit = bool(prompt_tokens & UPGRADE_TOKENS)
    has_network_scope = bool(prompt_tokens & NETWORK_SCOPE_TOKENS)
    if (
        has_upgrade_hit and has_network_scope and not per_service_hint
        and feasibility_spec is not None and not has_live_status_hit
    ):
        matches = [IntentMatch(
            agent_name="feasibility",
            score=99,
            matched_keywords=tuple(sorted(prompt_tokens & (UPGRADE_TOKENS | NETWORK_SCOPE_TOKENS))),
        )]

    # 2026-08-10 consolidation — dominant top-1 wins.
    # If the top agent scores >= 2x the runner-up, only top-1 comes back.
    # Kills the "feasibility + sellable_bw both fired" bug that produced
    # contradictory verdicts on the same prompt.
    if len(matches) >= 2 and matches[0].score >= 2 * matches[1].score:
        matches = [matches[0]]
    elif len(matches) == 1:
        pass  # already dominant
    else:
        # Close race — keep top-3, drop the tail.
        matches = matches[:3]

    # Dedup by agent name (belt + braces — two intent_keywords rarely produce
    # duplicate IntentMatch entries, but if they did the orchestrator would
    # run the same agent twice).
    seen: set[str] = set()
    deduped: list[IntentMatch] = []
    for m in matches:
        if m.agent_name in seen:
            continue
        seen.add(m.agent_name)
        deduped.append(m)
    matches = deduped

    # Detect ambiguity — "what about Frankfurt?" with no scope or history.
    is_ambiguous_phrase = any(p.search(prompt) for p in _AMBIGUOUS_TRIGGERS)
    has_workspace_context = bool(scope) or bool(workspace_history)
    needs_clarification = is_ambiguous_phrase and not has_workspace_context and not matches

    clarification_question: str | None = None
    if needs_clarification:
        clarification_question = (
            "I need a bit more context -- are you asking about POP capacity, "
            "a specific customer, recent alarms, or something else?"
        )
    elif not matches and generalist_spec is not None:
        # No specialist keyword hit -- route to the Generalist (on-call NOC).
        # The Generalist has every read-only tool registered and can answer
        # multi-intent / free-form questions.
        matches = [IntentMatch(
            agent_name="generalist",
            score=1,
            matched_keywords=("<fallback>",),
        )]
    elif not matches and not has_workspace_context:
        # No agent matched AND no generalist registered (test-mode). Surface
        # the available agents so the operator knows the routes that exist.
        agent_lines = [
            f"- **{s.name}** -- {(s.description or '').splitlines()[0].strip()}"
            for s in registry.all()
        ]
        needs_clarification = True
        clarification_question = (
            "I couldn't tell which agent should handle that. Try one of:\n\n"
            + "\n".join(agent_lines)
            + "\n\nExamples: _\"feasibility PAR->FRA 100G\"_, "
              "_\"impact of svc-000007 outage\"_, "
              "_\"upgrade roadmap next 12 months\"_."
        )
    # Multi-intent fan-out is now bounded by the dominance check above; no
    # need to explicitly append the generalist for wide prompts.

    return RoutingDecision(
        intents=tuple(matches),
        needs_clarification=needs_clarification,
        clarification_question=clarification_question,
        scope=scope or {},
    )
