# Failure Scenarios

The ~50 fault types modelled in the simulator. Categorised, with symptoms, propagation, and resolution intent.

Each fault declares:
- `fault_id` — stable identifier
- `category` — taxonomic group
- `severity` — critical / high / medium / low
- `urgency` — immediate / standard / scheduled
- `affected_layer` — Physical / L2 / L3 / MPLS / 5G / Service / Config / Security
- `propagation` — which alarms cascade and in what order
- `intent_for_resolution` — what NAPI should attempt
- `agent_fixable` — true if auto-remediation appropriate

> **Intent references in this file.** Where a scenario lists an intent not present in the 20-intent catalogue ([05-intent_catalogue.md](05-intent_catalogue.md)) — e.g. `linecard_restart`, `verify_root_priority`, `enable_rstp`, `apply_dampening` (shorthand for `apply_bgp_dampening`), `manual_escalation` — treat it as **out-of-catalogue / future v1.1**. `manual_escalation` is a meta-action (agent gives up, route to on-call operator) rather than a NAPI intent. The remainder are candidates to extend the catalogue once the runtime stabilises.

---

## Physical and Hardware (8)

### `fiber_cut`
- **Category**: Physical
- **Severity**: critical
- **Symptoms**: `interface_down` (primacy 90), `transceiver_low_power` followed by `bgp_lost`, `ospf_dead`, `isis_dead`
- **Propagation**: all sessions over the link drop within seconds
- **Intent**: `traffic_failover` (bump ISIS/OSPF metric on parallel path) or `manual_escalation` (fibre crew dispatch)
- **Agent fixable**: partial — traffic engineering yes, physical repair no

### `transceiver_degraded`
- **Category**: Hardware
- **Severity**: high
- **Symptoms**: `transceiver_low_power` (primacy 95), slow error counter increase, eventual `interface_down`
- **Propagation**: errors precede interface loss by minutes/hours (predictable)
- **Intent**: `manual_escalation` to replace optic
- **Agent fixable**: predictive only

### `transceiver_failure`
- **Category**: Hardware
- **Severity**: critical
- **Symptoms**: `interface_down`, `transceiver_offline`
- **Propagation**: hard fail with no warning
- **Intent**: `manual_escalation`
- **Agent fixable**: no

### `power_supply_fail`
- **Category**: Hardware
- **Severity**: high
- **Symptoms**: `power_supply_fault`, chassis temperature changes
- **Propagation**: if redundant PSU absent → device crash
- **Intent**: `manual_escalation`
- **Agent fixable**: no

### `fan_failure`
- **Category**: Hardware
- **Severity**: medium
- **Symptoms**: `fan_speed_loss`, temperature trend rising
- **Propagation**: thermal alarms within hours if not addressed
- **Intent**: `manual_escalation`
- **Agent fixable**: predictive (thermal alarm prediction)

### `thermal_alarm`
- **Category**: Hardware
- **Severity**: high
- **Symptoms**: `temperature_threshold_exceeded`, possible automatic line card shutdown
- **Propagation**: card-level failures if thermal protection triggers
- **Intent**: `manual_escalation` + load-shed via traffic_failover
- **Agent fixable**: partial

### `linecard_crash`
- **Category**: Hardware
- **Severity**: critical
- **Symptoms**: `linecard_offline`, all interfaces on card down
- **Propagation**: BGP/OSPF/ISIS on those interfaces drops
- **Intent**: `linecard_restart` or `manual_escalation`
- **Agent fixable**: yes (restart attempt) + escalation if recurring

### `chassis_fault`
- **Category**: Hardware
- **Severity**: critical
- **Symptoms**: device unreachable, possible coordinated alarm storm before total silence
- **Propagation**: all sessions on the device drop
- **Intent**: `manual_escalation` + traffic redirect via metric bump on adjacent devices
- **Agent fixable**: partial (redirect yes, repair no)

---

## Layer 2 (6)

### `mac_flap`
- **Category**: L2
- **Severity**: medium
- **Symptoms**: same MAC repeatedly learned on different ports
- **Propagation**: possible storm, MAC table thrashing
- **Intent**: `disable_offending_port` or `enable_storm_control`
- **Agent fixable**: yes

### `stp_topology_change`
- **Category**: L2
- **Severity**: medium
- **Symptoms**: `stp_topology_change_event`, brief connectivity loss during reconvergence
- **Propagation**: bridged segment goes through STP convergence window
- **Intent**: `verify_root_priority` or `enable_rstp`
- **Agent fixable**: partial

### `vlan_misconfig`
- **Category**: L2 / Config
- **Severity**: high
- **Symptoms**: traffic dropped on misaligned VLAN tags
- **Propagation**: affected services unreachable
- **Intent**: `push_corrected_vlan_config`
- **Agent fixable**: yes (after config drift detection)

### `lacp_negotiation_fail`
- **Category**: L2
- **Severity**: medium
- **Symptoms**: `lacp_member_down`, reduced bundle capacity
- **Propagation**: load shifts to remaining members; if all fail, bundle down
- **Intent**: `bundle_member_recovery` or `manual_escalation`
- **Agent fixable**: partial

### `bpdu_guard_trigger`
- **Category**: L2 / Security
- **Severity**: high
- **Symptoms**: port shut down by BPDU guard
- **Propagation**: connected device disconnects
- **Intent**: `unshut_after_validation` or `manual_escalation`
- **Agent fixable**: yes with safety gate

### `mac_address_table_full`
- **Category**: L2 / Capacity
- **Severity**: high
- **Symptoms**: MAC table overflow, flood for new addresses
- **Propagation**: broadcast storm risk
- **Intent**: `clear_mac_table` or `expand_capacity`
- **Agent fixable**: yes

---

## Layer 3 Routing (10)

### `bgp_flap`
- **Category**: L3 Routing
- **Severity**: high
- **Symptoms**: BGP session Established → Idle → Established repeatedly
- **Propagation**: route table churn, downstream propagation, possible dampening
- **Intent**: `clear_bgp_neighbor` or `apply_dampening`
- **Agent fixable**: yes

### `bgp_session_drop`
- **Category**: L3 Routing
- **Severity**: high
- **Symptoms**: single session goes Down and stays Down
- **Propagation**: prefixes from that peer withdrawn
- **Intent**: `clear_bgp_neighbor` or `manual_escalation`
- **Agent fixable**: yes

### `bgp_route_dampening`
- **Category**: L3 Routing
- **Severity**: medium
- **Symptoms**: specific prefixes suppressed despite stable session
- **Propagation**: reachability lost to dampened prefixes
- **Intent**: `unsuppress_prefix` or wait for natural recovery
- **Agent fixable**: yes

### `bgp_hijack`
- **Category**: L3 Routing / Security
- **Severity**: critical
- **Symptoms**: unexpected ASN announces a prefix we own or rely on
- **Propagation**: traffic mis-routed
- **Intent**: `apply_rpki_filter` or `manual_escalation` urgent
- **Agent fixable**: partial

### `ospf_adjacency_loss`
- **Category**: L3 Routing
- **Severity**: high
- **Symptoms**: `ospf_neighbor_down`, dead-timer expiry
- **Propagation**: OSPF database recompute, possible micro-loops
- **Intent**: `clear_ospf_process` or `manual_escalation`
- **Agent fixable**: yes

### `ospf_lsa_storm`
- **Category**: L3 Routing
- **Severity**: critical
- **Symptoms**: high rate of LSAs, CPU spike on OSPF process
- **Propagation**: area-wide instability
- **Intent**: `rate_limit_lsa` or `isolate_offending_router`
- **Agent fixable**: partial

### `isis_adjacency_loss`
- **Category**: L3 Routing
- **Severity**: high
- **Symptoms**: `isis_neighbor_down`
- **Propagation**: SPF recompute, traffic re-routes
- **Intent**: `clear_isis_neighbor` or `manual_escalation`
- **Agent fixable**: yes

### `isis_metric_misconfig`
- **Category**: L3 Routing / Config
- **Severity**: medium
- **Symptoms**: suboptimal paths used, congestion on unexpected links
- **Propagation**: traffic engineering misalignment
- **Intent**: `correct_isis_metric`
- **Agent fixable**: yes (after drift detection)

### `route_loop`
- **Category**: L3 Routing
- **Severity**: critical
- **Symptoms**: TTL expiry on packets, throughput collapse
- **Propagation**: until TTL exhausts, traffic cycles
- **Intent**: `correct_routing_policy` or `manual_escalation`
- **Agent fixable**: partial

### `black_hole_route`
- **Category**: L3 Routing
- **Severity**: critical
- **Symptoms**: traffic disappears (counters incremented, no delivery)
- **Propagation**: silent — only detected via SLA monitoring
- **Intent**: `add_corrective_static_route` or `manual_escalation`
- **Agent fixable**: yes

### `prefix_leak`
- **Category**: L3 Routing / Security
- **Severity**: high
- **Symptoms**: internal prefix announced externally
- **Propagation**: traffic engineering disruption
- **Intent**: `apply_prefix_filter`
- **Agent fixable**: yes

---

## MPLS and Traffic Engineering (5)

### `lsp_down`
- **Category**: MPLS
- **Severity**: high
- **Symptoms**: `lsp_state_down`, traffic shifts to backup tunnel
- **Propagation**: services on the LSP degraded
- **Intent**: `re_signal_lsp` or `swap_to_backup_tunnel`
- **Agent fixable**: yes

### `te_tunnel_reoptimization`
- **Category**: MPLS / Capacity
- **Severity**: low
- **Symptoms**: routine path recomputation event
- **Propagation**: brief traffic shift
- **Intent**: typically informational; `force_reoptimize` if needed
- **Agent fixable**: yes

### `ldp_session_drop`
- **Category**: MPLS
- **Severity**: high
- **Symptoms**: `ldp_peer_down`, label exchange halts
- **Propagation**: label-switched paths affected
- **Intent**: `clear_ldp_session` or `manual_escalation`
- **Agent fixable**: yes

### `rsvp_session_fail`
- **Category**: MPLS
- **Severity**: high
- **Symptoms**: `rsvp_session_down`, LSP teardown
- **Propagation**: bandwidth reservation lost
- **Intent**: `re_signal_path` or `manual_escalation`
- **Agent fixable**: yes

### `mpls_label_exhaustion`
- **Category**: MPLS / Capacity
- **Severity**: critical
- **Symptoms**: label pool depleted, new LSPs fail to establish
- **Propagation**: service activation failures
- **Intent**: `redistribute_labels` or `expand_label_pool`
- **Agent fixable**: partial

---

## Capacity and Performance (6)

### `high_cpu`
- **Category**: Capacity
- **Severity**: high
- **Symptoms**: CPU sustained above 90%, control-plane drops, BGP/OSPF flaps
- **Propagation**: cascading session flaps
- **Intent**: `restart_offending_process` or `manual_escalation`
- **Agent fixable**: yes

### `memory_exhaustion`
- **Category**: Capacity
- **Severity**: critical
- **Symptoms**: memory above 95%, possible OOM crash
- **Propagation**: device may crash
- **Intent**: `restart_process` or `manual_escalation` urgent
- **Agent fixable**: partial

### `interface_congestion`
- **Category**: Performance
- **Severity**: medium
- **Symptoms**: utilisation above 85%, queue drops, latency increase
- **Propagation**: services degrade
- **Intent**: `traffic_failover` (metric bump) or `expand_capacity`
- **Agent fixable**: yes

### `buffer_overrun`
- **Category**: Performance
- **Severity**: medium
- **Symptoms**: interface buffer drop counters increase
- **Propagation**: jitter, packet loss
- **Intent**: `qos_policy_adjustment`
- **Agent fixable**: yes

### `qos_drops`
- **Category**: Performance
- **Severity**: medium
- **Symptoms**: per-class drop counters increase
- **Propagation**: SLA degradation for affected classes
- **Intent**: `qos_policy_review` or `expand_capacity`
- **Agent fixable**: partial

### `jitter_spike`
- **Category**: Performance
- **Severity**: medium
- **Symptoms**: latency variability rising
- **Propagation**: voice/real-time services affected
- **Intent**: `path_optimisation` or `qos_adjustment`
- **Agent fixable**: partial

---

## Security (4)

### `ddos_attack`
- **Category**: Security
- **Severity**: critical
- **Symptoms**: anomalous traffic rate, source IP diversity, SYN flood signature
- **Propagation**: link congestion, customer-facing degradation
- **Intent**: `blackhole_route` or `scrub_traffic` (via cleaning service)
- **Agent fixable**: yes

### `arp_spoofing`
- **Category**: Security / L2
- **Severity**: high
- **Symptoms**: ARP cache anomalies, MAC-IP binding inconsistency
- **Propagation**: traffic interception possible
- **Intent**: `enable_dynamic_arp_inspection` or `manual_escalation`
- **Agent fixable**: partial

### `syn_flood`
- **Category**: Security
- **Severity**: high
- **Symptoms**: high SYN rate, half-open connections rising
- **Propagation**: target device resource exhaustion
- **Intent**: `enable_syn_cookies` or `rate_limit`
- **Agent fixable**: yes

### `unauthorized_access_attempt`
- **Category**: Security
- **Severity**: high
- **Symptoms**: failed login spike, SSH brute force pattern
- **Propagation**: account-targeting; possible lateral movement if successful
- **Intent**: `block_source_ip` or `manual_escalation`
- **Agent fixable**: yes

---

## VNF / Virtual (4)

### `vnf_crash`
- **Category**: Virtual
- **Severity**: high
- **Symptoms**: VNF unreachable, hypervisor reports stopped instance
- **Propagation**: services on that VNF degraded
- **Intent**: `restart_vnf` or `redeploy_vnf`
- **Agent fixable**: yes

### `vnf_memory_leak`
- **Category**: Virtual / Capacity
- **Severity**: medium
- **Symptoms**: gradual memory growth, eventual OOM
- **Propagation**: predictable failure trajectory
- **Intent**: `restart_vnf_scheduled`
- **Agent fixable**: predictive

### `hypervisor_lost`
- **Category**: Virtual
- **Severity**: critical
- **Symptoms**: all VNFs on host unreachable
- **Propagation**: simultaneous multi-service impact
- **Intent**: `manual_escalation` + redeploy VNFs elsewhere
- **Agent fixable**: partial (redeploy)

### `vnf_resource_starvation`
- **Category**: Virtual / Capacity
- **Severity**: medium
- **Symptoms**: VNF latency rising, queue depths growing, CPU above threshold
- **Propagation**: service degradation
- **Intent**: `scale_out` or `migrate_vnf`
- **Agent fixable**: yes

---

## 5G Core (6)

### `amf_overload`
- **Category**: 5G Core / Capacity
- **Severity**: critical
- **Symptoms**: AMF registration latency spike, N1 NAS rejection
- **Propagation**: UE registration failures
- **Intent**: `enable_amf_overload_control` (3GPP TS 23.501 §5.1.x) or `scale_out_amf`
- **Agent fixable**: yes

### `smf_session_failure`
- **Category**: 5G Core
- **Severity**: high
- **Symptoms**: PDU session establishment failure rate rising
- **Propagation**: 5G data services degraded
- **Intent**: `restart_smf` or `manual_escalation`
- **Agent fixable**: yes

### `upf_dataplane_drop`
- **Category**: 5G Core / Performance
- **Severity**: critical
- **Symptoms**: user-plane packet loss, GTP-U errors
- **Propagation**: customer-visible 5G service degradation
- **Intent**: `traffic_failover` to another UPF or `manual_escalation`
- **Agent fixable**: yes

### `nrf_service_unavailable`
- **Category**: 5G Core
- **Severity**: critical
- **Symptoms**: NFs fail to discover peers via NRF
- **Propagation**: cascading registration failures
- **Intent**: `restart_nrf` or `manual_escalation` urgent
- **Agent fixable**: yes

### `ausf_auth_failure`
- **Category**: 5G Core / Security
- **Severity**: high
- **Symptoms**: 5G AKA authentication rejection rate up
- **Propagation**: UE registration failures
- **Intent**: `verify_credentials` or `manual_escalation`
- **Agent fixable**: partial

### `network_slice_breach`
- **Category**: 5G Core / SLA
- **Severity**: high
- **Symptoms**: slice KPI (latency, throughput) below target
- **Propagation**: contractual SLA breach
- **Intent**: `re_engineer_slice` (3GPP TS 28.530)
- **Agent fixable**: yes

---

## Configuration (2)

### `config_drift`
- **Category**: Administrative / Config
- **Severity**: medium
- **Symptoms**: detected drift between running config and golden baseline
- **Propagation**: depends on what drifted; can be benign or catastrophic
- **Intent**: `rollback_to_golden` or `apply_template_correction`
- **Agent fixable**: yes (after Config Mgmt Agent diff)

### `unauthorized_config_change`
- **Category**: Administrative / Security
- **Severity**: high
- **Symptoms**: config change from unexpected user/source
- **Propagation**: could affect any feature
- **Intent**: `revert_change` + `manual_escalation`
- **Agent fixable**: partial

---

## Optical (3)

### `roadm_optical_loss`
- **Category**: Optical / Hardware
- **Severity**: critical
- **Symptoms**: wavelength channel signal loss, transit traffic lost
- **Propagation**: backbone capacity loss
- **Intent**: `switch_to_protection_path` or `manual_escalation`
- **Agent fixable**: partial

### `amp_gain_fail`
- **Category**: Optical / Hardware
- **Severity**: high
- **Symptoms**: signal degradation downstream, error rate rising
- **Propagation**: link degradation
- **Intent**: `manual_escalation` + traffic redirection
- **Agent fixable**: partial

### `dwdm_wavelength_drift`
- **Category**: Optical / Hardware
- **Severity**: medium
- **Symptoms**: wavelength channel drift, bit error rate slowly increasing
- **Propagation**: predictable failure trajectory
- **Intent**: `manual_escalation` for laser retune
- **Agent fixable**: predictive

---

## Summary count

| Category | Count |
|---|---|
| Physical / Hardware | 8 |
| L2 | 6 |
| L3 Routing | 10 |
| MPLS / TE | 5 |
| Capacity / Performance | 6 |
| Security | 4 |
| VNF | 4 |
| 5G Core | 6 |
| Configuration | 2 |
| Optical | 3 |
| **Total** | **54** |

Catalogue may be trimmed to ~50 by merging similar variants. Final number locked at iteration 2.

---

## Realism guarantee

Each fault's syslog templates are validated against real published vendor format examples. SNMP OIDs reference real MIBs. 5G fault behaviour matches 3GPP-specified semantics. No fabrication.
