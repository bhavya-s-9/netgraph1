---
title: Huawei VRP Display Commands
source_type: vendor_doc
applicable_vendors: [huawei_vrp]
fault_categories: [universal]
authoritative: medium
references:
  - "Huawei VRP Command Reference V800R013C00 § display command set"
  - "Huawei NetEngine 8000 V800R013C00 Configuration Guide — Basic Configurations § Command Levels"
---

# Huawei VRP — Display Commands

VRP (Versatile Routing Platform) uses `display` where most other vendors use `show`. The semantics are similar but VRP's hierarchy and output formatting differ.

## Common display commands

| Command | Purpose |
|---|---|
| `display interface` | List all interfaces with state, counters, errors |
| `display interface <name>` | Detailed per-interface view |
| `display ip routing-table` | Active routing table |
| `display bgp peer` | BGP neighbour summary |
| `display bgp peer <ip> verbose` | Single peer in detail |
| `display ospf peer` | OSPF neighbour summary |
| `display isis peer` | IS-IS adjacency summary |
| `display mpls ldp peer` | LDP session state |
| `display mpls lsp` | Active LSPs |
| `display device` | Chassis and module inventory |
| `display memory-usage` | Per-board memory utilisation |
| `display cpu-usage` | Per-board CPU utilisation, with history |
| `display version` | Hardware + software versions |
| `display alarm active` | Currently raised alarms |
| `display logbuffer` | Local syslog ring buffer |

## Show-vs-edit semantics

- VRP modes: `<user>`, `[user]` (system view), `[user-interface-X]` (sub-view)
- `display` works in any mode
- Config edits require entering the relevant view: `system-view` → `interface GigabitEthernet0/0/1`
- `quit` exits one level; `return` jumps directly to user view
- `commit` not used — changes apply immediately on entering each command (classical behaviour). Newer VRP releases support two-stage commit; legacy assumption is immediate-apply.

## Save vs running

```
save                  # write running to startup config (NVRAM)
display saved-configuration
```

Forgetting `save` after edits means a reboot loses the changes.

## Common operator pitfalls

- Treating VRP like Cisco IOS — `show` works as alias in some VRP versions but not all; prefer `display` for portability
- Forgetting `save` — reload reverts to last-saved config
- Hierarchy navigation — `quit` vs `return` not symmetric; `quit` is one level, `return` is to user view

## Logging into syslog parsing notes

VRP syslog format prefixes facility/severity using Huawei's own scheme, not strict RFC 3164/5424. The ingest normalizer handles this per [01-vendor_grammars_full.md](../../../docs_netgraph/01-vendor_grammars_full.md).
