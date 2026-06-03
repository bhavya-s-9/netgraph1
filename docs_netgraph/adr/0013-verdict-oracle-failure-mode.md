# ADR-0013 — Verdict Oracle failure mode

**Status**: Accepted
**Date**: 2026-05-27

---

## Context

The Verdict Oracle is an optional process that grades agent diagnoses against sim ground truth. Wiki promotion depends on a positive verdict (`MATCH` or `HUMAN_APPROVED`).

What happens when the oracle is down, unreachable, or returns errors? Two failure modes to address:

1. **Oracle disabled** (`JUDGE_ENABLED=false`) — already specified in `05-verdict_oracle.md`
2. **Oracle transient failure** — process running but unreachable, slow, returning 5xx, etc.

The reference commercial product uses a different model entirely (SHACL constraints + DigiTwin grounding); no direct parallel. Default to safest behaviour.

## Decision

On Verdict Oracle transient failure:

1. The sim still emits VerdictTickets — they accumulate in the oracle's input queue (in-memory + persistent backup at `data/judge_outbox/`)
2. The wiki promotion path checks `situations.verdict` field; if `NULL` (not yet graded), promotion **stalls** — situation remains in CLOSED state but not promoted
3. Stalled promotions are NOT lost — Wiki Maintainer's `tick.weekly` lint pass re-checks for situations with `verdict != NULL AND wiki_promoted_at IS NULL` and runs promotion retroactively
4. Operator-visible: UI Audit tab shows situations awaiting verdict with badge `[VERDICT PENDING]`
5. If oracle unreachable for > 1 hour: Health strip raises `degraded` for the oracle process and audit `JUDGE_UNREACHABLE` recorded per hour

## Behaviour matrix

| State | Sim behaviour | Wiki promotion | Operator UI |
|---|---|---|---|
| Oracle healthy | Tickets dispatched normally | Promotion runs on closure (verdict !=null) | Normal |
| Oracle disabled (`JUDGE_ENABLED=false`) | No tickets emitted | Promotion uses `HUMAN_APPROVED` only path | "Verdict disabled" badge |
| Oracle unreachable (transient) | Tickets buffered at sim outbox | Promotion stalls per situation | "Verdict pending" badge |
| Oracle returning errors | Tickets retried up to 5× then DLQ'd | Promotion stalls | "Verdict failing" alert |
| Oracle crashed | Same as unreachable | Same | Same |

## Recovery

When oracle returns:

1. Buffered tickets drained from sim outbox
2. For each ticket, oracle fetches diagnosis from Agents, computes verdict, writes to audit chain + situation
3. Wiki Maintainer's lint pass picks up newly-graded situations on next tick.weekly
4. Operator can force-promote via `POST /reasoning/situations/{id}/human-approve` for individual situations if patience exhausted

## Alternatives considered

| Alternative | Why rejected |
|---|---|
| Auto-promote on oracle failure with verdict UNVERIFIED | Wiki picks up unverified knowledge → bias loop |
| Block all situation closures until oracle responds | Operator workflow blocked by an optional process; wrong dependency direction |
| Drop tickets on oracle unreachable | Loses learnable cases |
| Run oracle in-process (same as Agents) | Breaks zero-cheat process boundary |

## Consequences

Positive:
- Promotion fails closed — never auto-promotes with weak signal
- Operator override available via human-approve path
- No data loss — tickets buffered, drained on recovery
- Zero-cheat invariant preserved

Negative:
- Wiki growth stalls when oracle is down — system "learns" less during outage
- Operator must monitor oracle health (Health strip surfaces this)

## Reversibility

Easy. Failure-mode behaviour is in oracle code; changing semantics requires only the oracle's behaviour update.

## References

- `05-verdict_oracle.md` — oracle architecture
- `07-wiki_spec.md` — promotion gates
- `09-operations_runtime.md` — health probes
