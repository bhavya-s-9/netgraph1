# Network Protocols

Protocols modelled in the simulator and their behaviour.

---

## Layer 2

### Spanning Tree Protocol (STP / RSTP / MSTP)

- Modelled to the extent that topology changes generate `stp_topology_change` events
- Each switch carries a root bridge ID and port state
- Faults: STP topology change, BPDU guard trigger
- Simplification: no detailed convergence timing simulation; convergence treated as instantaneous

### Link Aggregation Control Protocol (LACP)

- Modelled per bundle
- State: active/passive, negotiation result
- Faults: LACP negotiation failure
- Each bundle tracks member interface states

### VLANs

- Each switch carries VLAN tag table
- Faults: VLAN misconfiguration (tag mismatch between peers)

### MAC address table

- Per-switch table with size limit
- Faults: MAC table full, MAC flap (same MAC seen on multiple ports rapidly)

---

## Layer 3 — Routing

### BGP (Border Gateway Protocol)

- Each router carries:
  - `bgp_as` (local AS number)
  - `bgp_neighbors`: list of peer ASNs and IPs
  - Per-neighbor `state`: Idle / Connect / Active / OpenSent / OpenConfirm / Established
  - Per-neighbor `last_state_change`
  - `prefix_count` advertised and received

- **Faults modelled**:
  - `bgp_flap` — rapid state change Established → Down → Established
  - `bgp_session_drop` — clean session loss
  - `bgp_route_dampening` — prefix-level dampening triggers
  - `bgp_hijack` — unexpected prefix announcement (security)
  - `prefix_leak` — internal prefix advertised externally

- **Sim behaviour**: when a fault is injected, BGP session state changes propagate to neighbours via the topology graph

### OSPF (Open Shortest Path First)

- Per-router `ospf_process_id`, `area_id`, `router_id`
- Per-interface `ospf_cost`, `network_type`, `dead_interval`
- Adjacency state per neighbour: Down / Init / 2-Way / ExStart / Exchange / Loading / Full

- **Faults modelled**:
  - `ospf_adjacency_loss` — adjacency drops, dead-timer expires
  - `ospf_lsa_storm` — flood of LSAs
  - Routing recompute triggered on adjacency state changes

### ISIS (Intermediate System to Intermediate System)

- Per-router `system_id`, `area_id` (Level 1 or 2)
- Per-interface `isis_metric`, `isis_circuit_type`
- Adjacency state per neighbour

- **Faults modelled**:
  - `isis_adjacency_loss`
  - `isis_metric_misconfig` — wrong metric causing suboptimal routing

### Generic routing concerns

- **Faults shared by all three**:
  - `route_loop` — routing table contains a cycle
  - `black_hole_route` — traffic disappears due to missing or wrong next-hop

---

## MPLS and Traffic Engineering

### LDP (Label Distribution Protocol)

- Per-router LDP peer relationships
- Label bindings per FEC

- **Faults**:
  - `ldp_session_drop`

### RSVP-TE (Resource Reservation Protocol — Traffic Engineering)

- LSPs (Label Switched Paths) modelled with:
  - `lsp_id`
  - `head_end`, `tail_end`
  - `explicit_route`
  - `bandwidth_reserved`
  - `priority`

- **Faults**:
  - `lsp_down`
  - `rsvp_session_fail`
  - `te_tunnel_reoptimization` — LSP path recomputed
  - `mpls_label_exhaustion`

### Optical transport

- Modelled per ROADM with wavelength channels
- Signal power tracked per channel
- **Faults**:
  - `roadm_optical_loss`
  - `amp_gain_fail`
  - `dwdm_wavelength_drift`

---

## 5G Core (3GPP TS 23.501)

Service-based architecture. Each Network Function (NF) is a service exposing/consuming Service-Based Interfaces (SBI).

### Network Functions

| NF | Purpose |
|---|---|
| **AMF** (Access and Mobility Management Function) | UE registration, connection management |
| **SMF** (Session Management Function) | PDU session management |
| **UPF** (User Plane Function) | User-plane forwarding |
| **NSSF** (Network Slice Selection Function) | Slice selection |
| **AUSF** (Authentication Server Function) | Authentication |
| **UDM** (Unified Data Management) | Subscriber data |
| **UDR** (Unified Data Repository) | Data backend |
| **PCF** (Policy Control Function) | Policy enforcement |
| **NRF** (Network Repository Function) | NF service registry |

### Service-Based Interfaces

| Interface | Between | Purpose |
|---|---|---|
| N1 | UE — AMF | NAS signalling |
| N2 | gNB — AMF | NG-AP control |
| N3 | gNB — UPF | User-plane GTP-U |
| N4 | SMF — UPF | PFCP session control |
| N6 | UPF — DN | External data network |
| N7 | SMF — PCF | Policy |
| N8 | AMF — UDM | Subscription |
| N11 | AMF — SMF | Session management |
| N12 | AMF — AUSF | Authentication |
| N14 | AMF — AMF | Inter-AMF handover |
| N15 | AMF — PCF | Access policy |
| N22 | AMF — NSSF | Slice selection |
| Nnrf | All NFs — NRF | Service discovery |

These are modelled as named relationship types in the Neo4j graph (`5g_n3`, `5g_n4`, etc.).

### 5G-specific faults

- `amf_overload` — AMF CPU/memory exhaustion
- `smf_session_failure` — PDU session establishment failure
- `upf_dataplane_drop` — packet loss in user plane
- `nrf_service_unavailable` — NF registry down
- `ausf_auth_failure` — authentication rejection
- `network_slice_breach` — slice SLA breach (latency, throughput)

---

## Telemetry protocols

### Syslog (RFC 5424, RFC 3164)

- Standard format per vendor
- Severity levels: 0 (emergency) — 7 (debug)
- Real vendor mnemonics: `%LINK-3-UPDOWN`, `%BGP-5-ADJCHANGE`, `%OSPF-5-ADJCHG`, Nokia MD-CLI alarm formats, Juniper structured alarms, Huawei VRP alarms, Ericsson 5G alarms

### SNMP (v2c, v3)

- Trap-based + walk-based emission
- Real MIB OIDs: `1.3.6.1.6.3.1.1.5.3` (linkDown), `1.3.6.1.6.3.1.1.5.4` (linkUp), per-vendor enterprise MIBs

### gNMI (gRPC Network Management Interface)

- OpenConfig YANG models
- Streaming telemetry: target path subscription
- Standard paths:
  - `/interfaces/interface[name=*]/state`
  - `/network-instances/network-instance[name=*]/protocols/protocol/bgp/neighbors`
  - `/system/cpu`
  - `/system/memory`
- TLS optional (skipped in sim — localhost only)

---

## Routing decision precedence

When the system needs to choose between paths:

1. Administrative distance (lower wins) — between protocols
2. Path cost / metric (lower wins) — within a protocol
3. Hop count — fallback
4. Tie-broken by deterministic device ordering

This matches real router behaviour. Sim path engine implements it identically.

---

## What is NOT modelled

- **Layer 1 physics**: no actual optical signal propagation, no laser drift below ROADM granularity
- **MAC-layer arbitration**: no CSMA/CD or CSMA/CA detail
- **Wireless RF**: no signal strength, fading, interference (no RAN below NF abstraction)
- **TCP stack-level behavior**: no congestion window simulation
- **DNS / DHCP**: not modelled
- **NTP**: assumed perfect time sync across all sim devices
- **Detailed firewall rule evaluation**: only summary stateful tracking
- **VoIP / SIP signalling**: out of scope
- **3GPP RAN-side protocols** (NR, RRC): only AMF↔gNB summary modelled
- **Detailed L4 socket state**: only counts and totals
- **SDN southbound** (OpenFlow): not modelled
- **Internet exchange-level peering** beyond BGP session abstraction

---

## Real-world references for fault modelling

Every fault type traces to a real reference:

| Fault | Reference |
|---|---|
| `bgp_flap` | RFC 4271 + observed real production patterns |
| `bgp_route_dampening` | RFC 2439 |
| `ospf_adjacency_loss` | RFC 2328 + dead-timer expiry |
| `isis_metric_misconfig` | ISO 10589 + RFC 1142 |
| `lsp_down` | RFC 3209 (RSVP-TE) |
| `bgp_hijack` | Documented production incidents (e.g. AS7007 1997, Pakistan/YouTube 2008) |
| `prefix_leak` | RFC 7908 |
| `mpls_label_exhaustion` | RFC 3031 |
| `5g_amf_overload` | 3GPP TS 23.501 §5.1.x overload control |
| `network_slice_breach` | 3GPP TS 28.530 (Slice Management) |
| `transceiver_low_power` | ITU-T G.694.1 + vendor optical specs |
| `roadm_optical_loss` | ITU-T G.671 |

CVEs referenced where security faults model specific known vulnerabilities (e.g. CVE-2017-3881 for Cisco Smart Install exploitation).
