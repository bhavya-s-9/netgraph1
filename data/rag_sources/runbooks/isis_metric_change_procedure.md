---
title: ISIS Metric Change Procedure
source_type: runbook
slug: isis-metric-change-procedure
version: 1.0
last_reviewed: 2026-05-27
applicable_vendors: [cisco_iosxr, nokia_sros, juniper_junos, huawei_vrp]
applicable_intents: [correct_isis_metric, traffic_failover]
fault_categories: [L3 Routing]
authoritative: high
references: ["ISO 10589", "RFC 1142"]
---

# ISIS Metric Change Procedure

## When to change ISIS metrics

- **Traffic engineering** — shift traffic off a congested or scheduled-maintenance link
- **Recover from misconfiguration** — restore the canonical metric for a link that was set wrong
- **Fast failover** — pre-empt a fibre cut by bumping metric high before the cut occurs (rare)

## Procedure

1. Determine the current metric on the interface
2. Verify alternate path: `twin.get_alternates(device, interface)` must return ≥ 1
3. Verify alternate path capacity: `alternate_path.spare_capacity_gbps >= rerouted_traffic_gbps`
4. Verify no loops: deterministic path engine reports no resulting cycle
5. Apply the new metric — wide metric (`metric 16777214`) effectively removes the link from path computation
6. Confirm SPF runs and traffic shifts (counter check on alternate, drop on original)

## Reversal

`correct_isis_metric` reverse intent restores the prior metric. Snapshot captured before forward action.

## Common pitfalls

- Forgetting `level-1` vs `level-2` distinction — wrong level affects the wrong topology slice
- Forgetting OSPF cost = ISIS metric in this build — changing one without the other causes inconsistent shortest paths in dual-IGP scenarios
- Setting metric to max on the last remaining path to a device — black-holes traffic; safety gate catches this

## Special cases

- Link with active 5G N3 / URLLC slice traffic: low-latency requirement may not survive reroute; reroute requires URLLC-safe alternate path
