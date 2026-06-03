---
title: LDP (RFC 5036) operator summary
source_type: rfc
applicable_vendors: [cisco_iosxe, cisco_iosxr, nokia_sros, juniper_junos, huawei_vrp]
fault_categories: [MPLS]
authoritative: high
url: https://www.rfc-editor.org/rfc/rfc5036
---

# LDP — operator summary

Label Distribution Protocol. Distributes MPLS labels for IGP-routed prefixes. The "hop-by-hop" MPLS signalling option, in contrast to RSVP-TE's explicit-route signalling.

## Discovery and sessions

1. **Hello** (UDP 646) — multicast to `224.0.0.2`; discovers neighbours on each interface
2. **Session** (TCP 646) — established between LDP IDs (typically router-id:0); used to exchange label bindings
3. **Keepalives** every 15s (default); session timeout 45s if no traffic

## Label binding

For each IGP-known prefix, each LDP-speaking router assigns a local label and advertises it to all peers. Forwarding uses `(incoming label) → (outgoing label, next-hop)` swaps. Penultimate-hop popping: PHP removes the label one hop before the egress LSR.

## Common operator issues

- **Session won't come up** — usually IGP reachability missing for the peer's LSR-id; check `show mpls ldp neighbor`
- **Session flap** — TCP MSS / MTU issue, or one side's keepalive too aggressive
- **Label exhaustion** — large label tables on small-RAM platforms; symptoms are label-allocation errors in log
- **Black-holed LSP** — labels withdrawn but FIB not updated (vendor bug class)
- **LDP-IGP synchronisation** — link comes up but LDP not yet exchanged labels; with sync disabled, brief traffic loss

## Operator actions

- `clear_ldp_session <peer>` — bounce session, force re-exchange
- `clear_ldp_bindings` — refresh label table

## Notes

LDP-IGP synchronisation (RFC 5443) avoids the brief black-hole when a link comes up before LDP labels are exchanged. Should be enabled across the backbone.
