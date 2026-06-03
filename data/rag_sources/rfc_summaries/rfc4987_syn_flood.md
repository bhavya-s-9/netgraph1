---
title: TCP SYN Flood Mitigation (RFC 4987) operator summary
source_type: rfc
applicable_vendors: [cisco_iosxe, cisco_iosxr, nokia_sros, juniper_junos, huawei_vrp]
fault_categories: [Security]
authoritative: high
url: https://www.rfc-editor.org/rfc/rfc4987
---

# TCP SYN Flood Mitigation — operator summary

A SYN flood overwhelms a server's half-open connection queue with SYN packets, often spoofing the source IP so the SYN-ACK reply never receives an ACK. Mitigation lives at multiple layers — host stack, edge router, upstream scrubber.

## Detection signatures

- Sudden surge in TCP SYNs without proportional ACKs
- Large half-open connection count on victim host
- High source-IP diversity (each SYN from a different spoofed source)
- Asymmetry: ingress SYN rate >> egress SYN-ACK completion rate

## Mitigation techniques

### Host-level
- **SYN cookies** — server encodes connection state in the SYN-ACK sequence number, doesn't allocate buffer until final ACK arrives. Trades minor CPU for unbounded half-open resistance.
- **Backlog tuning** — increase the half-open queue size as a stop-gap; doesn't scale to volumetric attacks.

### Network-level
- **Ingress filtering (BCP 38 / RFC 2827)** — drop packets with source addresses outside the legitimate range. Prevents own AS from being used to source spoofed attacks.
- **uRPF** — Unicast Reverse Path Forwarding; drops packets arriving on an interface that wouldn't be used to reach the source.
- **Rate-limit SYN** on ingress interfaces — `apply_qos_policy` with TCP SYN match.

### Upstream / scrubbing
- For sustained volumetric attacks, on-prem mitigation isn't sufficient — engage upstream provider's scrubbing service or a cloud scrubber.

## Operator actions

- `apply_qos_policy <interface> syn-rate-limit` — emergency rate-limit at ingress
- `blackhole_route <victim-prefix>` — last resort if scrubbing unavailable; coordinates with customer
- `acl_block_source <src-prefix>` — only useful for small-set source attacks (rare in modern floods)

## When SYN flood is suspected but isn't

- **Legitimate traffic spike** — large event, viral content. Coordinate with the customer before triggering mitigation.
- **Misbehaving load balancer** — client-side half-open from a buggy LB looks similar; check failed-ACK distribution.
- **Background scan traffic** — internet background radiation. Usually low rate, distinguishable from a focused flood.

## Audit

Capture: detected rate, victim prefix, source samples, action taken, duration.
