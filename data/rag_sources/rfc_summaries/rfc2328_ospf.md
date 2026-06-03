---
title: OSPFv2 (RFC 2328) operator summary
source_type: rfc
applicable_vendors: [cisco_iosxe, cisco_iosxr, nokia_sros, juniper_junos, huawei_vrp]
fault_categories: [L3 Routing]
authoritative: high
url: https://www.rfc-editor.org/rfc/rfc2328
---

# OSPFv2 — operator summary

Link-state IGP. Areas, LSAs, SPF (Dijkstra). Multicast 224.0.0.5 / 224.0.0.6 on broadcast media.

## Neighbour states

Down → Init → 2-Way → ExStart → Exchange → Loading → Full

Full = adjacency formed; LSDBs synchronised.

## Hello protocol

Hellos every `HelloInterval` (10s default). DeadInterval typically 4×Hello (40s). Mismatched intervals or area config → no adjacency.

## LSAs

- Type 1: Router LSA (intra-area)
- Type 2: Network LSA (broadcast media)
- Type 3: Summary LSA (inter-area)
- Type 4: ASBR Summary
- Type 5: External LSA (external routes)
- Type 7: NSSA External

## Common operator issues

- **Adjacency stuck in ExStart** → DR/BDR election issue
- **One-way adjacency** → MTU mismatch or filter dropping hellos one direction
- **LSA flood storm** → redistribution loop, oscillating route, or peer bug
- **Dead-timer expiry** → peer down or hello suppression

## Operator actions

- `clear_ospf_process <pid>` — restart OSPF; re-flood LSDB
- `ospf_change_cost <interface> <new>` — traffic engineer per interface
- Investigate area config consistency: authentication, area type
