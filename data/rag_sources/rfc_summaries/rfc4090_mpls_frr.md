---
title: MPLS Fast Reroute (RFC 4090) operator summary
source_type: rfc
applicable_vendors: [cisco_iosxr, nokia_sros, juniper_junos]
fault_categories: [MPLS]
authoritative: high
url: https://www.rfc-editor.org/rfc/rfc4090
---

# MPLS Fast Reroute — operator summary

Pre-signalled backup tunnels protect MPLS LSPs against link or node failure. Target convergence ≤ 50 ms — much faster than waiting for IGP reconvergence + LSP re-signal.

## Protection modes

- **Link protection** — backup routes around a single failed link
- **Node protection** — backup routes around a failed router (skips the next-next-hop link too)
- **Path protection** — separate end-to-end LSP held in standby

## Backup signalling flavours

- **One-to-one (RFC 4090 §3)** — per-protected-LSP detour. Each protected LSP has its own backup.
- **Facility / bypass (RFC 4090 §4)** — one bypass tunnel protects many LSPs sharing the same Point of Local Repair (PLR).

## Trigger conditions

PLR detects failure via:
- Local interface down (immediate)
- BFD session loss (sub-second)
- RSVP Hello timeout (slow — only as last resort)

On trigger:
1. PLR splices traffic onto the bypass tunnel within milliseconds
2. PathErr propagates upstream
3. Head-end initiates global re-optimisation, eventually replacing the FRR-detoured LSP with a normal LSP on the new topology

## Common operator issues

- **Backup not activating** — backup tunnel state is `Down`, often due to backup LSP itself depending on the failed link
- **Backup activates but congests** — bypass tunnel undersized for the protected traffic
- **No backup configured** — affected LSPs simply re-signal (no fast convergence)
- **Backup never deactivates** — head-end re-optimisation didn't run (operator must force `re_signal_lsp`)

## Operator actions

- `verify_frr_state` — read-only check of bypass tunnels per device
- `swap_to_backup_tunnel <lsp>` — manual activation
- `restore_primary_tunnel <lsp>` — reverse after primary recovers

## Notes

FRR protection is only as good as the bypass tunnel's diversity. Bypass following the same physical path as the primary defeats the purpose. Periodic FRR-readiness audits (verify bypass paths don't share SRLG with primaries) catch this.
