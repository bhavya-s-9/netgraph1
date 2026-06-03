---
title: AMF Overload Response Runbook
source_type: runbook
slug: 5g-amf-overload-response
version: 1.0
last_reviewed: 2026-05-27
applicable_vendors: [ericsson]
applicable_intents: [enable_amf_overload_control]
fault_categories: [5G Core]
authoritative: high
references: ["3GPP TS 23.501 §5.19", "3GPP TS 29.518"]
---

# AMF Overload Response

## Symptoms

- `amf_overload` alarm raised
- N1 NAS registration rejection rate rises sharply (e.g. > 20%)
- AMF CPU sustained ≥ 80%
- N1 registration request queue depth growing

## Diagnosis sequence

1. Identify the AMF instance
2. Confirm via Twin: AMF status, CPU, registration rate, rejection rate
3. Verify event isn't downstream: check NRF availability (AMF can hang waiting on NRF lookups)
4. Check if multiple AMF instances in the same set are overloaded — indicates fleet-wide event (mass event, regional outage, etc.) not single-instance fault

## Recommended action

- **Single AMF overload**: `enable_amf_overload_control` with `target_reduction_pct=20` initially; escalate to 40% if not resolved within 5 minutes
- **Fleet-wide overload**: do NOT throttle aggressively; investigate root cause (NRF down? mass UE event?); consider temporarily expanding AMF instance count

## Preconditions

- AMF role match
- CPU > 80% (overload control with low load = unnecessary subscriber impact)
- Not the last surviving AMF instance in the set

## Reversal

`clear_amf_overload_control` releases throttling.

## Special cases

- During known mass events (sporting events, festivals): overload control may be activated pre-emptively per operational policy
- URLLC subscribers must be protected — overload control with URLLC carve-out is preferred where supported
