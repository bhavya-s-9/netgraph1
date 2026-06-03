---
title: Ericsson 5G AMF Overload Control
source_type: vendor_doc
applicable_vendors: [ericsson]
applicable_intents: [enable_amf_overload_control, clear_amf_overload_control]
fault_categories: [5G Core]
authoritative: medium
references: ["3GPP TS 23.501 §5.19", "3GPP TS 29.518"]
---

# Ericsson 5G AMF — Overload Control Configuration

The AMF (Access and Mobility Management Function) handles UE registration, mobility, and connection management for 5G. Under sustained load, the AMF can throttle inbound NAS signalling via the OAM-configured overload-control mechanism aligned with 3GPP TS 23.501 §5.19.

## Key parameters

| Parameter | Range | Meaning |
|---|---|---|
| `target-reduction-percent` | 0–100 | Percentage of inbound NAS requests the AMF should reject during overload |
| `overload-duration-seconds` | 60–3600 | How long the overload action stays active before auto-clearing |
| `decay-rate-percent-per-minute` | 0–50 | How fast the reduction tapers off if load recovers earlier |
| `urllc-carveout` | bool | If true, URLLC-marked subscribers are exempt from throttling |
| `priority-access-list` | list of S-NSSAI | Slice IDs exempt from throttling |

## Operational profile

1. Operator (or agent) detects AMF CPU sustained ≥ 80% with N1 registration queue growing
2. Issue `enable_amf_overload_control` with `target-reduction-percent=20`, `overload-duration-seconds=300`
3. AMF starts rejecting 20% of inbound NAS REGISTRATION REQUEST with cause `#22 (Congestion)` per TS 24.501
4. UE receives back-off timer; retries after random interval (3GPP-spec'd)
5. If load drops below 70% before duration expires → decay begins; throttling reduces gradually
6. If load remains high → operator escalates to 40%, then to 60%

## When NOT to throttle aggressively

- **Fleet-wide overload across multiple AMF instances** — symptom of regional outage or mass UE event, throttling worsens it. Investigate NRF, UDM, AUSF instead.
- **Single AMF in a set of two** — the last surviving instance must not throttle; would cascade-fail dependent services
- **During pre-coordinated mass event** (sporting event, festival) — overload control may be activated pre-emptively per operational policy; not a fault condition

## URLLC considerations

URLLC subscribers (ultra-reliable low-latency communications, e.g. industrial automation, vehicle-to-everything) have hard latency budgets that throttling violates. Always enable `urllc-carveout=true` unless throttling URLLC is explicitly the goal.

## Reversal

```
clear_amf_overload_control <amf-instance>
```

Removes throttling immediately. CPU should drop to baseline within seconds as the rejection-induced retry storm subsides.

## Audit capture

Every overload-control activation records: triggering CPU%, target-reduction selected, duration, fleet state at trigger, URLLC carveout state, decay rate, end-state CPU%.
