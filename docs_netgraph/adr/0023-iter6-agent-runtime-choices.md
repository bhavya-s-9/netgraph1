# ADR-0023 — Iter 6 agent-runtime patterns: BaseLLMAgent post-validate, D5/D6 interplay, routing_mode pass-through, HITL audit double-write

**Status**: Accepted
**Date**: 2026-06-01

---

## Context

Iter 6 landed the agent runtime end-to-end: LiteLLM client + tool loop + the
seven LangGraph agent pipelines + audit hash-chain + HITL approval gate,
plus the NetoAI-parity cheap fold-ins specified at
`00-iteration_status.md` § Iter 6 (A5/A6/A9/D5/D6/D7/D11/routing_mode/SHACL).

Four small design choices were made during the landing that future contributors
will hit immediately when they add a new agent or a new tool. Each one is
non-obvious enough that a code reader would have to reconstruct the rationale
from multiple places. They are recorded here so the patterns are pinned and so
later iterations don't drift.

This ADR is *descriptive* — the choices are already in code. The intent is
documentation of *why*, not the announcement of a new decision.

Relevant prior decisions:
- ADR-0013 (Verdict Oracle isolation — sim-only trust band)
- ADR-0019 (zero-cheat boundary — agents cannot import sim internals)
- ADR-0020 (SR + FlexAlgo in scope — introduces routing_mode literal)
- ADR-0021 (Trust signals from real-network sources — feeds HITL audit)

## Decision

### 1. BaseLLMAgent post-validate hook pattern

Every agent inherits from `BaseLLMAgent`. The base class enforces two layers
of output validation in this order:

1. **JSON-schema validation** against `prompts/<agent>/v1_schema.json` —
   structural (required fields, enums, types). Failures get one re-prompt
   with the validation error appended to the conversation; second failure
   raises and the orchestrator surfaces a structured error to the caller.
2. **`post_validate(output) -> list[str]`** — optional hook each agent
   subclass may override. Returns a list of human-readable issues; empty
   list means "pass". Failures take the same one-shot re-prompt path as
   schema failures.

The split exists because some invariants are easy to express as
JSON-schema and some are not. Examples that live in `post_validate`:

- D7 Markdown response shape — the validator at
  `src/agents/llm/markdown_validator.py` checks for the per-block
  drill-down → Key Observations → Recommendations → Final Verdict structure.
  This cannot live in `v1_schema.json` because it inspects Markdown content,
  not JSON shape (per `00-iteration_status.md` § Iter 6 D7 fold-in).
- D5 `scope_devices` containment — every device referenced in the response
  must appear in the agent's input `scope_devices` set (or be the explicit
  result of a D6 fuzzy-match correction; see § 2). This is a cross-field
  invariant the schema can't enforce.
- A9 `impact_severity` consistency — the enum value must match the rule
  applied (e.g. service_class ∈ {5G_BACKHAUL, BROADCAST_VIDEO} with any
  active path degradation ⇒ `high`). The mapping is data-driven from
  `data/service_classes.yaml` so the check belongs in code, not schema.

A new agent in a later iter (PathAgent, SellableBandwidthAgent,
NarrationAgent — prompt bundles landed by side chat A 2026-06-01) gets a
schema-only base by default; the subclass adds `post_validate` overrides
only when there is a cross-field rule the schema cannot express. The
guidance is: **prefer schema; reach for post_validate only when the rule
cannot be encoded structurally.**

### 2. D5 (`scope_devices`) and D6 (fuzzy match) interplay

D5 and D6 sound related but answer different questions and have a defined
ordering.

- **D5 — `scope_devices: list[hostname]`** is an *authorisation filter*.
  Every twin/napi/wiki/rag tool call carries the agent's input
  `scope_devices`; the tool wrapper at
  `src/agents/tools/twin_tools.py` (and siblings) treats hosts outside that
  set as 404 even if they exist in the twin. The operator's question is
  bounded to the surface they're looking at — a Map-tab question about
  EDGE-PAR-01 does not silently fan out to query EDGE-FRA-04.
- **D6 — Levenshtein-≤2 fuzzy match** is a *spell-correction step* that runs
  *only on the user-typed hostname*, not on the scope set. If the user
  types `egde-par` the wrapper calls `twin.suggest_hostname`, surfaces
  the candidate `EDGE-PAR-01`, and asks for confirmation before doing
  anything. Auto-substitution is forbidden — the prompt must surface the
  correction and wait.

The interplay rule:

> **D5 applies after D6.** A fuzzy-corrected hostname is admitted to the
> tool call only if the *original* user-typed string mapped to a device
> already in `scope_devices`, or if the user explicitly confirms the
> correction in a follow-up turn.

Without this ordering, a typo in a prompt could escape the scope filter
("did you mean EDGE-FRA-04?" → "yes" → agent now queries a device the
operator never granted access to). The defined ordering keeps D5 as the
hard authorisation boundary and D6 as a UX-only suggestion layer.

This is enforced in `src/agents/tools/twin_tools.py` and asserted by the
zero-cheat-test pattern (`tests/agents/test_scope_containment.py`); the
audit-chain replay also surfaces scope violations as visible records.

### 3. `routing_mode` pass-through convention

Per ADR-0020, the network now supports three forwarding regimes:
`isis | sr_policy | flex_algo`. The `routing_mode` literal must be
threaded through *verbatim* across four layers:

1. **Agent input schema** — every agent that produces or consumes path data
   carries `routing_mode` as a top-level field (see PathAgent v1_schema.json
   line 27 — `{"enum": ["isis", "sr_policy", "flex_algo"]}`).
2. **Orchestrator** — the agent's tool call carries `routing_mode` as a
   parameter; the orchestrator does not interpret or rewrite it.
3. **Tool wrapper** — `src/agents/tools/twin_tools.py:path_query` accepts
   `routing_mode` + `flex_algo_id` and passes them to the underlying
   `store.shortest_path()` / `store.alternate_paths()` call without
   transformation (per `00-iteration_status.md` § Iter 4 SR critical-path).
4. **Twin store** — `src/twin/store/neo4j_client.py` resolves the mode via
   `_resolve_routing_mode()` (Literal mapping → weight_field + edge
   predicate; see Iter 4 landing notes for the Cypher details).

The pass-through rule is: **no layer rewrites `routing_mode`. If a layer
does not understand a value, it raises; it does not default-fall-back to
`isis`.** The single exception is the agent prompt: when the user does
not specify a mode, the agent prompt defaults it to `isis` (the live
production forwarding regime today) and *states the default in the
response narration* so the operator sees the choice.

Why pinned: it is tempting to push a "smart" default-resolution step into
the orchestrator so individual tools don't need to know. Doing so means
the operator's "show me the FlexAlgo path" prompt could silently become
"show me the IS-IS path" if the orchestrator's interpretation drifts.
Keeping the verbatim convention makes every layer's behaviour visibly
traceable in the audit chain.

The four SR intents (`apply_sr_policy`, `remove_sr_policy`,
`change_flex_algo_membership`, `re_signal_sr_path`) follow the same
convention: the intent param `routing_mode` is preserved end-to-end into
the rendered vendor template.

### 4. HITL audit double-write

The HITL approval gate is the single moment in the runtime where a human
operator's decision crosses into automation. Two records must persist for
every approval / denial / timeout:

1. **Plan state-machine transition** in Postgres
   (`src/napi/plans/store.py`). Atomic state change with bcrypt-hashed
   approval token (per Iter 5 decision #2). This is the operational
   record the executor reads to gate the next step.
2. **Audit-chain event** in the hash-chained ledger
   (`src/agents/audit/chain.py`). Includes the prior chain head, the
   operator identity, the decision, the timestamp, the agent's prior
   recommendation hash, and the new chain head.

**Both writes happen inside the same database transaction.** A partial
state — plan APPROVED but no audit record, or audit record without plan
transition — would break two invariants: (a) the trust panel's
"override rate" metric (per ADR-0021) would mis-count, (b) the audit-chain
verifier would surface a phantom record with no plan to attach.

The implementation lives in `src/agents/audit/hitl.py` (HITL adapter)
which calls into both the plan store and the chain writer inside one
`async with conn.transaction():` block. The transaction guarantees both
writes commit or neither does. The chain writer's append is idempotent on
the chain-head hash so a retry path is safe.

Why pinned: it is tempting to write the audit chain *after* the plan
transition succeeds ("if the plan flipped, then log it"). That ordering
loses any approval that the plan store accepts but the audit writer drops
under load. The combined transaction is the simplest place to enforce
"these two records exist together" without a reconciliation job.

The audit verifier (`src/agents/audit/verifier.py`) cross-checks the two
stores at startup and on a 60-s cadence: any plan-state row whose
`hitl_decided_at` is set must have a matching audit row; any audit row of
type `HITL_*` must have a matching plan row. Drift fails the verifier and
flips the trust panel's "audit-chain integrity" indicator to red.

## Alternatives considered

| Alternative | Why rejected |
|---|---|
| **Single `validate()` method on BaseLLMAgent that combines schema + post-checks** | Conflates two error classes — a malformed JSON shape vs a content invariant. The re-prompt strategy differs (schema errors include the JSON-schema diff; content errors include the failed invariant description) and folding them loses that signal. |
| **D6 auto-substitutes inside `scope_devices`** ("if `egde-par` fuzzy-matches `EDGE-PAR-01` and `EDGE-PAR-01 ∈ scope_devices`, just rewrite") | Erodes the D5 authorisation boundary: a single typo plus a fuzzy match becomes a silent scope expansion path. Failure mode is invisible in the audit chain. |
| **`routing_mode` defaults resolved in the orchestrator** | Hides the choice from the audit chain — operator's "show me the FlexAlgo path" can silently become an IS-IS query if orchestrator defaults change. Keeping the default in the prompt and stating it in the response preserves visibility. |
| **HITL audit written after plan-state commit (eventual consistency)** | Drops audit records on writer-side failures. The trust panel and verifier depend on the two stores being in lockstep; eventual-consistency would require a reconciliation job to converge them, with its own failure modes. |
| **HITL audit written via outbox table + background flusher** | Adds a third moving part (the flusher) and a fourth failure mode (outbox lag). For a write-rate measured in operator decisions per hour, not events per second, the simpler same-transaction path wins. |

## Consequences

**Positive**

- New agents drop in with a clear contract: schema covers structure;
  `post_validate` covers cross-field invariants; D5 / D6 / routing_mode
  conventions are baked into the base.
- Audit chain stays cleanly verifiable — two-store drift is detectable
  and surfaces as a trust-panel signal.
- `routing_mode` choices are visible in both agent narration and audit
  replay — operator-side and reviewer-side traceability are aligned.
- Scope discipline (D5) holds even in the presence of UX-friendly typo
  correction (D6).

**Negative**

- `post_validate` failures cost an extra LLM round-trip on the re-prompt
  path. Mitigation: the failure rate is measured as a Prometheus counter
  (`agent_post_validate_fail_total{agent}`); >5% sustained on any agent
  triggers a prompt-refinement task in the Iter 6 cheap-fold-in track.
- HITL same-transaction write places the chain hash computation inside
  the Postgres transaction. Chain writes are append-only with a single
  read of the prior head, so the lock window is short; benchmark
  (`tests/agents/test_audit_chain_latency.py`) caps p95 at 25 ms on CI
  hardware.
- D5 strict-after-D6 means a single user typo always produces a
  *two-turn* interaction (correction proposed, then confirmed). The UX
  cost is one extra exchange; the safety win is that scope expansion
  never happens silently.

## Reversibility

**Medium.**

- BaseLLMAgent post-validate hook: easy to remove (one method on the
  base class). Easy to extend (each agent overrides as needed). Reverting
  to single-validate would require re-encoding the cross-field rules in
  schema, which is the harder direction.
- D5/D6 ordering: enforced in tool-wrapper code at two call sites;
  reversal is local but the test
  (`tests/agents/test_scope_containment.py`) would need to be relaxed,
  which would be visible in review.
- `routing_mode` pass-through: enforced by absence of rewriting code,
  not by code presence. Pattern is easy to violate by adding a default
  resolver; the audit chain would surface the drift after the fact.
- HITL audit double-write: hardest to revert cleanly — switching to
  eventual consistency requires building the reconciliation job *and*
  proving the trust-panel/verifier don't false-positive during
  reconciliation lag. Recommended only if write contention becomes a
  real bottleneck (currently nowhere near).

## References

- `docs_netgraph/00-iteration_status.md` § Iter 6 (cheap fold-ins
  enumerating A5/A6/A9/D5/D6/D7/D11/routing_mode/SHACL)
- `docs_netgraph/00-iteration_status.md` § Iter 6 exit criterion (revised
  2026-06-01 — D7 Markdown + scope_devices through-line)
- `docs_netgraph/Neto Ai_Demo/netoai_parity_gaps.md` D5, D6, D7
- ADR-0013 (Verdict Oracle failure mode — trust-band isolation)
- ADR-0019 (zero-cheat boundary; agents cannot import sim internals)
- ADR-0020 (SR + FlexAlgo in scope — `routing_mode` literal introduced)
- ADR-0021 (Trust signals from real-network sources — override rate,
  rollback rate, audit-chain integrity all consume HITL double-write
  output)
- `prompts/{path,sellable_bandwidth,narration}/v1.md` — Iter 12
  specialists that adopt the patterns recorded here
