---
title: Change Window Creation
source_type: sop
slug: sop-change-window-creation
version: 1.0
last_reviewed: 2026-05-27
authoritative: high
applicable_intents: []
fault_categories: [universal]
references: ["docs_netgraph/05-sla_definition.md § Maintenance windows", "sops/change_approval.md"]
---

# Change Window Creation

> Renamed from `maintenance_window_creation.md` 2026-06-01 to resolve a duplicate-slug
> collision with `runbooks/maintenance_window_creation.md` (see
> `data/rag_sources/AUDIT.md` § 1.2). The runbook documents the operator
> mechanics; this SOP records the *policy* layer — when a change window
> may be declared, who authorises it, how safety constraints relax during it.

## Purpose

A **change window** declares a time range during which specified devices may
be subject to operator-driven disruption — firmware upgrade, config push,
hardware replacement, line-card swap, fibre rework. *Maintenance windows*
are the most common kind. Other kinds: emergency change window (post-incident),
release window (recurring weekly), customer-coordinated window (CPE-side work).

Inside a window, safety constraints relax for the listed devices: agents
won't auto-reroute or restart processes on these devices without operator
override (per `change_approval.md` § Change categories).

## Window definition (data model)

Each window persists in Postgres `change_windows` with:

| Field | Notes |
|---|---|
| `name` | Free text; appears in operator UI badges |
| `device_glob` | e.g. `PE-FRA-*`, `BBP-LON-0[1-3]`; matched against the twin device index |
| `kind` | `maintenance` \| `emergency` \| `release` \| `customer_coord` |
| `start_at` | UTC (operator picks site-local; UI converts) |
| `end_at` | UTC |
| `reason` | ≥ 20 chars |
| `created_by` | Operator identity (carried into audit chain) |
| `change_category` | Inherits from `change_approval.md` § Change categories |

## Process (mirrors `runbooks/maintenance_window_creation.md`)

1. Click "Schedule change" on Operations tab
2. Fill modal: name, glob, kind, start/end (site-local), reason, change category
3. UI converts site-local time to UTC, validates non-overlap with prior
   windows of the same `device_glob`
4. POST `/maintenance/windows`
5. Audit `CHANGE_WINDOW_SCHEDULED` (event-type renamed from
   `MAINTENANCE_WINDOW_SCHEDULED` once Iter 6 audit-chain ships;
   the verifier accepts both for backward compatibility)

## Effect during the window

- Safety constraint `device.in_change_window` returns true for matching
  devices (replaces the older `device.in_maintenance_window` predicate;
  both resolve to the same store query)
- Most intents become safety-blocked unless explicit operator override
- Customer Ops Agent suppresses non-critical notifications for impacted
  customers (only critical events fire); see
  `prompts/customer_ops/v1.md` § Rules
- Operations tab badges matching devices with `[CW]` (was `[MW]` —
  superset symbol)
- Map tab shows the clock icon and the window's `kind` on hover

## Cancellation / extension

- `DELETE /maintenance/windows/<id>` to cancel
- `PATCH /maintenance/windows/<id>` to extend — operator can shift end-time
  later only; shifting earlier requires a second confirmation banner (UX
  guard against premature unfreezes)
- Audit each modification (`CHANGE_WINDOW_CANCELLED`, `CHANGE_WINDOW_EXTENDED`)

## Best practices

- Schedule windows during low-traffic periods per site timezone
- Notify affected customers 24h in advance (Customer Ops Agent template
  available — `outage_initial` adapted with `maintenance` context flag)
- Test the change at one device first if rolling out fleet-wide
- Keep windows tight — broad windows reduce alarm signal quality
- Emergency windows: declare retrospectively if the incident bypassed the
  scheduling step; the audit chain records the gap between incident start
  and window declaration

## Related

- `sops/change_approval.md` — change categories + approval thresholds
- `sops/incident_escalation.md` — escalation paths during an emergency window
- `sops/rollback_procedure.md` — what to do if the change inside the window
  goes sideways
- `runbooks/maintenance_window_creation.md` — operator-side mechanics
