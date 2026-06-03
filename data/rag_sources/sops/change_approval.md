---
title: Change Approval Process
source_type: sop
authoritative: high
---

# Change Approval Process

Every NAPI execution is a change. Changes are classified to determine documentation, approval, and audit requirements.

## Change categories

| Category | Definition | Approval requirement | Documentation |
|---|---|---|---|
| **Pre-approved** | Low-risk, frequently performed, well-understood intents | HITL click only | Auto-captured in audit chain |
| **Standard** | Routine but higher-impact intents | HITL click + ≥ 5-char reason | Change ticket linked; safety gate must pass cleanly |
| **Emergency** | Outage-mitigation actions during active P1/P2 | HITL click + on-call sign-off; post-incident review | Change ticket retroactive (within 24h); incident report |

## Examples per category

### Pre-approved

- `interface_reset` (single port bounce)
- `clear_bgp_neighbor` (soft)
- `clear_ospf_process`
- `acknowledge_alarm`

These are issued continuously; pre-approval avoids friction on routine ops.

### Standard

- `traffic_failover` (ISIS metric change rerouting traffic)
- `correct_isis_metric`
- `re_signal_lsp`
- `apply_bgp_dampening`
- `rollback_to_golden`
- `enable_amf_overload_control` at ≤ 20% reduction

### Emergency

- `blackhole_route` during active DDoS
- `rollback_to_golden` on a device with `unauthorized_config_change` signature
- `enable_amf_overload_control` at > 40% reduction
- `apply_prefix_filter` during route-leak event
- Any intent applied outside the originally proposed Situation context (operator override)

## Operator-initiated overrides

If an agent proposes a Standard plan but the operator wants to override (e.g. apply a different intent or proceed despite a soft safety warning), the operator must:

1. Provide an explicit reason (≥ 20 chars)
2. Confirm via a second HITL click
3. The audit chain records `OPERATOR_OVERRIDE` with both the proposed and chosen plans

## Post-incident review for emergency changes

P1/P2 incidents involving Emergency changes are reviewed in the next weekly NOC retro:

- Was the emergency truly an emergency?
- Did the change resolve the incident, or only mask it?
- Should similar future incidents be handled differently?
- Should any Pre-approved intents be reclassified given what we learned?

## Audit retention

Pre-approved: ≥ 90 days. Standard: ≥ 1 year. Emergency + reviews: ≥ 3 years (regulatory floor).
