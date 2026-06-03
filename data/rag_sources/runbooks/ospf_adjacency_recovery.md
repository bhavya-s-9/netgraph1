---
title: OSPF Adjacency Recovery Runbook
source_type: runbook
slug: ospf-adjacency-recovery
version: 1.0
last_reviewed: 2026-05-27
applicable_vendors: [cisco_iosxe, cisco_iosxr, nokia_sros, juniper_junos, huawei_vrp]
applicable_intents: [clear_ospf_process]
fault_categories: [L3 Routing]
authoritative: high
references: ["RFC 2328"]
---

# OSPF Adjacency Recovery

## Symptoms

- `ospf_adjacency_loss` (state Full → Down)
- Adjacency dead-timer expiry messages
- LSA flood storm in worst case (`ospf_lsa_storm`)

## Diagnosis sequence

1. Identify the OSPF process ID and the neighbour
2. Verify interface and L1 health — adjacency loss is usually downstream of physical/link issue
3. Check OSPF hello reception — silent failure may indicate one-way connectivity (filter or MTU issue)
4. Check Area config consistency: mismatched authentication, area type, network type all break adjacency formation
5. If LSA storm: check for redistribution loops, route map oscillation, or a misbehaving neighbour

## Recommended action

- **Adjacency Down with L1 healthy and config consistent**: `clear_ospf_process <pid>`
- **LSA storm**: do NOT clear; investigate the source first (likely a redistribution issue or a buggy neighbour)
- **Persistent failure post-clear**: `manual_escalation` for routing-team review

## Preconditions

- Device not in maintenance window
- Other OSPF neighbours stable (don't cascade-disrupt)
- Device CPU < 80%

## Reversal

`clear_ospf_process` is self-reverting (adjacency re-forms; full SPF runs).

## Special cases

- Designated Router (DR) for the segment: clearing the DR triggers DR election + full LSDB resync; brief network instability expected
- Stub area / NSSA: limited route propagation; check stub config matches across all area routers
