---
title: RSVP-TE (RFC 3209) operator summary
source_type: rfc
applicable_vendors: [cisco_iosxr, nokia_sros, juniper_junos]
fault_categories: [MPLS]
authoritative: high
url: https://www.rfc-editor.org/rfc/rfc3209
---

# RSVP-TE — operator summary

Extensions to RSVP for signalling MPLS Traffic-Engineered LSPs. Distributes MPLS labels along a path and reserves bandwidth.

## Messages

- **Path** — sent head-end → tail-end, follows the ERO
- **Resv** — sent tail-end → head-end, confirms reservation, returns labels
- **PathErr** / **ResvErr** — error notifications
- **PathTear** / **ResvTear** — explicit teardown
- **Hello** — neighbour liveness (optional but commonly enabled)

State maintained per LSP via soft-state refresh (Path/Resv every 30s by default). Refresh reduction (RFC 2961) cuts message rate.

## Key objects

- **ERO** (Explicit Route Object) — sequence of strict/loose hops
- **RRO** (Record Route Object) — actual path taken, useful for diagnostics
- **SESSION_ATTRIBUTE** — affinity bits, priority, FRR flags
- **TSPEC / FLOWSPEC** — bandwidth reservation

## FRR (RFC 4090)

Fast Reroute: pre-signalled backup tunnels protect against link or node failure. Target convergence ≤ 50 ms.

Two flavours:
- **One-to-one** — per-LSP backup
- **Facility (bypass)** — one backup protects many LSPs sharing a link/node

## Common operator issues

- **PathErr "no route"** — IGP path missing or all candidate paths fail CSPF
- **ReservationFailure** — bandwidth oversubscription on a link
- **Frequent reoptimisation** — IGP churn forcing path recompute
- **LSP stuck signalling** — Hello session lost; backup never activates
- **CSPF skips a link** — interface affinity bits don't match SESSION_ATTRIBUTE include/exclude

## Operator actions

- `re_signal_lsp <lsp-name>` — force re-signal with new path computation
- `swap_to_backup_tunnel <lsp-name>` — manual move to pre-signalled backup
- `restore_primary_tunnel <lsp-name>` — reverse after primary recovers
- Adjust SESSION_ATTRIBUTE bandwidth/affinity to influence CSPF

## Notes

LSPs carrying URLLC slice traffic need latency-aware path computation. Standard CSPF doesn't see latency — operators often encode latency in IGP metric or use TE metric.
