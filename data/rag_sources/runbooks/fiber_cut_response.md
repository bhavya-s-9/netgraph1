---
title: Fibre Cut Response Runbook
source_type: runbook
slug: fiber-cut-response
version: 1.0
last_reviewed: 2026-05-27
applicable_vendors: [cisco_iosxe, cisco_iosxr, nokia_sros, juniper_junos, huawei_vrp]
applicable_intents: [traffic_failover, manual_escalation]
fault_categories: [Physical]
authoritative: high
references: ["RFC 2863", "ITU-T G.694.1"]
---

# Fibre Cut Response

## Symptoms

- `interface_down` on the affected interface
- `transceiver_low_power` (Rx power drops sharply, often -30 dBm or below)
- Cascade within 1.5 seconds: BGP `Idle`, OSPF `Down`, ISIS `Down` for neighbours over the link
- MPLS LSPs traversing the link transition to `Down`; backup tunnels take over if configured

## Diagnosis sequence

1. Verify interface state from device: confirm `oper_status == DOWN` and `admin_status == UP` (admin-down means operator action, not a cut)
2. Check optical Rx power: a true cut produces `< -30 dBm` Rx; transceiver fault may show similar reading but absent the cascade pattern
3. Check the neighbour device's perspective via Twin: if the neighbour also shows `interface_down` on the matching port → physical layer fault confirmed
4. Identify affected services via `twin.get_impact(device)` and the affected interface

## Recommended action

- **Primary**: `traffic_failover` — bump ISIS metric on the affected interface to push traffic onto the alternate backbone path
- **Required precondition**: alternate path has spare capacity ≥ rerouted traffic, with no resulting loops
- **Secondary**: open field-dispatch ticket for physical repair

## Reversal

After fibre is spliced and link returns: restore ISIS metric to its original value (from `napi_snapshots`). Twin reconverges as link comes up.

## Special cases

- If the link is on a Tier-1 backbone P↔P with no spare alternate capacity: escalate, do not reroute (would congest the alternate)
- If 5G core sites depend on the link: notify Customer Ops Agent for proactive subscriber notification
- Recurrent cuts on the same span (≥ 3 in 30 days): operational review of the fibre route — consider re-routing the service path away from the troubled span

## Audit trail

Every `traffic_failover` execution captures: pre-failover ISIS metric, post-failover metric, alternate path used, customer impact, twin reconvergence time.
