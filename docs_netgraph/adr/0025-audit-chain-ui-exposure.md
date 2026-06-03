# ADR-0025 — Agent-run + audit-chain UI exposure: paginated events read, full-chain verify, run detail; zero-cheat-safe by construction

**Status**: Accepted
**Date**: 2026-06-01

---

## Context

The audit chain (per ADR-0011 + `src/agents/audit/chain.py`) and the
agent-run records (per `src/agents/orchestrator.py` registry + the
`agent_runs` Postgres tables landed in Iter 6) are write-only as of the
Iter 6 landing — agents and approval routes call `AuditWriter.write()`
and runs persist to Postgres, but nothing reads them back to the operator.

Side-B's Iter 8 Diagnostics + Audit shells (landed 2026-06-01) already
*assume* a read surface exists: `useAudit()` in
`ui/src/hooks/useAudit.ts` tries `GET /agents/audit/events` and falls
back to a deterministic fixture chain when the route 404s. The fixture
is the temporary bridge; the live route is the work this ADR pins.

Six things must be true of the read surface before it ships:

1. **It must respect the zero-cheat boundary** (ADR-0019,
   `CLAUDE.md` § Zero-cheat boundary). The audit chain holds no
   fault-truth fields by construction (see § Decision 4 below); the
   read surface inherits that property. No new route exposes
   `fault_id`, `is_faulty`, `active_fault`, `fault_label`, or anything
   derived from `Device._Device__active_fault`.
2. **The verify endpoint must be the operator-visible source of truth
   for Trust Signal #5** per ADR-0021 § "Audit-chain integrity status"
   — the single binary green/red signal on the trust panel reads from
   this endpoint, not from a synthetic poller.
3. **NF5.4 — Hash chain provides tamper evidence**
   (`00-project_requirements.md:162`) must remain a visible property,
   not an internal implementation detail. An operator who can't see
   the verifier's verdict cannot rely on tamper evidence.
4. **Paginated** — Iter 6 already produced thousands of audit rows in
   testing (LLM_CALL + TOOL_CALL fire per agent step); any unpaginated
   read would brown out the operator UI within hours of real traffic.
5. **Filter-able by `situation_id`** — the Diagnostics tab opens a
   specific situation and needs to read just that situation's slice of
   the chain to render the Evidence Chain + Audit Trail panels.
6. **Run history** — operators need to see which agents ran against a
   given situation, with what inputs and outputs, to make sense of the
   audit events; runs are the index, events are the detail.

Relevant prior decisions:
- ADR-0011 (SHA-256 hash chain — chosen crypto)
- ADR-0013 (Verdict Oracle isolation — sim-only trust band)
- ADR-0019 (zero-cheat boundary — agents cannot import sim internals)
- ADR-0021 (Trust signals from real-network sources — verify endpoint
  is the source for Signal #5)
- ADR-0023 (Iter 6 agent runtime — HITL audit double-write inside one
  Postgres transaction)

## Decision

Add four read routes to the Agents process under `/agents/...`:

```
GET /agents/audit/events
GET /agents/audit/verify
GET /agents/runs
GET /agents/runs/{run_id}
```

Together they cover "what happened, can I trust the record, what
agents ran, and what was their detail". Each is described below.

### 1. `GET /agents/audit/events` — paginated chain read

```
GET /agents/audit/events
    ?situation_id=<uuid>      # optional filter
    &event_type=<EVENT>       # optional repeatable filter
    &after_seq=<int>          # cursor (start strictly above this seq)
    &limit=<int>              # default 100, max 500
```

Returns:

```json
{
  "items": [
    {
      "seq": 1234,
      "prev_hash": "…",
      "this_hash": "…",
      "event_type": "AGENT_COMPLETED",
      "tenant_id": "default",
      "situation_id": "…",
      "agent": "troubleshooting",
      "actor": null,
      "payload": { "confidence": 0.84, "diagnosis_id": "…" },
      "recorded_at": "2026-06-01T12:34:56+00:00"
    }
    /* … */
  ],
  "next_cursor": 1334,
  "has_more": true
}
```

Fields are a 1:1 projection of `src/agents/audit/chain.py:AuditRow`
(seq, prev_hash, this_hash, event_type, tenant_id, situation_id, agent,
actor, payload, recorded_at_iso). The handler reads from
`audit_chain` ordered by `seq ASC`, applies filters in WHERE, and
returns at most `limit` rows.

**Cursor pagination, not OFFSET.** The chain is append-only and `seq`
is monotone; `WHERE seq > :after_seq ORDER BY seq ASC LIMIT :n` is
both correct and index-friendly. OFFSET pagination would degrade
linearly as the chain grows past tens of thousands of rows.

**Tenant scoping.** The route filters on the caller's tenant_id (taken
from the session, never from the query string — per
`04-tenant_propagation.md`); cross-tenant reads are silently filtered
out, not 403'd, to avoid leaking tenant existence via error codes.

### 2. `GET /agents/audit/verify` — full-chain integrity check

```
GET /agents/audit/verify
    ?from_seq=<int>           # optional, default 1
    &to_seq=<int>             # optional, default = chain head
```

Returns:

```json
{
  "ok": true,
  "total_rows": 4271,
  "first_break_at_seq": null,
  "verified_through_seq": 4271,
  "verified_at": "2026-06-01T12:35:00+00:00"
}
```

Or, on a broken chain:

```json
{
  "ok": false,
  "total_rows": 4271,
  "first_break_at_seq": 3812,
  "verified_through_seq": 3811,
  "verified_at": "2026-06-01T12:35:00+00:00"
}
```

The implementation wraps `src/agents/audit/verifier.py:verify()` — the
existing `VerifyResult` dataclass already returns `ok` +
`total_rows` + `first_break_at_seq` exactly as the JSON shape above
needs. The route adds the `verified_through_seq` (= `first_break_at_seq
- 1` on break, else `total_rows`) and `verified_at` timestamp.

**This endpoint is the operator-visible source of truth for Trust
Signal #5** (per ADR-0021 § audit-chain integrity status). The trust
panel reads this route on Trust panel open + on a 60s cadence;
`ok = true` paints the dot green, `ok = false` paints it red and
surfaces `first_break_at_seq` as the diagnostic hook. The fixture
fallback in `ui/src/hooks/useAudit.ts:useVerify()` is removed on the
day this route ships.

**Cost guardrail.** A full-chain verify on a 100k-row chain takes
~200ms on commodity hardware (SHA-256 hash recompute per row;
`tests/agents/test_audit_chain_latency.py` baselines this). Beyond a
few hundred thousand rows the verifier should accept the
`from_seq`/`to_seq` arguments and the trust panel should call with the
last-1000-row window only, with a slower full-chain pass on a 24h
cadence. The window-vs-full tradeoff is out of scope for the Iter 7
landing but is the documented escape hatch.

### 3. `GET /agents/runs` — paginated agent-run index

```
GET /agents/runs
    ?situation_id=<uuid>      # optional filter
    &agent=<name>             # optional filter
    &status=<state>           # optional repeatable
    &after_started_at=<ts>    # cursor
    &limit=<int>              # default 50, max 200
```

Returns:

```json
{
  "items": [
    {
      "run_id": "…",
      "agent": "troubleshooting",
      "situation_id": "…",
      "status": "completed",
      "started_at": "2026-06-01T12:30:00+00:00",
      "finished_at": "2026-06-01T12:30:12+00:00",
      "duration_ms": 12000,
      "reasoning_mode": "deep",
      "summary": {
        "tool_calls": 14,
        "llm_calls": 3,
        "confidence": 0.84,
        "diagnosis_id": "…"
      }
    }
    /* … */
  ],
  "next_cursor": "2026-06-01T12:25:00+00:00",
  "has_more": true
}
```

The `agent_runs` table (Iter 6 — Postgres) already persists run_id,
agent, situation_id, status, started_at, finished_at, reasoning_mode,
and a `summary JSONB` blob the orchestrator writes on completion. The
route is a thin projection.

**Cursor on `started_at`, not `seq`,** because runs are not chain
elements — they are independently ordered observations. Ties on
`started_at` (rare; sub-millisecond clock granularity) are broken by
`run_id` lexicographic order.

### 4. `GET /agents/runs/{run_id}` — single run detail

```
GET /agents/runs/{run_id}
```

Returns the full run record:

```json
{
  "run_id": "…",
  "agent": "troubleshooting",
  "situation_id": "…",
  "status": "completed",
  "started_at": "…",
  "finished_at": "…",
  "reasoning_mode": "deep",
  "scope_devices": ["EDGE-PAR-01", "CORE-LON-02"],
  "routing_mode": "isis",
  "input": { /* agent input schema instance */ },
  "output": { /* agent output, including final_output Markdown */ },
  "tool_calls": [
    {
      "seq": 12,
      "tool": "twin.shortest_path",
      "args": { /* … */ },
      "result_preview": "… (truncated to 2 KB)",
      "duration_ms": 84
    }
    /* … */
  ],
  "llm_calls": [
    {
      "seq": 1,
      "model": "claude-opus-4-7",
      "prompt_tokens": 4321,
      "completion_tokens": 678,
      "duration_ms": 2400
    }
    /* … */
  ],
  "audit_seq_range": [4112, 4214]
}
```

The route reads `agent_runs` + joins `agent_tool_calls` and
`agent_llm_calls` (Iter 6 Postgres) filtered to the run_id. The
`audit_seq_range` is computed as `MIN(seq), MAX(seq)` over
`audit_chain` rows whose payload references the run_id — it gives the
operator a single click-through into the audit-events filter UI
(`/audit?from_seq=4112&to_seq=4214`).

**Result size cap.** Tool-call results can be large (full topology
queries). The route truncates each `result_preview` at 2 KB and adds
a `result_truncated: true` flag when truncation occurred; the full
result lives in `audit_chain.payload` for the same seq, available via
the audit-events route.

### 5. Zero-cheat-safe by construction — why the surface doesn't violate ADR-0019

This is the load-bearing argument. The audit chain holds **only**
these fields per `src/agents/audit/chain.py:67-77`:

- `seq` (integer, monotone)
- `prev_hash` (SHA-256 hex of prior row)
- `this_hash` (SHA-256 hex of this row's material)
- `event_type` (enum from `src/agents/audit/events.py` — 37 values,
  none reference fault state)
- `tenant_id`
- `situation_id` (UUID — opaque correlation token)
- `agent` (agent name string)
- `actor` (operator identifier string)
- `payload` (JSON — agent-generated content, NOT sim-side fault truth)
- `recorded_at` (timestamp)

None of these are `fault_id`, `is_faulty`, `active_fault`,
`fault_label`, or derived from `Device._Device__active_fault`. The
zero-cheat-test (`tests/sim/test_zero_cheat.py`) and the import guard
(`tests/sim/test_internal_truth.py`) already pass against the Iter 6
agents code — adding read routes that project these same fields does
not introduce any new sim-internal dependency.

The `payload` field is agent-generated. Agents never call
`src.sim.internal_truth`, `src.sim.scenarios.engine`,
`src.sim.device_registry`, or `_ActiveFault` (per
ADR-0019 + parametrised `tests/sim/test_zero_cheat.py`). Therefore
payloads cannot contain fault truth even by accident; the worst an
agent can write is a *hypothesis* about fault truth, which is
explicitly an operator-visible reasoning artifact, not the sim's
ground truth.

The verify endpoint reads `audit_chain` and recomputes SHA-256s; it
imports nothing from `src.sim.*`. The runs endpoint reads
`agent_runs` (agents-process Postgres tables); it imports nothing from
`src.sim.*`. Both endpoints are tenant-scoped at the SQL level.

**The pre-merge check** (per CLAUDE.md § Zero-cheat boundary):
- Routes expose `fault_id` / `is_faulty` / `active_fault` /
  `fault_label`? **No.**
- Files import `src.sim.internal_truth` / `src.sim.scenarios.engine` /
  `src.sim.device_registry` / `_ActiveFault`? **No.**
- Config references `/sim/internal-truth/*` or `/sim/faults/active`?
  **No.**

All three checks pass. The surface ships.

### 6. Hash-chain literature alignment

The verify-on-read pattern (recompute every hash from genesis, return
first break) is the standard tamper-evidence read for SHA-256-linked
append-only logs. The pattern is described in:

- Schneier, B. (1996). *Applied Cryptography*, 2nd ed., chapter 7
  (hash functions in cryptographic protocols — § 7.4 "Hash Chains").
  The chain construction (`H(prev_hash || event)`) and the
  forward-walking verifier are the canonical pair.
- Haber, S. & Stornetta, W.S. (1991). "How to Time-Stamp a Digital
  Document". *Journal of Cryptology* 3(2):99-111. The original
  hash-chain time-stamping construction; our verifier is the read-side
  of the same scheme.
- RFC 9162 — "Certificate Transparency Version 2.0" (Laurie et al.,
  2021). The CT log is a Merkle-tree generalisation of the same
  append-only-with-tamper-evidence requirement; § 2.1 "Merkle Hash
  Trees" describes the verify-by-recompute pattern that ours
  implements at lower complexity (linear chain, not tree).

Netgraph's chain is linear (not Merkle), which is the simpler choice
that ADR-0011 already justifies for the write rate this product
sees. The verify endpoint is the linear analogue of CT's audit-path
verification: walk the structure, recompute, return the first
inconsistency.

### 7. Response-shape stability

These four routes are **operator-UI public API** — Side-B's
Diagnostics + Audit shells code against them. Breaking the shape
breaks the UI. The contract is:

- Field additions are additive (new fields can appear; clients must
  ignore unknown fields).
- Field renames or removals require a versioned route
  (`/agents/audit/events_v2`) and a deprecation window of ≥ 1
  iteration.
- `seq` is the chain's stable identity; reuse is forbidden. The chain
  is append-only at the database level (UNIQUE constraint on `seq`).
- Pagination cursors are opaque tokens from the client's perspective
  (the doc shape `int` for `next_cursor` on the events route is the
  current shape; the route may switch to base64-opaque cursors later
  without breaking clients that round-trip the value).

## Alternatives considered

| Alternative | Why rejected |
|---|---|
| **OFFSET pagination** | Degrades linearly with chain size; an operator paging deep into history would stall the database. The append-only `seq` admits cheap cursor pagination directly. |
| **Single combined `/agents/audit` endpoint that returns events + verify result + run summary** | Conflates three different cadences: events are paginated reads, verify is an expensive recompute (200ms on 100k rows), run history is a different ordering. Folding them forces the slowest path on every call. |
| **Verify endpoint runs the recompute server-side on every call (no caching)** | Acceptable up to ~100k rows. Beyond that, a result cache keyed on chain head hash would help, but for the corpus sizes we see now this is premature optimisation. The window-arg escape hatch (`from_seq`/`to_seq`) is the documented growth path. |
| **Expose runs without `tool_calls` + `llm_calls` detail (operator drills into audit events instead)** | Removes the single most useful column on the Diagnostics tab — what tools the agent actually called. Without it, the operator has to cross-reference the audit-events feed by hand. The 2 KB result_preview cap keeps the response shape bounded. |
| **Server-Sent Events stream of audit rows** | Useful for the live "tail the audit chain" UX, but doesn't replace the paginated history read. The history read is the primary surface; live tail can be added later as `/agents/audit/stream` without changing this ADR. |
| **Return raw `payload` JSON in run detail without truncation** | Tool-call results can be hundreds of KB (full topology snapshot, full RAG retrieval); a single run with 30 such calls would push the response past 10 MB. The 2 KB preview + click-through to audit-events keeps the run detail snappy. |
| **Expose the verify endpoint to non-operator roles (read-only public)** | The verify result is an integrity signal about a tenant's audit chain. Cross-tenant visibility would leak chain-rate metadata. Same tenant-scoping rule as the events route. |
| **Skip the runs endpoints; operator reads audit events only** | Loses the run-level summary (status, duration, tool/LLM call counts) that makes the audit feed legible. Events without their parent run are 37 disconnected event types; the run is the unit operators reason about. |
| **Return a Merkle proof instead of a recompute result** | Would require restructuring the chain to a Merkle tree; ADR-0011 explicitly chose linear chain for the write rate. The recompute approach is correct for linear chains and matches what `verify()` already does. |

## Consequences

**Positive**

- Trust Signal #5 has a real source of truth, not a fixture. The
  trust panel becomes honest about audit-chain integrity.
- Diagnostics and Audit tabs land their Iter 8 promises on the live
  backend; Side-B can delete the fixture fallback in
  `useAudit()`/`useDiagnosis()` once these routes are live.
- Pagination is cursor-based, so the read cost stays flat as the
  chain grows. The verify cost is linear in chain length, but the
  growth path (window-arg + cached head verification) is documented.
- The zero-cheat boundary remains intact — no field in the read
  surface is derivable from `_Device__active_fault` or any sim-truth
  source.
- Operators can answer "what happened" + "is the record trustworthy"
  + "which agent did it" + "what did that agent see and do" without
  leaving the operator UI.

**Negative**

- Full-chain verify cost grows linearly in chain size. Mitigation:
  window args + cached head-hash verification once the chain crosses
  ~500k rows.
- Each new event type added to `src/agents/audit/events.py` becomes a
  potential filter value on the events route. The route must reject
  unknown `event_type` filters with 400 so a typo doesn't silently
  match nothing; tests assert this.
- `payload` is JSON-typed and can hold arbitrary agent content. The
  shape is not schema-versioned. Mitigation: agent post-validate
  hooks (ADR-0023 § 1) keep the agent-side schema stable; payload
  consumers should treat unknown keys as optional.
- Side-B's `useAudit()` already POSTs against the verify route's
  GET shape with a fallback; once the live route ships, the fallback
  must be removed in the same operator-side patch or trust-panel
  green/red could mis-paint. Tracked as an Iter 7.8 → Iter 8.x
  coordination item.

## Reversibility

**High.**

- All four routes are *additive* — adding them doesn't change any
  existing write path or table. Reverting any one is a route
  deletion; the data is untouched.
- The verify route is a thin wrapper over the existing
  `verifier.verify()`; reverting is removing the route declaration.
- The events route reads a read-only projection of an existing table;
  reverting is removing the route declaration and the trust panel
  falls back to the fixture (which Side-B already has tested).
- Pagination cursor format is forward-compatible: integer cursors
  today, opaque tokens tomorrow, with the client round-tripping the
  value either way.
- If the response shapes need a breaking change, the versioned-route
  rule applies (`/agents/audit/events_v2`); the v1 surface stays up
  through the deprecation window.

The only irreversible step would be deleting audit rows or changing
the `seq` invariant — neither is in scope here, and ADR-0011 already
forbids them.

## References

- `docs_netgraph/00-iteration_status.md` § Iter 7 (Iter 7.8 work
  pending: agent run/audit endpoints — this ADR's subject)
- `docs_netgraph/00-project_requirements.md:162` (NF5.4 — Hash chain
  provides tamper evidence)
- `src/agents/audit/chain.py` (AuditRow projection — fields exposed
  by `GET /agents/audit/events`)
- `src/agents/audit/verifier.py` (`verify()` — wrapped by
  `GET /agents/audit/verify`)
- `src/agents/audit/events.py` (event-type enum — filter-value
  surface)
- `src/agents/approval/routes.py` (writes APPROVAL_REQUESTED,
  APPROVAL_GRANTED, APPROVAL_DENIED, HUMAN_APPROVAL — observed by
  the read routes)
- `ui/src/hooks/useAudit.ts` (Side-B's current fixture-fallback;
  removes the fallback on this route's landing)
- ADR-0011 (SHA-256 hash chain — crypto choice + linear-not-Merkle
  rationale)
- ADR-0013 (Verdict Oracle isolation — separate trust band)
- ADR-0019 (zero-cheat boundary — full pre-merge checklist that
  this ADR walks through in § 5)
- ADR-0021 § "Audit-chain integrity status" — Trust Signal #5; this
  ADR's verify route is its source of truth
- ADR-0023 § "HITL audit double-write" — explains why the audit and
  plan stores are in lockstep, which the run-detail route relies on
- Schneier, B. (1996). *Applied Cryptography*, 2nd ed., chapter 7
  (§ 7.4 "Hash Chains" — chain construction + forward verifier)
- Haber, S. & Stornetta, W.S. (1991). "How to Time-Stamp a Digital
  Document". *Journal of Cryptology* 3(2):99-111. Original
  hash-chain timestamping.
- RFC 9162 — "Certificate Transparency Version 2.0" (Laurie, Messeri,
  Stradling, 2021). § 2.1 Merkle Hash Trees — verify-by-recompute
  pattern that the linear chain implements at lower complexity.
