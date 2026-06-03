# ADR-0021 — Trust signals come from real-network sources, not the Verdict Oracle

**Status**: Accepted
**Date**: 2026-06-01

---

## Context

OBS asked the same question three different ways in the May 2026 demo
(per `docs_netgraph/New folder/netoai_analysis.md:137-145`):

- Q7: *"How do you know if there are hallucinations or misleading answers?"*
- Q13: *"Where exactly do you involve the digital twin in your resolution?
  When is the LLM doing the work vs. when is the simulator doing the
  work?"* (asked twice; Vincent's words: *"I know LLMs are not good at
  maths. How can they resolve those? I'm still surprised."*)
- Q14: *"The LLM is trained with network data only? NAPI data, link
  utilisation, traffic matrices?"*

All three are the same enterprise blocker: **trust the math**. Vincent
explicitly flagged it as the single biggest reason NetoAI would or
would not get past pilot at OBS.

Netgraph's architectural answer (the one already documented and built)
is structurally stronger than NetoAI's: deterministic engine produces
numbers, LLM only narrates; SHACL safety gate; HITL approval; hash-chain
audit; SHACL-validated intent catalogue. This is recorded in
`netoai_parity_gaps.md` row O9:

> *"Netgraph's answer is structurally stronger than NetoAI's: zero-cheat
> boundary, SHACL safety gate, deterministic CLI grader, HITL approval,
> hash-chained audit. Documentation exists — but there is **no
> operator-facing 'Why You Can Trust This' surface** (model card,
> recent-verdicts panel, override-rate chart)."*

`netoai_parity_plan.md` row E11 proposes a Trust panel that surfaces
*"Verdict Oracle MATCH/MISMATCH ratio, override count last 30d"*. This
runs into a binding constraint inherited to Iter 8 (recorded in
`00-iteration_status.md:413-415`):

> *"**Binding constraint inherited to Iter 8 (Operator Console)**:
> Verdict Oracle output is sim-only. The Operator Console MUST NOT
> expose any verdict data; only Sim Console reads from the Oracle."*

The Verdict Oracle is a sim-side construct (per ADR-0013 *Verdict Oracle
failure mode* and ADR-0019 *internal-truth channel*). It scores
sim-driven ticket outcomes against injected ground truth. It can only
exist where ground truth exists — i.e. inside the sim trust band.
Surfacing it on the Operator Console would either:

1. Require relaxing the sim-only constraint, breaking the ADR-0013 +
   ADR-0019 trust partition, or
2. Require duplicating Oracle output into the operator process,
   re-introducing the leak vector the zero-cheat tests
   (`tests/sim/test_zero_cheat.py`) were designed to catch.

Neither is acceptable. The question is whether we leave OBS's
hallucination question unanswered on the operator surface, or whether
we surface a different set of signals that are honest, useful, and
binding-constraint-safe.

## Decision

**The operator-facing Trust panel surfaces six signals sourced from
real-network behaviour, not from the Verdict Oracle.** The Verdict
Oracle remains strictly sim-side per Iter 5 binding constraint.

### The six trust signals

| # | Signal | Source | What it answers |
|---|---|---|---|
| 1 | **NAPI confirmation pass rate** (rolling 30d) | `napi_actions` Postgres table — `state = CONFIRMED` vs `ROLLED_BACK` per `src/napi/executor.py` confirmation poller | *"When agents execute a config, does the network actually reach the intended postcondition?"* — a real-world correctness signal that mirrors what an oncall engineer would already check |
| 2 | **Operator override rate** (rolling 30d) | HITL approval events — operator `denied` / `escalated` vs `approved` on agent-proposed plans, written by the approval flow per `05-approval_flow.md` | *"How often do humans say the agent got it wrong before it ran?"* — direct hallucination proxy |
| 3 | **Rollback rate** (rolling 30d) | `napi_actions` rows where `state = ROLLED_BACK` either from driver reject, confirmation timeout, or operator-triggered rollback | *"How often did an executed action have to be undone?"* — the after-the-fact correctness signal |
| 4 | **Customer-impact prediction calibration** (rolling 30d) | Customer Ops Agent's pre-incident impact estimate vs the actual SLA credit / ticket volume after closure, joined on `situation_id` | *"When the agent says 'this will impact O2-Telefonica with high severity', does that actually happen?"* — quantitative calibration metric (Brier score or simple over/under counts) |
| 5 | **Audit-chain integrity status** | `src/agents/audit/chain.py` verifier — hash-chain `verify_all()` returns ok / break-at-row | *"Is the record of what happened tamper-evident and still intact?"* — single binary signal; green if every row's hash links cleanly to the prior |
| 6 | **Model card** (static panel content) | Wiki page `wiki/default/trust.md` + per-agent prompt versions from `prompts/*/v*.md` | *"Which model is reasoning about my network? What training did it have? What is it explicitly NOT good at?"* — sets expectations; cites GPT-OSS-120b backbone + per-agent prompt SHA + known limitations |

All six are **available without touching sim trust state**. Sources:

- Signals 1, 3 — Postgres `napi_actions` (agents process tables)
- Signal 2 — Postgres `plans` table (HITL events; agents process)
- Signal 4 — Postgres `customer_ops_predictions` join with `situations`
  (both agents process)
- Signal 5 — Postgres `audit_chain` (agents process)
- Signal 6 — static wiki content (Wiki Maintainer Agent territory)

No new route exposes `fault_id`, `is_faulty`, `active_fault`,
`fault_label`, or anything derived from `Device._Device__active_fault`.
No new file under `src/agents/` imports `src.sim.internal_truth`,
`src.sim.scenarios.engine`, `src.sim.device_registry`, `_ActiveFault`.
No new agents-side config references `/sim/internal-truth/*` or
`/sim/faults/active`. The CLAUDE.md zero-cheat checks all pass.

### Operator UI binding

Per `00-iteration_status.md` § Iter 13 deliverable E11:

> *"E11 trust panel — six real-network signals from Decision 1 (NOT
> Verdict Oracle); slide-out drawer from the chat pane."*

Panel renders as a slide-out drawer reachable from the chat pane's
footer button (*"Why can I trust this?"*). Each signal renders as a
KPI tile with current value, 30-day trend sparkline, and a "what does
this measure?" tooltip. Click any signal to drill into the contributing
row set (e.g. clicking signal 2 lists the last 30 operator
override events).

Backend surface: new `GET /agents/trust/signals` endpoint in agents
process (Iter 14, per `00-iteration_status.md` § Iter 14 G3). Returns
the six metrics + last-updated timestamp. No equivalent endpoint on
sim process. No verdict data anywhere in the response.

## Alternatives considered

| Alternative | Why rejected |
|---|---|
| **Surface Verdict Oracle MATCH/MISMATCH ratio on Operator Console** (the original E11 in `netoai_parity_plan.md`) | Directly violates the Iter 5 binding constraint (`00-iteration_status.md:413-415`); breaks ADR-0013 trust partition |
| **Relax the sim-only constraint, allow Oracle output to flow operator-side** | Would require disabling `tests/sim/test_zero_cheat.py` for any route that carried the score; precisely the regression that ADR-0019 §5 was designed to prevent |
| **Duplicate the Oracle into an agents-process "verdict shadow"** | Same problem in disguise — the shadow would need to import sim ground truth to score against, re-introducing the leak vector at the ETL boundary |
| **Show nothing; tell OBS the trust story is internal-only** | Leaves Vincent's biggest question unanswered. The product needs an answer panel; the question is what data feeds it |
| **Single-signal panel (just override rate, or just rollback rate)** | Each signal alone is gameable or coincidentally low; the six together triangulate a genuine reliability picture |
| **Synthesise a fake "Oracle-like" score from agent self-confidence** | LLM self-confidence is a known-bad calibration signal; presenting it as a trust metric is the kind of dishonesty the panel is supposed to head off |

## Consequences

**Positive**

- Iter 5 binding constraint stays intact; ADR-0013 + ADR-0019 trust
  partition is not weakened
- Six signals are sourced from data the operator already accepts as
  authoritative (NAPI confirmation, HITL approval clicks, audit chain
  hash) — no new ground-truth source to defend
- Trust story OBS gets is **more honest** than NetoAI's: NAPI
  confirmation pass rate is a directly observable real-network outcome,
  not a sim-side judge's verdict
- Customer-impact calibration (signal 4) is a metric that gets *better*
  as the system runs in production, giving OBS a concrete "watch this
  number trend up" rollout milestone
- Model card (signal 6) is content the Wiki Maintainer Agent already
  knows how to keep current — no separate update channel

**Negative**

- Three of the six signals (1, 3, 4) need at least 30 days of
  production traffic before the value is meaningful; until then the
  panel shows *"insufficient data — N events"*. Acceptable cold-start
  behaviour but cosmetically weak in early demos
- Customer-impact calibration (signal 4) requires the post-closure
  feedback loop (Customer Ops Agent outcome vs predicted) to be wired
  end-to-end. Adds a small write to `customer_ops_predictions` on
  ticket close
- Cannot use the operator surface to show the Verdict Oracle's
  sim-side pass rate even in demos — the Sim Console is the only
  surface for that, and OBS will not see Sim Console during a buyer
  evaluation. The internal QA story (sim-side Oracle score) stays
  internal
- Two trust narratives now live in parallel: operator-side six signals,
  sim-side Verdict Oracle. Internal docs must keep the boundary
  explicit to avoid confusion

## Reversibility

**Easy.** The six signals are derived from existing agents-side
Postgres tables; turning any of them off is a UI toggle. Adding a
seventh (e.g. *agent self-confidence calibration* once Iter 14 ships
G4 SLO metric) is also additive. The decision to *not* surface Verdict
Oracle data is the load-bearing part; that's a one-line policy in the
operator route configuration and reversing it would require
re-running the zero-cheat audit anyway.

## References

- `docs_netgraph/00-iteration_status.md:413-415` (Iter 5 binding constraint)
- `docs_netgraph/00-iteration_status.md` § Iter 13 E11 + § Iter 14 G3
- `docs_netgraph/New folder/netoai_analysis.md` Q7 / Q13 / Q14 + O9
- `docs_netgraph/New folder/netoai_parity_gaps.md` row O9
- `docs_netgraph/New folder/netoai_parity_plan.md` Part 5 Decision Point 6
- ADR-0013 (Verdict Oracle failure mode + trust partition)
- ADR-0019 (Internal-truth channel + six zero-cheat safeguards)
- `docs_netgraph/05-verdict_oracle.md` (sim-side Oracle reference)
- `docs_netgraph/05-approval_flow.md` (HITL approval event source)
- `docs_netgraph/CLAUDE.md` § zero-cheat boundary
