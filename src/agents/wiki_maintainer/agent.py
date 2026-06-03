"""Wiki Maintainer Agent (F5.7).

Topic: `situation.closed`. Timeout: 120 s.

Iter 7.6 wires the promotion gate + git commit + embedding refresh.

Flow per `docs_netgraph/07-wiki_spec.md` § Promotion algorithm:
  1. prefetch() — apply the F7.3 promotion gate on the closing Situation.
     If the gate fails, the LLM is still called but only to record the
     reason in `failures-log.md` (no commit).
  2. LLM run — produces the markdown for the situation page + linked
     pattern page (per `prompts/wiki_maintainer/v1.md`).
  3. post_validate() — if the gate passed, write the pages + commit +
     refresh embeddings + audit WIKI_PROMOTED / WIKI_COMMITTED.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from src.agents._base_agent import BaseLLMAgent
from src.agents.audit import AuditEvent, get_writer
from src.agents.audit.events import WIKI_COMMITTED, WIKI_PROMOTED
from src.agents.orchestrator.agent_base import AgentState
from src.agents.tools import RAG_TOOLS, TWIN_TOOLS, WIKI_TOOLS
from src.agents.wiki_maintainer.promotion import (
    PromotionDecision,
    evaluate_promotion_gate,
)
from src.agents.wiki_maintainer.writer import (
    commit_pages,
    refresh_embeddings,
    write_pages,
)
from src.common.logging import logger


def _slugify(text: str) -> str:
    out: list[str] = []
    for ch in text.lower():
        if ch.isalnum():
            out.append(ch)
        elif ch in (" ", "-", "_"):
            out.append("-")
    slug = "".join(out).strip("-")
    while "--" in slug:
        slug = slug.replace("--", "-")
    return slug[:80] or "untitled"


class WikiMaintainerAgent(BaseLLMAgent):
    name = "wiki_maintainer"
    # `tick.weekly` triggers the lint pass per 07-wiki_spec.md § Lint pass.
    topics = ("situation.closed", "tick.weekly")
    run_timeout_sec = 120
    escalate_on_error = False
    prompt_dir = "wiki_maintainer"
    reasoning_mode = "concise"

    tools = {**TWIN_TOOLS, **WIKI_TOOLS, **RAG_TOOLS}

    async def run(self, state: AgentState):  # type: ignore[override]
        """`tick.weekly` short-circuits the LLM and runs the deterministic
        lint pass; `situation.closed` falls through to the BaseLLMAgent
        flow + post_validate (promotion + commit)."""
        if state.trigger_topic == "tick.weekly":
            return await self._run_weekly_lint(state)
        return await super().run(state)

    async def _run_weekly_lint(self, state: AgentState):
        from src.agents.orchestrator.agent_base import AgentResult
        from src.agents.wiki_maintainer.lint import run_lint
        from src.agents.wiki_maintainer.writer import commit_pages
        log = logger.bind(
            process="agents", agent=self.name, run_id=state.run_id,
        )
        try:
            report = run_lint()
        except Exception as exc:  # noqa: BLE001
            log.error("lint pass failed", error=str(exc))
            return AgentResult.failure(exc)
        try:
            sha = commit_pages(
                f"lint: weekly pass {state.started_at.date().isoformat()}\n\n"
                f"findings: {len(report.findings)}\n"
                f"archived: {report.pages_archived}\n"
                f"demoted: {report.pages_demoted}",
            )
        except RuntimeError as exc:
            log.warning("lint pass: nothing committed", error=str(exc))
            sha = None
        return AgentResult.ok(
            summary={
                "rule": "weekly_lint",
                "findings": len(report.findings),
                "archived": report.pages_archived,
                "demoted": report.pages_demoted,
                "commit_sha": sha,
            },
        )

    async def prefetch(self, state: AgentState) -> dict[str, Any]:
        """Run the F7.3 promotion gate before invoking the LLM.

        Pass-through to the gate evaluator; the LLM sees the gate result
        in the user prompt so it can shape its narration (promotion vs.
        failures-log entry).
        """
        situation = state.trigger_payload
        decision = evaluate_promotion_gate(situation)
        log = logger.bind(
            process="agents", agent=self.name, run_id=state.run_id,
        )
        log.info(
            "wiki promotion gate",
            eligible=decision.eligible, gate=decision.gate,
            reason=decision.reason,
        )
        return {
            "promotion_decision": {
                "eligible": decision.eligible,
                "gate": decision.gate,
                "reason": decision.reason,
            },
            "situation_id": situation.get("situation_id") or situation.get("id"),
            "headline": situation.get("headline_alarm"),
            "device": situation.get("primary_device"),
            # Zero-cheat boundary (ADR-0019, CLAUDE.md): the agent
            # process must NEVER read `fault_id`. The wiki only knows
            # about the operator-visible `headline_alarm`.
            "headline_alarm": situation.get("headline_alarm"),
        }

    async def post_validate(
        self, state: AgentState, final_output: dict[str, Any], context: dict[str, Any],
    ) -> dict[str, Any]:
        """If the gate passed, persist the LLM's pages to the wiki repo."""
        if not isinstance(final_output, dict):
            return final_output
        decision = context.get("promotion_decision") or {}
        if not decision.get("eligible", False):
            # Failed gate — log to failures-log.md without committing.
            final_output["committed"] = False
            final_output["promotion_skipped_reason"] = decision.get("gate")
            return final_output

        # Build the situation + pattern pages.
        situation_id = context.get("situation_id") or "unknown"
        headline = context.get("headline") or "untitled"
        device = context.get("device") or "unknown-device"
        today_iso = datetime.now(tz=UTC).date().isoformat()
        slug = _slugify(f"{today_iso}-{headline}")

        sit_path = f"situations/{slug}.md"
        sit_body = self._build_situation_page(
            final_output, situation_id=situation_id,
            headline=headline, device=device, today_iso=today_iso,
        )
        pages: dict[str, str] = {sit_path: sit_body}

        # Pattern page (only if the LLM emitted one in its structured output).
        pattern = final_output.get("pattern")
        if isinstance(pattern, dict) and pattern.get("slug"):
            pat_slug = _slugify(str(pattern["slug"]))
            pat_path = f"patterns/{pat_slug}.md"
            pages[pat_path] = self._build_pattern_page(pattern)

        log = logger.bind(
            process="agents", agent=self.name, run_id=state.run_id,
        )
        writer = get_writer()
        try:
            changed = write_pages(pages)
            sha = commit_pages(
                f"promote: {situation_id} — {headline} on {device}\n\n"
                f"verdict: {state.trigger_payload.get('verdict', 'MATCH')}\n"
                f"confidence_at_close: HIGH\n"
                f"tier: provisional"
            )
            if sha:
                await writer.write(AuditEvent(
                    event_type=WIKI_COMMITTED,
                    agent=self.name,
                    situation_id=situation_id,
                    payload={
                        "run_id": state.run_id, "sha": sha,
                        "paths": changed,
                    },
                ))
                inserted = await refresh_embeddings(changed)
                await writer.write(AuditEvent(
                    event_type=WIKI_PROMOTED,
                    agent=self.name,
                    situation_id=situation_id,
                    payload={
                        "run_id": state.run_id, "sha": sha,
                        "embeddings_upserted": inserted,
                        "tier": "provisional",
                    },
                ))
            final_output["committed"] = sha is not None
            final_output["sha"] = sha
            final_output["paths"] = changed
        except Exception as exc:  # noqa: BLE001 — log + flag, don't kill the agent
            log.error("wiki commit failed", error=str(exc))
            final_output["committed"] = False
            final_output["commit_error"] = str(exc)
        return final_output

    @staticmethod
    def _build_situation_page(
        final_output: dict[str, Any],
        *,
        situation_id: str,
        headline: str,
        device: str,
        today_iso: str,
    ) -> str:
        md = final_output.get("markdown_response") or final_output.get("markdown")
        body = md if isinstance(md, str) and md.strip() else (
            f"# {headline}\n\nClosed without LLM-narrated body.\n"
        )
        front_matter = (
            "---\n"
            f"title: {headline}\n"
            f"situation_id: {situation_id}\n"
            f"primary_device: {device}\n"
            f"closed_at: {today_iso}\n"
            f"tier: provisional\n"
            "---\n\n"
        )
        return front_matter + body.lstrip()

    @staticmethod
    def _build_pattern_page(pattern: dict[str, Any]) -> str:
        title = str(pattern.get("title") or pattern.get("slug") or "Untitled pattern")
        slug = str(pattern.get("slug") or _slugify(title))
        body = str(pattern.get("body") or "").strip() or "(empty)"
        front_matter = (
            "---\n"
            f"title: {title}\n"
            f"slug: {slug}\n"
            "tier: provisional\n"
            "reconfirmation_count: 1\n"
            "---\n\n"
        )
        return front_matter + body + "\n"


__all__ = ["WikiMaintainerAgent"]
