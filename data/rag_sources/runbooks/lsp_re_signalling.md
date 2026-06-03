---
title: MPLS LSP Re-Signalling
source_type: runbook
slug: lsp-re-signalling
version: 1.0
last_reviewed: 2026-05-27
applicable_vendors: [cisco_iosxr, nokia_sros, juniper_junos]
applicable_intents: [re_signal_lsp, swap_to_backup_tunnel]
fault_categories: [MPLS]
authoritative: high
references: ["RFC 3209", "RFC 4090"]
---

# MPLS LSP Re-Signalling

## Symptoms

- `lsp_down` — single LSP failure
- `rsvp_session_fail` — signalling-layer failure
- `te_tunnel_reoptimization` — routine path recompute event

## Diagnosis sequence

1. Identify the LSP by name (e.g. `te-tunnel-PAR-FRA-01`)
2. Check head-end device: who initiates the LSP?
3. Check explicit-route object (ERO) — does it traverse a failed link?
4. Check backup configuration — is FRR (Fast Reroute) configured? Did backup activate?

## Recommended action

- **LSP Down with backup configured and Up**: `swap_to_backup_tunnel`
- **LSP Down with no backup or backup also Down**: `re_signal_lsp` — force re-signal with new path
- **Reoptimisation event (low severity)**: typically informational; only act if causing congestion

## Preconditions

- Head-end device is healthy
- For `swap_to_backup_tunnel`: backup tunnel state must be Up
- For `re_signal_lsp`: alternate path must be physically available

## Reversal

- `swap_to_backup_tunnel` reverses to primary via `restore_primary_tunnel` (when primary recovers)
- `re_signal_lsp` is one-shot; no reversal beyond next reoptimisation

## Special cases

- LSP carrying URLLC slice traffic: latency-sensitive — confirm new path satisfies slice SLA
- Multiple LSPs sharing a link: bulk failure expected if the link is gone — proceed in priority order
