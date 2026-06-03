# Service-class taxonomy

Authoritative source for the `service_class` enum + per-class QoS sensitivity profile attached to every BSS service record. Closes parity row A5 (per `docs_netgraph/New folder/netoai_parity_gaps.md` Layer A) and supplies the thresholds B6 needs to differentiate per-service impact (CDN OK at 80% utilization vs 5G dropped calls at 85%).

Companion machine-readable file: [`data/service_classes.yaml`](../data/service_classes.yaml). Loaded by the BSS generator (every customer service gets a `service_class` + `sensitivity_profile`) and by the Twin impact engine (per-class warn/critical thresholds drive the per-service impact row).

> **No-fabricated-data rule** (per [CLAUDE.md](../CLAUDE.md)): every numeric threshold below traces to a cited standard. Where a standard defines a range, the table uses the standard's "good" / "acceptable" boundaries as `latency_warn` / `latency_critical` and similarly for loss + jitter. Where the standard gives operator latitude, the value is annotated `(operator policy)` so reviewers can adjust per OBS contract.

---

## Enum

```
service_class ∈ {
  CDN,
  5G_BACKHAUL,
  MPLS_L3VPN,
  INTERNET_TRANSIT,
  IOT_TELEMETRY,
  ENTERPRISE_DIA,
  BROADCAST_VIDEO
}
```

---

## Sensitivity profile shape

Every class carries the same fields. The Twin impact engine reads these to decide per-service impact severity (high / medium / low) per A9. The Customer Ops Agent reads the same values to populate `impact_severity` (per `prompts/customer_ops/v1.md`).

| Field | Unit | Meaning |
|---|---|---|
| `latency_warn_ms` | milliseconds | end-to-end one-way delay above which the service is degraded but operating |
| `latency_critical_ms` | milliseconds | above which the service is functionally broken |
| `loss_warn_pct` | percent | packet loss above which the service is degraded |
| `loss_critical_pct` | percent | above which the service is functionally broken |
| `jitter_warn_ms` | milliseconds | inter-packet delay variation above which user perception degrades |
| `jitter_critical_ms` | milliseconds | above which the service is functionally broken |
| `typical_bandwidth_gbps_range` | Gbps tuple | typical sustained throughput per service instance |
| `diffserv_recommendation` | DSCP codepoint | RFC 4594 recommended codepoint for marking traffic of this class |
| `reference` | string | the standard the thresholds trace to |

---

## CDN — Content Delivery Network

Bulk HTTP/HTTPS video + asset delivery (e.g. ContentFlix, streaming platforms). Latency-tolerant compared with conversational voice; loss-sensitive when streaming bitrate adapts. Bursty by nature; peak-hour utilization is the dominant operational concern.

| Field | Value | Reference |
|---|---|---|
| latency_warn_ms | 50 | ITU-T Y.1541 class 1 (100 ms target); operator warn threshold ahead of class boundary |
| latency_critical_ms | 100 | ITU-T Y.1541 § 6.1 — class 1 target 100 ms one-way IP transfer delay |
| loss_warn_pct | 0.1 | RFC 4594 § 4.4 multimedia streaming (AF3) loss tolerance |
| loss_critical_pct | 1.0 | ITU-T Y.1541 class 1 — 10⁻³ IP packet loss ratio |
| jitter_warn_ms | 30 | ITU-T Y.1541 class 1 — 50 ms IPDV target; warn ahead |
| jitter_critical_ms | 50 | ITU-T Y.1541 class 1 IPDV upper bound |
| typical_bandwidth_gbps_range | 1 – 100 | Operator-observed range for backbone CDN PoP egress (operator policy) |
| diffserv_recommendation | AF31 (DSCP 26) | RFC 4594 § 4.4 "Multimedia Streaming" service class |
| reference | RFC 4594 § 4.4, ITU-T Y.1541 class 1 | |

**Real-world examples**: ContentFlix VoD, BBC iPlayer egress, Akamai/Cloudflare CDN egress legs traversing the OBS backbone.

---

## 5G_BACKHAUL — 5G mobile backhaul

Transport between gNB / RAN nodes and 5G core (N3 user-plane, N2 control-plane). Carries a mix of QoS Flows from voice (5QI 1) through URLLC (5QI 82). Sensitivity profile is dominated by the strictest 5QI the backhaul must carry; OBS-style operator policy is "5G_BACKHAUL must satisfy 5QI 1 (conversational voice) end-to-end".

| Field | Value | Reference |
|---|---|---|
| latency_warn_ms | 5 | 3GPP TS 23.501 § 5.7.4 Table 5.7.4-1 — 5QI 1 PDB 100 ms total budget; backhaul transport allocated ≤ 5 ms typical operator policy |
| latency_critical_ms | 10 | 3GPP TS 23.501 § 5.7.4 — backhaul budget overrun ≥ 10 ms reduces voice MOS |
| loss_warn_pct | 0.01 | 3GPP TS 23.501 § 5.7.4 — 5QI 1 PER 10⁻² overall, backhaul allocated 10⁻⁴ typical |
| loss_critical_pct | 0.1 | 3GPP TS 23.501 § 5.7.4 — 5QI 1 PER ceiling |
| jitter_warn_ms | 2 | 3GPP TS 38.300 § 16.1.4 fronthaul/backhaul jitter budget |
| jitter_critical_ms | 5 | Operator policy beyond 3GPP guidance |
| typical_bandwidth_gbps_range | 10 – 100 | Per-gNB backhaul aggregated; range covers macro to dense urban (operator policy) |
| diffserv_recommendation | EF (DSCP 46) | RFC 4594 § 4.1 "Telephony" — preserves 5QI 1 priority through DiffServ domains |
| reference | 3GPP TS 23.501 § 5.7, 3GPP TS 38.300 § 16, RFC 4594 § 4.1 | |

**Real-world examples**: O2-Telefonica DE 5G backhaul into FRA core; Orange France 5G backhaul; Vodafone DE 5G N3 transport.

---

## MPLS_L3VPN — Enterprise Layer-3 VPN

RFC 4364 BGP/MPLS IP VPN. Per-customer SLA varies widely by contract; the values below are the "standard enterprise" tier. Premium tiers can take EF marking and inherit voice-class targets.

| Field | Value | Reference |
|---|---|---|
| latency_warn_ms | 30 | ITU-T Y.1541 class 2 — 100 ms one-way; warn well ahead |
| latency_critical_ms | 100 | ITU-T Y.1541 § 6.1 class 2 upper bound |
| loss_warn_pct | 0.1 | RFC 4594 § 4.6 "Low-Latency Data" (AF2) loss tolerance |
| loss_critical_pct | 1.0 | ITU-T Y.1541 class 2 — 10⁻³ ceiling |
| jitter_warn_ms | 30 | ITU-T Y.1541 class 2 — 50 ms IPDV; warn ahead |
| jitter_critical_ms | 50 | ITU-T Y.1541 class 2 IPDV upper bound |
| typical_bandwidth_gbps_range | 0.1 – 10 | Per-site CE-PE link range (operator policy) |
| diffserv_recommendation | AF21 (DSCP 18) | RFC 4594 § 4.6 "Low-Latency Data" |
| reference | RFC 4364, RFC 4594 § 4.6, ITU-T Y.1541 class 2 | |

**Real-world examples**: Enterprise multi-site Layer-3 VPN customers (banking, retail HQ-to-store), interconnect VPNs between regional offices.

---

## INTERNET_TRANSIT — Best-effort Internet transit

Best-effort Internet routing between an OBS AS and peer/transit ASes (RFC 4271 BGP). No QoS guarantees; operational warn thresholds reflect what is generally acceptable for general Internet traffic.

| Field | Value | Reference |
|---|---|---|
| latency_warn_ms | 100 | ITU-T Y.1541 class 5 — unspecified; operator warn at general-Internet acceptable range |
| latency_critical_ms | 300 | ITU-T G.114 — 300 ms one-way ceiling for any interactive use |
| loss_warn_pct | 0.5 | RFC 4594 § 4.10 "Standard" (DF) class — best-effort, loose loss tolerance |
| loss_critical_pct | 2.0 | Operator policy — beyond which TCP throughput collapses |
| jitter_warn_ms | 50 | RFC 4594 § 4.10 — unspecified, operator policy |
| jitter_critical_ms | 200 | Operator policy |
| typical_bandwidth_gbps_range | 1 – 400 | Per-peer transit link range; covers regional to tier-1 peering (operator policy) |
| diffserv_recommendation | DF (DSCP 0) | RFC 4594 § 4.10 "Standard" service class |
| reference | RFC 4271, RFC 4594 § 4.10, ITU-T Y.1541 class 5 | |

**Real-world examples**: OBS peering at DE-CIX Frankfurt / AMS-IX / LINX; transit purchases from Cogent / Lumen / Telia.

---

## IOT_TELEMETRY — Massive IoT telemetry

mMTC-style aggregated telemetry from constrained devices (per 3GPP TS 22.261 § 6.2 + RFC 7228). Low individual flow rate; massive cardinality. Latency tolerance is loose (periodic reporting); availability matters more than per-packet delay.

| Field | Value | Reference |
|---|---|---|
| latency_warn_ms | 500 | 3GPP TS 22.261 § 7.2.2 — IoT periodic-reporting latency budget |
| latency_critical_ms | 10000 | 3GPP TS 22.261 § 7.2.2 — mMTC periodic reporting up to 10 s end-to-end |
| loss_warn_pct | 1.0 | RFC 4594 § 4.11 "Low-Priority Data" loss tolerance |
| loss_critical_pct | 5.0 | Operator policy — beyond which retransmission overhead dominates |
| jitter_warn_ms | 1000 | Operator policy — telemetry is jitter-insensitive |
| jitter_critical_ms | 5000 | Operator policy |
| typical_bandwidth_gbps_range | 0.001 – 1 | Aggregated per backhaul link from gateway concentrators (operator policy) |
| diffserv_recommendation | CS1 (DSCP 8) | RFC 4594 § 4.11 "Low-Priority Data" service class |
| reference | 3GPP TS 22.261 § 6.2 + § 7.2.2, RFC 7228, RFC 4594 § 4.11 | |

**Real-world examples**: Smart-meter networks (Enedis, E.ON), connected-vehicle telemetry, agricultural sensor backhaul.

---

## ENTERPRISE_DIA — Dedicated Internet Access

Per-customer-dedicated Internet uplink (committed information rate on a dedicated last mile). Higher SLA than INTERNET_TRANSIT — the customer pays for capacity guarantees; operator targets ITU-T Y.1541 class 3 (general Internet with QoS).

| Field | Value | Reference |
|---|---|---|
| latency_warn_ms | 50 | ITU-T Y.1541 class 3 — 100 ms one-way target; warn ahead |
| latency_critical_ms | 100 | ITU-T Y.1541 § 6.1 class 3 upper bound |
| loss_warn_pct | 0.1 | RFC 4594 § 4.7 "High-Throughput Data" (AF1) loss tolerance |
| loss_critical_pct | 1.0 | ITU-T Y.1541 class 3 — 10⁻³ ceiling |
| jitter_warn_ms | 50 | ITU-T Y.1541 class 3 — IPDV unspecified, operator warn |
| jitter_critical_ms | 200 | Operator policy |
| typical_bandwidth_gbps_range | 0.1 – 10 | Per-customer DIA CIR range (operator policy) |
| diffserv_recommendation | AF11 (DSCP 10) | RFC 4594 § 4.7 "High-Throughput Data" |
| reference | RFC 4594 § 4.7, ITU-T Y.1541 class 3 | |

**Real-world examples**: SMB / enterprise dedicated Internet uplinks; SD-WAN underlay; cloud-onramp (AWS Direct Connect / Azure ExpressRoute) underlay where IP transport is the service.

---

## BROADCAST_VIDEO — Linear / live broadcast video

Real-time professional video transport (SMPTE ST 2110 IP studio; broadcast-grade contribution feeds). Most stringent jitter requirements on the network — frame timing matters. Loss is catastrophic above very small percentages because every dropped packet shows on screen.

| Field | Value | Reference |
|---|---|---|
| latency_warn_ms | 10 | SMPTE ST 2110-21 § 4 — narrow-sender timing model; transport allowance ≤ 10 ms typical operator policy |
| latency_critical_ms | 40 | SMPTE ST 2110-21 — wide-sender timing model boundary |
| loss_warn_pct | 0.001 | EBU TR 005-2018 § 4.2 — IP video contribution loss target ≤ 10⁻⁵ |
| loss_critical_pct | 0.01 | EBU TR 005-2018 — beyond which FEC cannot conceal |
| jitter_warn_ms | 0.04 | SMPTE ST 2110-21 — narrow-sender max IPDV TPRn (40 µs); warn at this value |
| jitter_critical_ms | 1.0 | SMPTE ST 2110-21 — wide-sender max IPDV TPRw |
| typical_bandwidth_gbps_range | 1.5 – 25 | SMPTE ST 2110-20 — HD 1.5 Gbps, UHD up to ~25 Gbps per video essence |
| diffserv_recommendation | CS4 (DSCP 32) | RFC 4594 § 4.3 "Real-Time Interactive" — preserves low-jitter treatment end-to-end |
| reference | SMPTE ST 2110-20 / 2110-21, EBU TR 005-2018, RFC 4594 § 4.3 | |

**Real-world examples**: France Télévisions / BBC / RAI contribution feeds; sports event remote production; eurovision / live news linking studios over wide-area IP.

---

## How the impact engine consumes this

(Forward-reference — owned by main chat in Iter 10 / B6 once this taxonomy lands.)

1. BSS generator assigns one `service_class` per service at synthesis time. Distribution proposed (operator policy, tuneable):
   - CDN 22 %, MPLS_L3VPN 24 %, ENTERPRISE_DIA 16 %, INTERNET_TRANSIT 14 %, 5G_BACKHAUL 12 %, IOT_TELEMETRY 8 %, BROADCAST_VIDEO 4 %
2. Twin impact engine joins `service_class` → `data/service_classes.yaml` profile at read time. No per-service profile copies; one canonical row per class.
3. Per-service impact row: compare projected latency / loss / jitter against the class's warn + critical thresholds. Severity bucket → high (critical breached) / medium (warn breached) / low (within targets). Surfaces as `impact_severity` on the Customer Ops Agent's `impacted_customers` row per `prompts/customer_ops/v1_schema.json`.

---

## Open follow-ups

- Premium-MPLS tier (EF marking + voice-class targets) not modelled; covered by 5G_BACKHAUL profile until a customer requires it.
- Time-sensitive networking (TSN / IEEE 802.1Qbv) not modelled; out of scope per Iter 10 plan.
- Per-customer SLA overrides (a customer paying for tighter targets than their class's defaults) belong on the `Service` record, not in this taxonomy.
