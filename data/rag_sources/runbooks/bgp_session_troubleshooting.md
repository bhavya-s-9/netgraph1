---
title: BGP Session Troubleshooting Runbook
source_type: runbook
slug: bgp-session-troubleshooting
version: 1.0
last_reviewed: 2026-05-27
applicable_vendors: [cisco_iosxe, cisco_iosxr, nokia_sros, juniper_junos, huawei_vrp]
applicable_intents: [clear_bgp_neighbor, apply_bgp_dampening, unsuppress_bgp_prefix]
fault_categories: [L3 Routing]
authoritative: high
references: ["RFC 4271", "RFC 2439"]
---

# BGP Session Troubleshooting

## Symptoms

- `bgp_session_drop` (state Established → Idle)
- `bgp_flap` (rapid Idle/Established cycling)
- `bgp_route_dampening` (prefixes from a peer suppressed)
- Routing table churn downstream

## Diagnosis sequence

1. Identify the peer IP and the local device
2. Pull recent BGP state changes for that peer (last 15 minutes)
3. Distinguish:
   - **Hold-timer expiry** — peer unreachable; check L1/L2 first
   - **Notification received** — peer terminated cleanly; check peer-side logs
   - **Open failure** — config mismatch (AS number, family, capability)
   - **Damping** — flap penalty exceeded local threshold
4. Check peer's AS number and local AS match what's configured
5. If multiple sessions on the same device are flapping simultaneously: investigate device CPU/memory or upstream issue, not BGP-specific

## Recommended action

- **Stuck-Idle session with intact L1/L2**: `clear_bgp_neighbor` (soft reset preferred)
- **Repeated flaps**: `apply_bgp_dampening` with reasonable parameters (half-life 900s, suppress 2000, reuse 750, max-suppress 3600)
- **Dampened prefix that's now stable**: `unsuppress_bgp_prefix`

## Preconditions

- Peer device is reachable
- Local device is healthy (CPU < 85%, no memory exhaustion)
- Not in maintenance window
- No active situations on neighbour devices

## Reversal

- `clear_bgp_neighbor` is self-reverting (the session re-establishes)
- `apply_bgp_dampening` reversed by `remove_bgp_dampening`

## Special cases

- iBGP route-reflector clients require special attention — clearing a session can cause client-wide reconvergence
- For full-table peers (≥ 100k prefixes): use `soft` reset always; hard reset triggers heavy reconvergence
- BGP hijack suspected: see `runbooks/bgp_hijack_response.md`
