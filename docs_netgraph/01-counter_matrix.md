# Counter Matrix

Per role × vendor counter inventory with baselines, drift parameters, units, and exposure mechanism (SNMP OID and/or gNMI path).

Counters drive: telemetry stream, historian persistence, predictive agent slope detection, capacity forecasting, twin oper_status. Every counter listed here is emitted continuously by the sim.

Loaded at runtime from `src/sim/templates/metrics/<vendor>.yaml`.

---

## Baseline drift model

Every counter is a mean-reverting random walk plus daily seasonality:

```python
next_value = clip(prev_value + drift_pull * (seasonal_target - prev_value) + gauss(0, noise_std), min_val, max_val)
seasonal_target = baseline + daily_amplitude * sin(2π * t_sec / 86400 + phase)
```

Per-counter parameters specified below.

Faults override drift with explicit step changes for the duration of the active fault.

---

## Universal counters — all devices

These exist regardless of role or vendor (gNMI paths use OpenConfig):

| Counter | Unit | Baseline | Daily amplitude | Noise σ | gNMI path | Update interval |
|---|---|---|---|---|---|---|
| `cpu_pct` | % | 30 | ±15 | 2 | `/system/cpu/state/avg` | 10s |
| `mem_pct` | % | 50 | ±5 | 1 | `/system/memory/state/used` | 30s |
| `uptime_sec` | s | monotonic | — | — | `/system/state/uptime` | 60s |
| `temperature_c` | °C | 38 | ±5 | 0.5 | `/components/component/state/temperature/instant` | 60s |
| `psu_voltage_v` | V | 48.0 | ±0.5 | 0.05 | `/components/component[type=POWER]/state/voltage` | 60s |
| `fan_speed_rpm` | rpm | 4000 | ±300 | 50 | `/components/component[type=FAN]/state/speed-rpm` | 60s |

Vendor SNMP OIDs for these:

| Counter | Cisco IOS-XE | Cisco IOS-XR | Nokia SR-OS | Juniper Junos | Huawei VRP |
|---|---|---|---|---|---|
| cpu_pct | 1.3.6.1.4.1.9.9.109.1.1.1.1.7 | 1.3.6.1.4.1.9.9.109.1.1.1.1.6 (XR variant) | 1.3.6.1.4.1.6527.3.1.2.1.1 | 1.3.6.1.4.1.2636.3.1.13.1.8 | 1.3.6.1.4.1.2011.5.25.31.1.1.1.5 |
| mem_pct | 1.3.6.1.4.1.9.9.48.1.1.1.5 | 1.3.6.1.4.1.9.9.221.1.1.1.1.18 | 1.3.6.1.4.1.6527.3.1.2.1.2 | 1.3.6.1.4.1.2636.3.1.13.1.11 | 1.3.6.1.4.1.2011.5.25.31.1.1.1.7 |
| temperature_c | 1.3.6.1.4.1.9.9.91.1.1.1.1.4 | 1.3.6.1.4.1.9.9.91.1.1.1.1.4 | 1.3.6.1.4.1.6527.3.1.2.2.1 | 1.3.6.1.4.1.2636.3.1.13.1.7 | 1.3.6.1.4.1.2011.5.25.31.1.1.1.11 |

---

## Universal counters — per interface

For every device with interfaces:

| Counter | Unit | Baseline | Daily amplitude | Noise σ | gNMI path |
|---|---|---|---|---|---|
| `if_in_bps` | bps | tier-dependent | tier-dependent | 5% | `/interfaces/interface[name={if}]/state/counters/in-octets` (×8) |
| `if_out_bps` | bps | tier-dependent | tier-dependent | 5% | `/interfaces/interface[name={if}]/state/counters/out-octets` (×8) |
| `if_in_errors` | count/s | 0 | 0 | 0.05 (Poisson) | `/.../in-errors` |
| `if_out_errors` | count/s | 0 | 0 | 0.05 | `/.../out-errors` |
| `if_in_discards` | count/s | 0 | 0 | 0.1 | `/.../in-discards` |
| `if_out_discards` | count/s | 0 | 0 | 0.1 | `/.../out-discards` |
| `utilisation_pct` | % | role-tier dependent | ±20 | 2 | derived from bps / bandwidth |

### Per-tier interface baselines

| Tier | Backbone link util baseline | Metro link util baseline | Access link util baseline |
|---|---|---|---|
| Tier 1 P↔P | 45% | — | — |
| Tier 1 P↔Tier 2 PE | — | 35% | — |
| Tier 2 PE↔CE | — | — | 25% |
| 5G core N3 / N4 | — | 60% (URLLC adjacent) | — |
| 5G core Nnrf | — | low (request signalling) | — |
| Branch SD-WAN | — | — | 20% |

### Optical counters (per interface that has an optical transceiver)

| Counter | Unit | Baseline | Daily amplitude | Noise σ | gNMI path |
|---|---|---|---|---|---|
| `optical_rx_dbm` | dBm | -5.0 | ±0.5 | 0.3 | `/interfaces/interface[name={if}]/state/transceiver/state/input-power/instant` |
| `optical_tx_dbm` | dBm | -2.0 | ±0.5 | 0.2 | `/.../output-power/instant` |
| `optical_temperature_c` | °C | 35 | ±5 | 0.5 | `/.../temperature/instant` |

Applies to: backbone P↔P, P↔ROADM, ROADM↔ROADM, metro PE uplinks. Not on copper interfaces (e.g. mgmt SW).

---

## Per-role counter sets

### Role: P (Backbone P router)

Vendors: `cisco_iosxr`, `nokia_sros`, `juniper_junos`.

Counters in addition to universal:

| Counter | Unit | Baseline | Notes |
|---|---|---|---|
| `bgp_peer_count` | int | site-dependent (~20-50) | one row per peer |
| `bgp_peer_state` | enum | "Established" | per neighbor; flip on faults |
| `bgp_prefix_in` | int | varies (full-table peer: ~950000) | per neighbor |
| `bgp_prefix_out` | int | varies | per neighbor |
| `isis_adj_count` | int | site-dependent (~5-20) | |
| `isis_adj_state` | enum | "Up" | per neighbor |
| `ldp_peer_state` | enum | "Operational" | per peer |
| `mpls_lsp_count` | int | site-dependent (~100-500) | head-end and pass-through |
| `mpls_lsp_state` | enum | "Up" | per LSP |
| `route_count_ipv4` | int | ~950000 | full table |
| `route_count_ipv6` | int | ~180000 | |
| `rib_install_rate` | routes/s | 0 (steady-state); spikes on convergence | |

### Role: RR (Route Reflector)

Vendors: `cisco_iosxr`, `juniper_junos`.

Same as P plus:

| Counter | Unit | Baseline | Notes |
|---|---|---|---|
| `rr_client_count` | int | site-dependent (~10-30) | |
| `rr_session_state` | enum | "Established" | per client |
| `bgp_advertised_routes` | int | ~950000 | one number per client |

### Role: PE (Provider Edge)

Vendors: `cisco_iosxe`, `nokia_sros`, `juniper_junos`, `huawei_vrp`.

| Counter | Unit | Baseline | Notes |
|---|---|---|---|
| `bgp_peer_count` | int | varies (~10-30) | iBGP + eBGP customers |
| `bgp_peer_state` | enum | "Established" | per neighbor |
| `vpn_route_count` | int | ~5000-50000 | L3VPN |
| `vrf_count` | int | varies (~10-100) | |
| `service_count` | int | varies | services anchored here |
| `qos_drops_per_class` | count/s | 0 | per class |

### Role: CE (Customer Edge)

Vendors: `cisco_iosxe`, `huawei_vrp`.

| Counter | Unit | Baseline | Notes |
|---|---|---|---|
| `bgp_peer_state` | enum | "Established" | 1-2 peers |
| `ipsec_tunnel_state` | enum | "Up" | optional |
| `dhcp_client_count` | int | varies | for branch SD-WAN scenarios |

### Role: AGG_SW (Aggregation switch)

Vendors: `cisco_iosxe`, `huawei_vrp`.

| Counter | Unit | Baseline | Notes |
|---|---|---|---|
| `mac_address_count` | int | varies (~1000-10000) | |
| `vlan_count` | int | varies (~50-500) | |
| `stp_state` | enum | "Forwarding" | per port per VLAN |
| `lacp_member_count` | int | varies (~2-8) | per bundle |
| `lacp_member_state` | enum | "Active" | per member |

### Role: LEAF / SPINE (DC fabric)

Vendors: `cisco_iosxe`, `cisco_iosxr`.

Same as PE / P respectively, plus:

| Counter | Unit | Baseline | Notes |
|---|---|---|---|
| `vxlan_tunnel_state` | enum | "Up" | per VTEP peer |
| `vxlan_mac_count` | int | varies | EVPN MACs |
| `evpn_route_count` | int | varies | per AF |

### Role: ROADM (Optical reconfigurable add-drop)

Vendors: `nokia_sros`.

| Counter | Unit | Baseline | Notes |
|---|---|---|---|
| `optical_channels_active` | int | varies (~40-80) | DWDM grid C-band |
| `optical_channel_power_dbm` | dBm | -3.0 | per channel |
| `optical_amplifier_gain_db` | dB | 20.0 | per amplifier |
| `optical_amplifier_input_dbm` | dBm | -25.0 | per amplifier |

### Role: AMF (5G Access and Mobility Function)

Vendor: `ericsson`.

| Counter | Unit | Baseline | Notes |
|---|---|---|---|
| `cpu_pct` | % | 35 | replaces universal baseline |
| `mem_pct` | % | 55 | replaces universal baseline |
| `n1_session_count` | int | varies (5G UE attached) | |
| `registration_rate_per_sec` | count/s | ~50 | spikes on event |
| `n1_nas_reject_count` | count/s | 0 | rises on overload |
| `connection_attempts_per_sec` | count/s | ~50 | |
| `handover_rate_per_sec` | count/s | ~5 | inter-AMF/intra-AMF |
| `n2_setup_state` | enum | "Up" | per gNB peer |

### Role: SMF (5G Session Management Function)

Vendor: `ericsson`.

| Counter | Unit | Baseline | Notes |
|---|---|---|---|
| `cpu_pct` | % | 30 | |
| `pdu_session_count` | int | varies | |
| `pdu_session_create_rate_per_sec` | count/s | ~40 | |
| `pdu_session_fail_count` | count/s | 0 | rises on backend issue |
| `n4_session_count` | int | varies | per UPF |

### Role: UPF (5G User Plane Function)

Vendor: `ericsson`, `nokia_sros` (some deployments).

| Counter | Unit | Baseline | Notes |
|---|---|---|---|
| `bytes_in_per_sec` | bps | 10 Gbps | high traffic |
| `bytes_out_per_sec` | bps | 10 Gbps | |
| `gtpu_packets_in_per_sec` | count/s | ~1.5M | |
| `gtpu_packet_drops_per_sec` | count/s | 0 | rises on dataplane fault |
| `n3_tunnels_active` | int | varies | per gNB |
| `slice_throughput_per_snssai` | bps | varies | per slice |

### Role: NSSF / AUSF / UDM / UDR / PCF / NRF (5G shared)

Vendor: `ericsson`.

| Counter | Unit | Baseline | Notes |
|---|---|---|---|
| `request_rate_per_sec` | count/s | varies | per NF |
| `error_rate_per_sec` | count/s | 0 | rises on overload |
| `p95_latency_ms` | ms | ~5 | rises under stress |

NRF specifically:

| Counter | Unit | Baseline | Notes |
|---|---|---|---|
| `registered_nf_count` | int | varies | sum of all NFs |
| `lookup_rate_per_sec` | count/s | ~100 | |

UDR specifically:

| Counter | Unit | Baseline | Notes |
|---|---|---|---|
| `subscriber_record_count` | int | varies | |
| `db_query_latency_ms` | ms | ~2 | rises under stress |

AUSF specifically:

| Counter | Unit | Baseline | Notes |
|---|---|---|---|
| `auth_success_rate_per_sec` | count/s | ~50 | |
| `auth_failure_rate_per_sec` | count/s | 0 | rises on credential issues |
| `5g_aka_count` | count/s | ~50 | |

### Role: SDWAN_EDGE (Branch CPE)

Vendors: `cisco_iosxe`, `huawei_vrp`.

| Counter | Unit | Baseline | Notes |
|---|---|---|---|
| `ipsec_tunnel_state` | enum | "Up" | per hub tunnel (typically 2) |
| `overlay_path_loss_pct` | % | 0.01 | per path |
| `overlay_jitter_ms` | ms | 5 | per path |
| `overlay_latency_ms` | ms | varies (geo) | per path |
| `policy_match_rate_per_sec` | count/s | varies | per policy |

### Role: SDWAN_HUB

Vendors: `cisco_iosxe`, `nokia_sros`.

| Counter | Unit | Baseline | Notes |
|---|---|---|---|
| `ipsec_tunnel_count` | int | varies (~100-500) | total branches |
| `aggregate_throughput_bps` | bps | varies | |

### Role: MGMT_SW (Out-of-band)

Vendors: `cisco_iosxe`.

Universal counters only. No L3 / BGP / OSPF state. OOB plane.

### Role: FW_PHYSICAL / FW_VNF (Firewall)

(If retained in v1.)

| Counter | Unit | Baseline | Notes |
|---|---|---|---|
| `connections_active` | int | varies | per zone |
| `connections_new_per_sec` | count/s | varies | |
| `acl_drops_per_sec` | count/s | low | rises on attack |
| `threat_signatures_matched_per_sec` | count/s | 0 | rises on detection |

---

## Counter exposure per vendor

A given counter may be available via SNMP OID, gNMI path, or both. Per (counter, vendor):

| Counter | Cisco IOS-XE | Cisco IOS-XR | Nokia SR-OS | Juniper Junos | Huawei VRP | Ericsson |
|---|---|---|---|---|---|---|
| `cpu_pct` | SNMP + gNMI | SNMP + gNMI | SNMP + gNMI | SNMP + gNMI | SNMP + gNMI | metrics endpoint |
| `mem_pct` | SNMP + gNMI | SNMP + gNMI | SNMP + gNMI | SNMP + gNMI | SNMP + gNMI | metrics endpoint |
| `temperature_c` | SNMP + gNMI | SNMP + gNMI | SNMP + gNMI | SNMP + gNMI | SNMP + gNMI | metrics endpoint |
| `if_in_bps`, `if_out_bps` | SNMP + gNMI | SNMP + gNMI | SNMP + gNMI | SNMP + gNMI | SNMP + gNMI | n/a |
| `optical_rx_dbm` | gNMI (vendor-specific OID on SNMP) | gNMI + SNMP (Cisco MIB) | SNMP + gNMI | SNMP + gNMI | gNMI (limited) | n/a |
| `bgp_peer_state` | SNMP + gNMI | SNMP + gNMI | SNMP + gNMI | SNMP + gNMI | SNMP + gNMI | n/a |
| `isis_adj_state` | gNMI | SNMP + gNMI | SNMP + gNMI | SNMP + gNMI | SNMP + gNMI | n/a |
| `mpls_lsp_state` | SNMP + gNMI | SNMP + gNMI | SNMP + gNMI | SNMP + gNMI | SNMP (limited) | n/a |
| 5G NF counters | n/a | n/a | n/a | n/a | n/a | Prometheus-style HTTP |

Ericsson 5G NFs do not expose SNMP/gNMI; they expose a Prometheus-style metrics HTTP endpoint per NF instance. Sim emulates this.

---

## YAML schema for counter declaration

```yaml
counters:
  - name: cpu_pct
    role_applicable: [P, RR, PE, CE, AGG_SW, LEAF, SPINE, ROADM, MGMT_SW]   # or "all"
    vendor_applicable: [cisco_iosxe, cisco_iosxr, nokia_sros, juniper_junos, huawei_vrp]
    unit: pct
    baseline: 30
    daily_amplitude: 15
    noise_std: 2
    min_val: 0
    max_val: 100
    snmp_oid:
      cisco_iosxe: 1.3.6.1.4.1.9.9.109.1.1.1.1.7
      cisco_iosxr: 1.3.6.1.4.1.9.9.109.1.1.1.1.6
      nokia_sros: 1.3.6.1.4.1.6527.3.1.2.1.1
      juniper_junos: 1.3.6.1.4.1.2636.3.1.13.1.8
      huawei_vrp: 1.3.6.1.4.1.2011.5.25.31.1.1.1.5
    gnmi_path: /system/cpu/state/avg
    sample_interval_sec: 10
```

---

## Counter ↔ fault interaction

When a fault is active, sim overrides specific counters per fault definition:

| Fault | Counter overrides |
|---|---|
| `fiber_cut` | interface oper_status DOWN; if_in_bps, if_out_bps → 0; optical_rx_dbm → -30dBm |
| `transceiver_degraded` | optical_rx_dbm trends 0.5dBm/hour negative until clear |
| `high_cpu` | cpu_pct → 95% with 2% jitter |
| `memory_exhaustion` | mem_pct → 98% rising |
| `bgp_flap` | bgp_peer_state toggles Established ↔ Idle every 30-90s |
| `mac_address_table_full` | mac_address_count saturates at platform max |
| `amf_overload` | cpu_pct → 90%, n1_nas_reject_count rises sharply |
| `upf_dataplane_drop` | gtpu_packet_drops_per_sec rises proportional to traffic |
| `network_slice_breach` | slice_throughput_per_snssai drops; p99 latency rises for slice |

(Full list in `02-fault_catalogue_spec.md`.)

After fault clear, counters return to baseline via the drift formula.

---

## Validation

Counter declarations validated at sim startup:

1. Every counter has at least one vendor-applicable exposure (SNMP or gNMI)
2. Every role_applicable role exists in role taxonomy
3. baseline ∈ [min_val, max_val]
4. sample_interval_sec > 0
5. Every fault counter override references a declared counter

Failure → sim refuses to start.

---

## Historian integration

Twin's `counter_history` table (in `04-schema_addenda.md`) stores the time series. Schema-aligned with counter `name`. Forecasting agents (`historian.get_slope`) operate over this table.

Retention: 90 days per `04-schema_addenda.md`. Daily partition rotation in `09-operations_runtime.md`.

---

## Adding a new counter

1. Append entry to relevant role section above
2. Add YAML declaration under `src/sim/templates/metrics/{vendor}.yaml`
3. If new gNMI path: add to `01-vendor_specs.md` supported paths
4. If new SNMP OID: add to fault catalogue OID map (`02-fault_catalogue_spec.md`)
5. Add unit test exercising emission + parse + persistence
6. ADR if the counter introduces a new dimension (e.g. per-slice, per-tunnel)
