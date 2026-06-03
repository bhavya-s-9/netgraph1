---
title: BGP-4 (RFC 4271) operator summary
source_type: rfc
applicable_vendors: [cisco_iosxe, cisco_iosxr, nokia_sros, juniper_junos, huawei_vrp]
fault_categories: [L3 Routing]
authoritative: high
url: https://www.rfc-editor.org/rfc/rfc4271
---

# BGP-4 — operator summary

BGP is the inter-AS routing protocol of the Internet. Operates over TCP port 179.

## Session states (FSM)

Idle → Connect → Active → OpenSent → OpenConfirm → Established → (Idle on disconnect)

- **Idle**: no session attempted
- **Connect**: TCP setup in progress
- **Active**: TCP failed; listening for incoming
- **OpenSent**: Open message sent, awaiting peer
- **OpenConfirm**: Open accepted, awaiting Keepalive
- **Established**: bi-directional session up

Hold-timer: typically 90s, negotiated. If no Keepalive in hold-timer, session torn down ("hold timer expired").

## Routes and attributes

- NLRI (network-layer reachability information) advertised per AF (IPv4 unicast, IPv6 unicast, VPNv4, ...)
- Path attributes: AS_PATH, NEXT_HOP, LOCAL_PREF, MED, COMMUNITY, ...
- Best-path selection: LOCAL_PREF > AS_PATH length > MED > ... (vendor-extended)

## Common operator issues

- **Hold-timer expiry** → session drop. Causes: L1/L2 fault, peer crash, control-plane starvation
- **AS mismatch** → Open failure. Configuration error
- **MD5 mismatch** → TCP authentication failure (RFC 2385)
- **Path-attribute parsing error** → Notification sent; session reset (CVE class)
- **Route flap** → BGP dampening (RFC 2439) suppresses propagation

## Health indicators

- Session up time (long uptime = stable)
- Prefix counts in/out (compare to expected)
- Message rate (sustained high rate suggests churn)
- Last error code

## Operator actions

- `clear_bgp_neighbor` — force session reset (`soft` preferred for full-table peers)
- `apply_bgp_dampening` — suppress flap propagation
- `apply_prefix_filter` — control which prefixes are accepted/announced
- `apply_rpki_filter` — validate prefix origins against RPKI database
