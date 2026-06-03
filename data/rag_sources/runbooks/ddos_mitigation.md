---
title: DDoS Mitigation Runbook
source_type: runbook
slug: ddos-mitigation
version: 1.0
last_reviewed: 2026-05-27
applicable_vendors: [cisco_iosxe, cisco_iosxr, nokia_sros, juniper_junos, huawei_vrp]
applicable_intents: [blackhole_route, apply_qos_policy]
fault_categories: [Security]
authoritative: high
references: ["RFC 4732", "RFC 5635"]
---

# DDoS Mitigation

## Symptoms

- `ddos_attack` — anomalous traffic rate
- Source IP diversity high (no single source)
- SYN flood signature or volumetric pattern
- Interface congestion downstream

## Diagnosis sequence

1. Identify victim prefix (target IP range)
2. Identify ingress points — which interfaces are receiving the storm?
3. Classify attack type: volumetric, protocol abuse, application-layer
4. Check upstream provider relationships — if attack is large, contact upstream for filtering at their edge

## Recommended action

- **Volumetric attack with known victim prefix**: `blackhole_route` — discard traffic to the victim at the network edge
- **Limited-scale attack**: `apply_qos_policy` rate-limiting on the ingress interface
- **Multi-vector / sustained attack**: escalate to security team for off-net scrubbing service

## Preconditions

- Victim prefix must not be a critical internal prefix
- Victim prefix must not be a protected-customer prefix (operator-marked do-not-blackhole)
- Not the default route

## Reversal

`blackhole_route` reversed by removing the route; coordinate with the victim customer first — they may want to confirm the attack has subsided.

## Special cases

- Customer expecting high traffic (legitimate event): pre-coordinated; don't auto-classify as attack
- Attack from a small set of sources: `acl_block_source` preferred over blackhole — discriminates legitimate traffic
- Sustained > 4 hours: legal / law-enforcement notification per policy

## Audit

Every DDoS mitigation captures: detected pattern, victim prefix, sources sampled, action taken, traffic delta pre/post.
