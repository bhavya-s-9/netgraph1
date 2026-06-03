---
title: Rollback Procedure
source_type: sop
authoritative: high
---

# Rollback Procedure

A rollback is the recovery action when a NAPI execution fails or produces unexpected results.

## When to roll back

- Confirmation poll timed out (`TWIN_RECONVERGED` did not fire within SLA)
- Operator observes immediate adverse effect (customer reports outage)
- Safety check fails at execution time (post-approval re-check)

## Steps

1. NAPI captures the rollback intent from the original plan's `reversal_intent` field
2. Reversal-specific commands generated using the pre-execution snapshot
3. Defense-in-depth safety check runs (rollback is itself an action; preconditions must hold)
4. Operator approval required for rollback (separate plan_id)
5. NAPI executes the reversal
6. Confirmation poll runs again — twin must reconverge to pre-execution state

## Non-rollbackable intents

Some intents are inherently non-reversible:
- `clear_bgp_neighbor` (the session re-established; no "un-clear")
- `clear_ospf_process` (same)
- `enable_amf_overload_control` (irreversible after activation; release via `clear_amf_overload_control`)

For these, rollback means: do nothing, escalate, investigate the original failure.

## Audit

Rollback events recorded as `ROLLBACK` in audit chain with:
- Original plan_id
- Reversal plan_id
- Reason (confirmation_timeout / safety_recheck_failed / operator_initiated)
- Rollback outcome (success / failed)
