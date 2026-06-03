---
title: Juniper Junos commit confirmed
source_type: vendor_doc
applicable_vendors: [juniper_junos]
applicable_intents: [rollback_to_golden]
fault_categories: [Configuration]
authoritative: medium
references:
  - "Junos OS CLI User Guide, 23.2 § Commit a Configuration With Automatic Rollback (commit confirmed)"
  - "Junos OS Administration Library, 23.2 § Configuration Database and Configuration File"
---

# Juniper Junos — `commit confirmed`

A safety net for remote config changes: if the change locks you out, the device auto-reverts to the previous configuration after a timeout.

## Syntax

```
commit confirmed <minutes>
```

Default timeout: 10 minutes. Operator confirms the change is good by issuing a second `commit` (no arguments) before the timer expires.

## Workflow

1. Edit candidate config
2. `commit confirmed 5` — applies the change but starts a 5-minute timer
3. Verify connectivity / desired effect
4. If good: `commit` — makes the change permanent and cancels the timer
5. If bad: do nothing — device auto-rolls back to the previous config

## When to use

- Remote SSH session into a device — any change to the routing engine, firewall filters, or interface config could disconnect the operator
- High-risk changes — ACL updates, OSPF/ISIS area changes, BGP policy overhauls
- Changes during after-hours when an immediate console rescue isn't easy

## When NOT to use

- Local console access — the auto-revert just adds delay
- Bulk automated rollouts where you want fail-fast behaviour
- Inside an existing maintenance script that already has its own rollback logic

## Gotchas

- Forgetting the second `commit` after the change succeeded → auto-revert in the middle of legitimate operation
- Multiple operators on the same device — one operator's `commit` confirms whatever's in candidate, including another operator's pending edits
- `commit confirmed` doesn't roll back state changes outside the candidate config (e.g. `clear bgp neighbor` is immediate, not part of the candidate)

## Related Junos features

- `rollback <n>` — view or restore any of the last 50 commits
- `compare rollback <n>` — diff candidate against a historical revision
- `commit synchronize` — apply config across all routing engines in a redundant pair
