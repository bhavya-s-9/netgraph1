---
title: Maintenance Window Creation
source_type: runbook
slug: maintenance-window-creation
version: 1.0
last_reviewed: 2026-05-27
applicable_intents: []
authoritative: high
---

# Maintenance Window Creation

## Purpose

A maintenance window declares a time range during which specified devices may be subject to operator-driven disruption (firmware upgrade, config push, hardware replacement). Inside a window, safety constraints relax for the listed devices: agents won't auto-reroute or restart processes on these devices without operator override.

## Window definition

Each window has:
- Name
- Device glob (e.g. `PE-FRA-*`, `BBP-LON-0[1-3]`)
- Start time (UTC) — operator picks site-local time, UI converts
- End time
- Reason (free text, ≥ 20 chars)
- Created-by operator

## Process

1. Click "Schedule maintenance" on Operations tab
2. Fill modal: name, glob, start/end (site-local), reason
3. UI converts site-local time to UTC, validates non-overlap with prior windows
4. POST `/maintenance/windows`
5. Audit `MAINTENANCE_WINDOW_SCHEDULED`

## Effect during the window

- Safety constraint `device.in_maintenance_window` returns true for matching devices
- Most intents become safety-blocked unless explicit override
- Customer Ops Agent suppresses non-critical notifications for impacted customers (only critical events fire)
- Operations tab badges matching devices with `[MW]`
- Map tab shows clock icon

## Cancellation / extension

- `DELETE /maintenance/windows/<id>` to cancel
- `PATCH /maintenance/windows/<id>` to extend (operator can shift end-time later only — never earlier without explicit confirmation)
- Audit each modification

## Best practices

- Schedule windows during low-traffic periods per site timezone
- Notify affected customers 24h in advance (Customer Ops Agent template available)
- Test the change at one device first if rolling out fleet-wide
- Keep windows tight — broad windows reduce alarm signal quality
