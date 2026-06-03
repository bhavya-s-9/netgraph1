---
title: IS-IS (ISO 10589 / RFC 1142) operator summary
source_type: rfc
applicable_vendors: [cisco_iosxr, nokia_sros, juniper_junos, huawei_vrp]
fault_categories: [L3 Routing]
authoritative: high
url: https://www.rfc-editor.org/rfc/rfc1142
---

# IS-IS — operator summary

Link-state IGP. CLNP-encapsulated (not IP). Two-level hierarchy: Level 1 (intra-area) and Level 2 (inter-area / backbone).

## System identity

Each router has a NET (Network Entity Title), e.g. `49.0001.1921.6800.1001.00`. The middle six bytes are the System ID — must be unique within the routing domain.

## Adjacency states

Down → Init → Up

- **Down**: no neighbour seen
- **Init**: hello received but not yet acknowledged
- **Up**: bidirectional adjacency confirmed

Hello-interval default 10s for broadcast, 3s for point-to-point. Hold-time = 3× hello-interval. Wrong level (L1 vs L2) or mismatched area on L1 → no adjacency forms.

## Metrics

- Default metric: 6-bit (max 63) — legacy "narrow" metrics
- Wide metrics: 24-bit (RFC 5305) — required for any modern deployment, allows up to 16777215
- Special "wide metric infinity" = 16777214 — effectively excludes link from SPF without removing config

## TLVs commonly inspected

- TLV 22 (Extended IS Reachability) — wide-metric neighbours
- TLV 135 (Extended IP Reachability) — IPv4 prefixes
- TLV 236/237 — IPv6 reachability (multi-topology)
- TLV 242 — Router Capability

## Common operator issues

- **Adjacency stuck Init** → one-way hellos (filter, MTU mismatch). MTU is critical — IS-IS uses padded hellos by default
- **Area mismatch on L1** → L1 adjacency rejected; L2 may still form
- **Authentication mismatch** → TLV 10 (auth) check fails silently in some vendors; check both ends
- **Metric mismatch (narrow vs wide)** → SPF inconsistency, traffic black-holes possible
- **System ID collision** → LSDB corruption; one router disappears from SPF

## Operator actions

- `clear_isis_neighbor <system-id>` — bounce one adjacency
- `correct_isis_metric <interface> <new>` — traffic engineer
- `clear_isis_process` — last resort; full LSDB resync

## Notes specific to this deployment

OSPF cost and IS-IS metric kept aligned per [01-network_plan.md](../../../docs_netgraph/01-network_plan.md). Changing one without the other produces inconsistent SPF results in dual-IGP zones.
