---
title: Incident Escalation Policy
source_type: sop
authoritative: high
---

# Incident Escalation Policy

Defines the severity classification, target response/resolution times, and the team routing for a Situation that cannot be auto-closed or requires human attention beyond HITL approval.

## Severity classes

| Class | Definition | Typical examples |
|---|---|---|
| **P1** | Service outage affecting ≥ 1 SLA-Gold customer OR > 5% of total subscribers OR a 5G core function down | Backbone link loss with no alternate, AMF instance down, BGP isolation |
| **P2** | Significant degradation; no full outage but SLA at risk within 1 hour | Capacity headroom < 10%, secondary path lost, OSPF area instability |
| **P3** | Degradation contained; redundancy still present | Single LSP down with backup active, drift on non-critical config, single transient flap |
| **P4** | Informational; no immediate impact | Predicted alarm > 24h ahead, low-confidence Situation pending review |

## Target response and resolution

| Class | Acknowledge | Resolve / mitigated |
|---|---|---|
| P1 | ≤ 5 min | ≤ 60 min |
| P2 | ≤ 15 min | ≤ 4 h |
| P3 | ≤ 4 h | ≤ 1 business day |
| P4 | ≤ 1 business day | best-effort |

## Routing

| Class | Primary owner | Escalate after |
|---|---|---|
| P1 | NOC L2 on-call | 15 min unack → NOC manager + Network Engineering |
| P2 | NOC L1 | 30 min unack → NOC L2 |
| P3 | NOC L1 | end-of-shift handoff |
| P4 | Ticket queue | weekly review |

## When the platform escalates automatically

A Situation moves to `ESCALATED` and notifies on-call when:

1. Safety gate blocks the proposed plan (no safe path)
2. HITL approval pending > P-class ack window
3. NAPI execution failed twice
4. Confirmation poll timed out and rollback also failed
5. Operator explicitly clicks "Deny — escalate"

Escalation records the reason, the current Situation state, and the diagnostic chain so the on-call engineer has full context immediately.

## On-call schedule integration

Deferred to v1.1 — for v1, escalation notifications go to a single configured email address (`OPERATOR_ESCALATION_EMAIL` in `.env`).

## SLA tracking

Each Situation records: detected_at, acknowledged_at, mitigated_at, closed_at. P1/P2 misses are weekly-reviewed in NOC retros.
