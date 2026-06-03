---
title: BGP Route Leaks (RFC 7908) operator summary
source_type: rfc
applicable_vendors: [cisco_iosxe, cisco_iosxr, nokia_sros, juniper_junos, huawei_vrp]
fault_categories: [L3 Routing, Security]
authoritative: high
url: https://www.rfc-editor.org/rfc/rfc7908
---

# BGP Route Leaks — operator summary

A route leak occurs when an AS propagates routes between peering relationships in a way that violates the intent of the route originator. Six categories defined in RFC 7908.

## The six leak types

| Type | Description |
|---|---|
| 1 | Hairpin with full prefix — provider routes leaked to another provider |
| 2 | Lateral leak between peers |
| 3 | Customer routes leaked to provider |
| 4 | Provider routes leaked to customer |
| 5 | Re-origination with own ASN (clobbers true origin) |
| 6 | Accidental private-AS leak |

Most operational incidents are types 1, 3, or 4.

## Detection signatures

- Sudden change in announced prefix counts (especially upward by orders of magnitude)
- Unexpected AS_PATH containing your AS as a transit between two non-customers
- Customer-only prefix suddenly appearing in your full-table peer feed
- RPKI invalid prefixes (origin mismatch)
- MANRS / IRR violations

## Mitigation

- **Prefix-list filtering** — strict in/out per peer, regenerated from IRR data
- **AS-path filtering** — only accept paths consistent with peering policy (e.g. customer cone)
- **Max-prefix limits** — session torn down if prefix count exceeds threshold
- **RPKI ROV** — reject Invalid prefixes outright
- **ASPA (RFC 9774)** — Autonomous System Provider Authorization for upstream verification
- **Communities for leak signalling** (RFC 9234) — `OTC` (Only-To-Customer) attribute

## During an active leak event

1. Identify the leaking peer (which neighbour started announcing extra prefixes?)
2. Sample affected prefixes — note the legitimate origin AS
3. Apply emergency `apply_prefix_filter` blocking the offending prefixes or AS-path
4. Coordinate with the leaking AS to fix at the source
5. Audit own outbound policy — did we propagate the leak further?

## Operator actions

- `apply_prefix_filter <peer> <list>` — emergency filter
- `apply_rpki_filter <peer>` — enforce RPKI ROV
- `tighten_max_prefix <peer> <count>` — last-resort throttle
