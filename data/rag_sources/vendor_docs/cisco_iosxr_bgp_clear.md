---
title: Cisco IOS-XR BGP Clear Operations
source_type: vendor_doc
applicable_vendors: [cisco_iosxr]
applicable_intents: [clear_bgp_neighbor]
fault_categories: [L3 Routing]
authoritative: medium
references:
  - "Cisco IOS XR BGP Configuration Guide, Release 7.10.x § Resetting Neighbors Using BGP Soft Reset"
  - "Cisco IOS XR Routing Command Reference, Release 7.10.x § clear bgp"
---

# Cisco IOS-XR — BGP Clear

## Command

```
clear bgp <af> <neighbor> [soft]
```

`af`: `ipv4 unicast`, `ipv6 unicast`, `vpnv4 unicast`, `l2vpn evpn`, etc.

## Soft vs hard reset

- `soft` reset uses RFC 2918 Route Refresh — no TCP session torn down; routes re-advertised
- Without `soft` (hard reset) — TCP session terminated and re-established; significantly more disruptive

## When to soft-clear

- Inbound policy changed and want to re-apply
- Outbound policy changed and want to re-announce
- Suspected stale state

## When to hard-clear

- Session stuck (Idle, Active) and soft is meaningless
- Suspected control-plane corruption

## Side effects

- Soft: routes briefly invalid; reconverges in seconds for typical peer
- Hard: full TCP teardown; full-table reconverge can take 5-30 seconds with major peers

## Recommended

Always soft first. Hard only if soft doesn't restore healthy state.
