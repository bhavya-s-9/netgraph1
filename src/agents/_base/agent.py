"""BaseAgent — the tool-loop reasoner every specialist inherits.

Round-5 acceptance:
  * Per-agent tool-call cap (set in subclass; not a global constant).
  * Hard time budget (default 30 s; subclass overridable).
  * Numeric validator on the final Markdown — rejects synthesized numbers.
  * Streaming intermediate state — every tool call + result emits an event
    so the UI can show "checking capacity on path 3…" before the final
    Markdown lands.
  * Human-correction loop — `step_with_correction(prompt)` re-enters the
    loop with the correction folded into context.
  * Abstain rule — INSUFFICIENT_DATA only allowed after `abstain_floor`
    tool calls.

The Proof object on every response carries the full tool-call log + the
solver proofs the tools returned, so the audit chain is preserved.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any

from src.agents._base.llm import LLMClient, Message, ToolCall
from src.agents._base.response_validator import ValidationReport, validate
from src.agents._base.tools import ToolRegistry
from src.common import tracing

DEFAULT_TOOL_CAP = 8
DEFAULT_TIME_BUDGET_SECONDS = 30.0
DEFAULT_ABSTAIN_FLOOR = 2
DEFAULT_MAX_ABSTAIN_RETRIES = 2


@dataclass(frozen=True, slots=True)
class ToolCallRecord:
    tool: str
    arguments: dict[str, Any]
    result: dict[str, Any]
    started_at: float
    duration_ms: float
    error: str | None = None


@dataclass
class AgentResponse:
    agent_name: str
    response_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    trace_id: str | None = field(default_factory=tracing.get)
    markdown: str = ""
    abstain: bool = False
    abstain_reason: str | None = None
    tool_call_log: list[ToolCallRecord] = field(default_factory=list)
    validation: ValidationReport | None = None
    duration_ms: float = 0.0
    proof_chain: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        # mentions drive the chat's topology-alongside panel — pops/devices/
        # links/services/customers touched by any tool in this run.
        from src.agents._base.mentions import extract as _extract_mentions
        from src.agents._base.path_options import extract as _extract_paths
        mentions = _extract_mentions(r.result for r in self.tool_call_log)
        path_options = _extract_paths(r.result for r in self.tool_call_log)
        return {
            "agent_name": self.agent_name,
            "response_id": self.response_id,
            "trace_id": self.trace_id,
            "markdown": self.markdown,
            "abstain": self.abstain,
            "abstain_reason": self.abstain_reason,
            "duration_ms": round(self.duration_ms, 3),
            "tool_calls": [
                {
                    "tool": r.tool,
                    "arguments": r.arguments,
                    "result_keys": sorted(r.result),
                    "duration_ms": round(r.duration_ms, 3),
                    "error": r.error,
                }
                for r in self.tool_call_log
            ],
            "validation": (
                {
                    "ok": self.validation.ok,
                    "explanation": self.validation.explanation,
                    "hard_failures": self.validation.hard_failures,
                    "soft_warnings": self.validation.soft_warnings,
                }
                if self.validation is not None
                else None
            ),
            "proof_chain": list(self.proof_chain),
            "mentions": mentions.to_dict(),
            "path_options": [p.to_dict() for p in path_options],
        }


@dataclass(frozen=True, slots=True)
class StreamEvent:
    kind: str   # tool_call | tool_result | final | abstain | retry | error
    payload: dict[str, Any]


EventSink = Callable[[StreamEvent], None]


@dataclass
class BaseAgent:
    """Inherit + set `name`, `system_prompt`, register tools, then call `run()`."""

    name: str
    system_prompt: str
    llm: LLMClient
    tools: ToolRegistry = field(default_factory=ToolRegistry)
    tool_cap: int = DEFAULT_TOOL_CAP
    time_budget_seconds: float = DEFAULT_TIME_BUDGET_SECONDS
    abstain_floor: int = DEFAULT_ABSTAIN_FLOOR
    max_validation_retries: int = 1
    max_abstain_retries: int = DEFAULT_MAX_ABSTAIN_RETRIES

    def _prompt_arms_mandatory(self, user_prompt: str) -> tuple[str, ...]:
        """Subclass hook — return tool names to add to the mandatory set for
        THIS prompt. Empty by default. Used to close hallucination surfaces
        like "Job B sellable questions must call solver.sellable_bw."
        Only tools already registered on this agent are honoured — a stale
        name from a subclass override is silently ignored."""
        return ()

    def _initial_messages(
        self,
        user_prompt: str,
        context: dict[str, Any] | None,
    ) -> list[Message]:
        sys_full = self.system_prompt
        # `context.prior_turns` — last N assistant turns from this discussion.
        # Rendered as a dedicated "prior context" block so follow-ups like
        # "how do I fix these?" have something to resolve "these" against.
        # We render prior turns SEPARATELY from `context` so they don't get
        # stringified next to scope/tenant_id noise.
        prior_turns_block = ""
        if context and isinstance(context.get("prior_turns"), list):
            prior = context["prior_turns"]
            lines: list[str] = []
            for i, t in enumerate(prior, start=1):
                if not isinstance(t, dict):
                    continue
                agent = str(t.get("agent") or "agent")
                md = str(t.get("markdown") or "").strip()
                if not md:
                    continue
                # Cap each prior turn at 2000 chars so we don't drown the
                # system prompt on a very verbose previous answer.
                if len(md) > 2000:
                    md = md[:2000] + "\n\n_(truncated)_"
                lines.append(
                    f"### Prior turn {i} — from `{agent}`\n\n{md}"
                )
            if lines:
                prior_turns_block = (
                    "\n\n# Prior context in this discussion\n\n"
                    "_The operator asked earlier questions in this discussion. "
                    "Use these prior answers to resolve pronouns/references "
                    "in the current prompt (\"these\", \"that fault\", \"the one "
                    "we talked about\"). Do NOT repeat prior answers verbatim._\n\n"
                    + "\n\n".join(lines)
                )
        # Strip prior_turns from the generic context dump so it isn't dumped twice.
        ctx_for_prompt: dict[str, Any] | None = None
        if context:
            ctx_for_prompt = {k: v for k, v in context.items() if k != "prior_turns"}
            if not ctx_for_prompt:
                ctx_for_prompt = None
        if ctx_for_prompt:
            sys_full = f"{sys_full}\n\nContext:\n{ctx_for_prompt}"
        if prior_turns_block:
            sys_full = f"{sys_full}{prior_turns_block}"
        return [
            Message(role="system", content=sys_full),
            Message(role="user", content=user_prompt),
        ]

    def run(  # noqa: PLR0915, PLR0912 — tool-loop is inherently long + branchy; refactoring obscures intent
        self,
        user_prompt: str,
        *,
        context: dict[str, Any] | None = None,
        on_event: EventSink | None = None,
    ) -> AgentResponse:
        """Run the loop to completion. Returns an AgentResponse."""
        started = time.perf_counter()
        response = AgentResponse(agent_name=self.name)
        messages = self._initial_messages(user_prompt, context)
        tools_schema = self.tools.as_openai_tools()
        mandatory_pending = set(self.tools.mandatory_names())
        # Per-prompt dynamic mandatory tools — e.g. Feasibility arms
        # `solver.sellable_bw` when the operator asks a sellable question,
        # so the model cannot hallucinate "0.0 Gbps" without calling it.
        # Only tools that are actually registered on this agent count.
        for tname in self._prompt_arms_mandatory(user_prompt):
            if self.tools.get(tname) is not None:
                mandatory_pending.add(tname)
        validation_retries_used = 0
        abstain_retries_used = 0   # audit #13: bound the abstain-below-floor retries

        def emit(kind: str, payload: dict[str, Any]) -> None:
            if on_event is not None:
                on_event(StreamEvent(kind=kind, payload=payload))

        while True:
            if time.perf_counter() - started > self.time_budget_seconds:
                response.abstain = True
                response.abstain_reason = "time_budget_exceeded"
                emit("abstain", {"reason": response.abstain_reason})
                break
            if len(response.tool_call_log) >= self.tool_cap:
                # Tool cap hit and no final yet → forced abstain.
                response.abstain = True
                response.abstain_reason = "tool_cap_exhausted"
                emit("abstain", {"reason": response.abstain_reason})
                break

            decision = self.llm.complete(messages, tools_schema)

            if isinstance(decision, ToolCall):
                call_started = time.perf_counter()
                tool_call_id = decision.tool_call_id or str(uuid.uuid4())
                emit("tool_call", {
                    "tool": decision.name,
                    "arguments": decision.arguments,
                    "tool_call_id": tool_call_id,
                })
                try:
                    result = self.tools.call(decision.name, decision.arguments)
                    error: str | None = None
                except Exception as err:
                    result = {"error": str(err)}
                    error = str(err)
                duration_ms = (time.perf_counter() - call_started) * 1000
                record = ToolCallRecord(
                    tool=decision.name,
                    arguments=decision.arguments,
                    result=result,
                    started_at=call_started,
                    duration_ms=duration_ms,
                    error=error,
                )
                response.tool_call_log.append(record)
                # Audit #5: mandatory-tool gate only discharges on a successful
                # call. An errored call (or one returning {"error": ...}) does
                # not count — otherwise a malformed Schrems check would
                # silently bypass the safety check.
                tool_succeeded = (
                    error is None
                    and not (isinstance(result, dict) and "error" in result)
                )
                if decision.name in mandatory_pending and tool_succeeded:
                    mandatory_pending.discard(decision.name)
                # Audit 3.3 — dynamic mandatory. A tool can ARM others to
                # become mandatory after a successful call (e.g.
                # `lock_manager.try_acquire` with granted=True arms
                # `changes.emit_intent_and_ticket` so the lock either
                # commits to a real change or is explicitly released
                # before the agent finals).
                if tool_succeeded and isinstance(result, dict):
                    armed = result.get("arms_mandatory") or ()
                    if isinstance(armed, (list, tuple)):
                        for tool_name in armed:
                            if isinstance(tool_name, str):
                                mandatory_pending.add(tool_name)
                # Surface solver proofs in the response's proof chain.
                inner_proof = result.get("proof") if isinstance(result, dict) else None
                if isinstance(inner_proof, dict):
                    response.proof_chain.append(inner_proof)
                    # Audit #3 — every solver invocation chains a
                    # `solver.<function>` entry. Hash is proof.hash if
                    # present, else SHA-256 of the proof dict (digest of
                    # the function + inputs + result).
                    _record_solver_audit_from_proof(
                        decision.name, decision.arguments,
                        inner_proof, context,
                    )

                # Feed the result back into the conversation. Critical:
                # the assistant message MUST carry structured tool_calls,
                # not a `[tool_call:NAME]` text placeholder, or LiteLLM's
                # OpenAI translation drops the call entirely and the model
                # parrots the placeholder string back as its final answer.
                import json as _json
                tool_call_struct = {
                    "id": tool_call_id,
                    "type": "function",
                    "function": {
                        "name": decision.name,
                        "arguments": _json.dumps(decision.arguments),
                    },
                }
                messages = [
                    *messages,
                    Message(
                        role="assistant",
                        content="",
                        tool_calls=(tool_call_struct,),
                    ),
                    Message(
                        role="tool",
                        content=_json.dumps(result, default=str),
                        tool_call_id=tool_call_id,
                        name=decision.name,
                    ),
                ]
                emit("tool_result", {
                    "tool": decision.name,
                    "result_keys": sorted(result),
                    "duration_ms": round(duration_ms, 3),
                    "error": error,
                })
                continue

            # Final response — validate.
            if mandatory_pending:
                response.abstain = True
                response.abstain_reason = (
                    f"mandatory_tools_not_called:{sorted(mandatory_pending)}"
                )
                emit("abstain", {"reason": response.abstain_reason})
                break

            if decision.abstain:
                if (
                    len(response.tool_call_log) < self.abstain_floor
                    and abstain_retries_used < self.max_abstain_retries
                ):
                    # Lazy punt — force a retry by injecting a system note.
                    # Audit #13: bound retries so a chatty model can't hang the
                    # loop until the wall-clock budget.
                    abstain_retries_used += 1
                    messages = [
                        *messages,
                        Message(
                            role="system",
                            content=(
                                "INSUFFICIENT_DATA requires at least "
                                f"{self.abstain_floor} tool calls; you have made "
                                f"{len(response.tool_call_log)}. Use a tool."
                            ),
                        ),
                    ]
                    emit("retry", {
                        "reason": "abstain_below_floor",
                        "retries_used": abstain_retries_used,
                    })
                    continue
                response.abstain = True
                response.abstain_reason = decision.abstain_reason or "insufficient_data"
                emit("abstain", {"reason": response.abstain_reason})
                break

            # 2026-08-10: deterministic number-format cleanup runs BEFORE
            # the validator sees the text. Small OSS models routinely emit
            # `24.013560925980258 ms` or `€48,000.0` even when the prompt
            # spells out "2 decimals" / "integer prices". Rather than fight
            # the LLM per-turn, we normalise in one place. Traceability is
            # unchanged — the round of `24.013…` → `24.01` still matches the
            # source `24.013…` under the validator's ROUND_TOLERANCE (which
            # already permits ± few decimals for display rounding).
            from src.agents._base.format_numbers import format_numbers_in_markdown
            decision_markdown = format_numbers_in_markdown(decision.markdown)
            report = validate(
                decision_markdown,
                [r.result for r in response.tool_call_log],
                inputs={"prompt": user_prompt},
            )
            response.validation = report
            if not report.ok:
                if validation_retries_used < self.max_validation_retries:
                    validation_retries_used += 1
                    messages = [
                        *messages,
                        Message(role="assistant", content=decision.markdown),
                        Message(
                            role="system",
                            content=(
                                "Response rejected by numeric validator. "
                                "Every number you cite must appear in a tool result. "
                                f"Failures: {report.hard_failures}. Retry."
                            ),
                        ),
                    ]
                    emit("retry", {
                        "reason": "validator_rejected",
                        "failures": report.hard_failures,
                    })
                    continue
                # Out of retries.
                #
                # HARD MODE (default, per 2026-08-10 consolidation user
                # direction "no hallucination, all data from the Graph"):
                # abstain rather than emit an answer with untraceable numbers.
                # An abstain surfaces "insufficient data" in the UI, which is
                # the honest signal — better than a plausible-looking answer
                # with fabricated numbers.
                #
                # WARN-ONLY escape hatch: `NETGRAPH_INSECURE_DEV=1` downgrades
                # to warn-only for local dev/demo where a small open-source
                # model (gpt-oss-120b in the local lab) computes deltas /
                # percentages / rounded totals the strict tracer can't pin.
                # Never set this in production.
                import os
                if (os.environ.get("NETGRAPH_INSECURE_DEV") or "").strip().lower() in (
                    "1", "true", "yes", "on",
                ):
                    response.markdown = decision_markdown
                    emit("validator_warn_only", {
                        "failures": report.hard_failures,
                        "explanation": report.explanation,
                    })
                    emit("final", {"length": len(decision_markdown)})
                    break
                response.abstain = True
                response.abstain_reason = "validator_failed"
                emit("abstain", {"reason": response.abstain_reason})
                break

            response.markdown = decision_markdown
            emit("final", {"length": len(decision_markdown)})
            break

        response.duration_ms = (time.perf_counter() - started) * 1000
        # Audit #3 + #4 — every agent run is chained + every abstain is
        # surfaced in the fail accumulator so the Trust panel shows it.
        _record_agent_run_audit_and_fail(
            self.name, user_prompt, context, response,
        )
        return response

    def step_with_correction(
        self,
        original_response: AgentResponse,
        correction: str,
        original_prompt: str,
        *,
        context: dict[str, Any] | None = None,
    ) -> AgentResponse:
        """Re-run the loop with an operator's correction in context."""
        new_prompt = (
            f"Original question: {original_prompt}\n\n"
            f"Your previous answer was:\n{original_response.markdown}\n\n"
            f"Operator correction: {correction}\n\n"
            "Reconsider with the correction folded in."
        )
        return self.run(new_prompt, context=context)


_FAIL_REASON_MAP: dict[str, str] = {
    "time_budget_exceeded": "time_budget_exceeded",
    "tool_cap_exhausted": "tool_cap_exceeded",
    "validator_failed": "validation_failed",
    "insufficient_data": "abstain_floor_not_met",
}


def _classify_abstain(reason: str | None) -> str:
    """Map BaseAgent's abstain_reason strings to the typed FailReason set."""
    if reason is None:
        return "other"
    if reason.startswith("mandatory_tools_not_called"):
        return "mandatory_tool_not_called"
    return _FAIL_REASON_MAP.get(reason, "other")


def _record_solver_audit_from_proof(
    tool_name: str,
    arguments: dict[str, Any],
    proof: dict[str, Any],
    context: dict[str, Any] | None,
) -> None:
    """Audit #3 — chain a `solver.<function>` entry for every solver tool
    call whose result includes a proof dict. Pulled here so the bridge
    lives next to its sibling `_record_agent_run_audit_and_fail`."""
    import hashlib
    import json
    tenant_id = "default"
    operator_id = "agent-loop"
    if isinstance(context, dict):
        operator_id = str(context.get("operator_id") or operator_id)
        tenant_id = str(context.get("tenant_id") or tenant_id)
    proof_hash = proof.get("hash")
    if not proof_hash:
        proof_hash = hashlib.sha256(
            json.dumps(proof, sort_keys=True, default=str).encode("utf-8"),
        ).hexdigest()
    try:
        from src.audit.chain import record_solver_run
        function = tool_name.removeprefix("solver.") or tool_name
        record_solver_run(
            function=function, operator_id=operator_id, tenant_id=tenant_id,
            inputs_summary={k: arguments.get(k) for k in list(arguments.keys())[:6]},
            proof_hash=str(proof_hash),
        )
    except Exception:  # noqa: BLE001
        pass


def _record_agent_run_audit_and_fail(
    agent_name: str,
    user_prompt: str,
    context: dict[str, Any] | None,
    response: AgentResponse,
) -> None:
    """Bridge BaseAgent → audit chain + Trust panel fail accumulator.

    Audit #3 — `record_agent_run` was defined but never invoked. Now
    every `run()` completion appends a chain entry.
    Audit #4 — `fail_accumulator.record(...)` was never invoked. Now
    every abstain branch surfaces here with a typed FailReason.
    """
    tenant_id = "default"
    operator_id = "agent-loop"
    if isinstance(context, dict):
        operator_id = str(context.get("operator_id") or operator_id)
        tenant_id = str(context.get("tenant_id") or tenant_id)
    try:
        from src.audit.chain import record_agent_run
        record_agent_run(
            agent_name=agent_name, prompt=user_prompt,
            operator_id=operator_id, tenant_id=tenant_id,
            response_id=response.response_id,
            trace_id=response.trace_id,
            abstain=response.abstain,
            abstain_reason=response.abstain_reason,
        )
    except Exception:  # noqa: BLE001 — audit must never fail the agent loop
        pass
    if response.abstain:
        try:
            from src.audit.trust_panel import fail_accumulator
            fail_accumulator().record(
                agent_name=agent_name,
                reason=_classify_abstain(response.abstain_reason),  # type: ignore[arg-type]
                prompt=user_prompt,
                trace_id=response.trace_id,
            )
        except Exception:  # noqa: BLE001
            pass


def collect_events() -> tuple[EventSink, list[StreamEvent]]:
    """Test helper — collect StreamEvents into a list."""
    events: list[StreamEvent] = []

    def sink(ev: StreamEvent) -> None:
        events.append(ev)

    return sink, events


def iter_events(events: list[StreamEvent], kind: str | None = None) -> Iterator[StreamEvent]:
    for ev in events:
        if kind is None or ev.kind == kind:
            yield ev
