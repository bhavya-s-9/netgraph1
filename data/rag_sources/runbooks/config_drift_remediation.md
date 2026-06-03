---
title: Config Drift Remediation
source_type: runbook
slug: config-drift-remediation
version: 1.0
last_reviewed: 2026-05-27
applicable_vendors: [cisco_iosxe, cisco_iosxr, nokia_sros, juniper_junos, huawei_vrp]
applicable_intents: [rollback_to_golden]
fault_categories: [Configuration]
authoritative: high
---

# Config Drift Remediation

## Symptoms

- `config_drift` — running config differs from last-known-good snapshot
- `unauthorized_config_change` — change committed by unexpected user/source

## Diagnosis sequence

1. Identify drift items via Config Management Agent diff
2. Classify each drift item: SAFE / CONCERNING / DANGEROUS
   - **SAFE**: cosmetic, comments, timestamps
   - **CONCERNING**: out-of-policy but not breaking
   - **DANGEROUS**: security or routing-policy violation
3. Determine why drift exists: emergency operator action, scheduled change, or unauthorised access

## Recommended action

- **DANGEROUS drift with no associated change ticket**: `rollback_to_golden` — but first **notify operator** for confirmation given the security implications
- **CONCERNING drift, recent change ticket exists**: accept as new golden (update baseline)
- **SAFE drift**: log only; no action

## Preconditions

- Snapshot exists for the device
- Snapshot is recent (≤ 720 hours by default)
- Snapshot wasn't itself captured during an unauthorised change window

## Reversal

`rollback_to_golden` is itself the recovery action; no reverse (rollback is irreversible in practice — if you regret, restore from a different snapshot).

## Special cases

- ACL changes during active incident response: may be operator-intentional emergency action; do not auto-rollback security-blocking ACLs without explicit operator clearance
- Pending config change in confirmation window: respect the safety net; let `commit confirmed` auto-revert if applicable
