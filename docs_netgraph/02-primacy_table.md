# Primacy Table

Canonical primacy assignment per alarm type. The Ingest correlator uses these to elect the headline alarm within a Situation cluster.

Single source of truth — all references in other docs (fault catalogue, vendor parsers, cascade resolution) must align with this table.

Stored at runtime as `src/ingest/primacy.yaml`. Loaded once at startup; immutable for the process lifetime.

> **Naming convention.** This table lists **alarm types** (the message a syslog/SNMP source emits), which use short forms: `psu_fail`, `fan_fail`, `mac_flapping`, `chassis_degraded`. The corresponding **fault IDs** (root-cause classifications used by the fault catalogue and algorithm notes) use long forms: `power_supply_fail`, `fan_failure`, `mac_flap`, `chassis_fault`. A single fault commonly emits multiple alarm types. Don't conflate the two when grepping. See [02-fault_catalogue_seed.md](02-fault_catalogue_seed.md) for the fault_id ↔ alarm.type mapping per fault.

---

## Rule

When N alarms cluster into a Situation, the alarm with the **highest primacy value** becomes the headline. Lower-primacy alarms are evidence.

Tie-break: earliest `detected_at` wins. Second tie-break: lexicographic alarm_type.

---

## Full table (canonical)

| Primacy | Alarm type | Scope | Source |
|---|---|---|---|
| **95** | `transceiver_low_power` | Physical optical | Pre-alarm to fiber_cut; precedes interface loss |
| **95** | `transceiver_removed` | Physical hardware | Hard module fault; preempts cascade |
| **90** | `interface_down` | Physical L1/L2 | Standard root for link faults |
| **90** | `roadm_optical_loss` | Optical | ROADM wavelength loss |
| **85** | `device_unreachable` | Platform | Keepalive loss; entire device |
| **85** | `chassis_degraded` | Platform | Hardware degradation, post-PSU/fan |
| **85** | `thermal_critical` | Platform | Critical temperature crossed |
| **80** | `psu_fail` | Platform | PSU loss with redundancy |
| **78** | `thermal_warn` | Platform | Warning temperature crossed |
| **78** | `transceiver_low_power_warning` | Optical | Pre-fault optical degradation |
| **75** | `fan_fail` | Platform | Fan loss; redundancy continues |
| **70** | `linecard_down` | Platform | Linecard crash |
| **65** | `memory_exhaustion` | Capacity | Memory pool low |
| **65** | `mpls_label_exhaustion` | MPLS | Label pool depleted |
| **60** | `lsp_down` | MPLS | Single LSP failure |
| **60** | `amp_gain_fail` | Optical | Amplifier failure |
| **60** | `bgp_rpki_invalid` | L3 Routing | RPKI validation failure (security signal) |
| **60** | `bpdu_guard_triggered` | L2 | Port disabled by guard |
| **60** | `sr_policy_down` | SR/MPLS | SR-TE policy operationally down — all candidate paths failed (shares primacy band with `lsp_down`; SR analogue) |
| **60** | `sid_collision` | SR/L3 Routing | Two devices announce the same Node-SID / Adj-SID — config fault breaks SR forwarding globally |
| **55** | `bgp_session_drop` | L3 Routing | Single peer session loss |
| **55** | `ldp_session_drop` | MPLS | LDP peer loss |
| **55** | `rsvp_session_fail` | MPLS | RSVP-TE session loss |
| **55** | `sr_te_lsp_signalling_fail` | SR/MPLS | PCEP / SR-PCE signalling failed — cannot establish SR-TE LSP (shares band with `rsvp_session_fail`) |
| **55** | `flex_algo_plane_partition` | SR/L3 Routing | FlexAlgo plane partitioned — not all member devices reach each other under the algo's constraint set |
| **50** | `ospf_adjacency_loss` | L3 Routing | OSPF adjacency dropped |
| **50** | `ospf_dead` | L3 Routing | OSPF dead-timer expired (cascade symptom of L1 loss) |
| **50** | `ospf_lsa_flood` | L3 Routing | LSA storm |
| **50** | `isis_dead` | L3 Routing | ISIS hello dead-timer expired (cascade symptom of L1 loss) |
| **50** | `ddos_detected` | Security | Volumetric attack |
| **50** | `arp_spoofing` | L2/Security | ARP cache anomaly |
| **50** | `syn_flood` | L4/Security | SYN rate spike |
| **50** | `unauthorized_access_attempt` | Security | Failed-auth spike |
| **50** | `mac_table_overflow` | L2 | MAC table full |
| **50** | `amf_overload` | 5G Core | AMF rejection rate up |
| **50** | `smf_session_failure` | 5G Core | PDU session failures |
| **50** | `upf_dataplane_drop` | 5G Core | UPF packet drop |
| **45** | `isis_adjacency_loss` | L3 Routing | ISIS adjacency dropped |
| **45** | `lacp_member_down` | L2 | Bundle member down |
| **45** | `ausf_auth_failure` | 5G Core/Security | 5G AKA failure |
| **40** | `mac_flapping` | L2 | MAC moving between ports |
| **40** | `vlan_mismatch` | L2 | VLAN config inconsistent |
| **35** | `stp_topology_change` | L2 | STP reconverged |
| **35** | `isis_metric_mismatch` | L3 Routing | Metric inconsistency |
| **35** | `sr_policy_path_miscompute` | SR/MPLS | SR policy computed path diverges from operator intent (informational; shares band with `isis_metric_mismatch`) |
| **30** | `bgp_lost` | L3 Routing | BGP propagation loss (cascade symptom of L1) |
| **30** | `network_slice_breach` | 5G Core/SLA | Slice KPI breach |
| **25** | `route_loop_detected` | L3 Routing | TTL expiry spike |
| **25** | `bgp_dampened` | L3 Routing | Route suppressed by dampening |
| **25** | `blackhole_detected` | L3 Routing | Service-level loss inferred |
| **20** | `interface_congestion` | Performance | Utilisation > 85% |
| **20** | `qos_drops` | Performance | Per-class drop counter |
| **20** | `buffer_overrun` | Performance | Buffer drop counter |
| **20** | `jitter_spike` | Performance | Latency variance |
| **20** | `te_tunnel_reoptimization` | MPLS | LSP path recompute (informational) |
| **20** | `vnf_resource_starvation` | Virtual | VNF metric squeeze |
| **15** | `high_cpu` | Capacity | CPU pegged |
| **15** | `vnf_memory_leak` | Virtual | VNF memory trend |
| **15** | `config_drift` | Configuration | Running config != golden |
| **10** | `bgp_flapping` | L3 Routing | Repeated state changes (suppress via dampening) |
| **5** | `interface_up` | Recovery | State change (recovery cascade) |
| **5** | `bgp_established` | Recovery | Recovery |
| **5** | `ospf_adjacency_up` | Recovery | Recovery |
| **5** | `isis_adjacency_up` | Recovery | Recovery |
| **5** | `lsp_up` | Recovery | Recovery |
| **5** | `transceiver_recovered` | Recovery | Recovery |
| **5** | `psu_recovered` | Recovery | Recovery |
| **5** | `fan_recovered` | Recovery | Recovery |
| **5** | `thermal_normal` | Recovery | Recovery |
| **5** | `mac_stable` | Recovery | Recovery |
| **5** | `route_normal` | Recovery | Recovery |
| **5** | `service_restored` | Recovery | Recovery |
| **5** | `device_reachable` | Recovery | Recovery |
| **5** | `bgp_rpki_valid` | Recovery | Recovery |
| **5** | `sr_policy_up` | Recovery | SR policy returned to operational state |
| **5** | `sr_te_lsp_signalled` | Recovery | SR-TE LSP successfully signalled |
| **5** | `flex_algo_plane_converged` | Recovery | FlexAlgo plane reconverged across all members |
| **5** | `sid_resolved` | Recovery | SID collision cleared (one device renumbered or removed) |
| **5** | `sr_policy_path_correct` | Recovery | SR policy now computes the operator-intended path |

---

## Special cases

### `transceiver_low_power` (primacy 95) vs `interface_down` (primacy 90)

Optical degradation precedes hard link loss in real systems. For `fiber_cut`-class faults, both alarms fire — but operators expect `interface_down` to be the headline. The correlator applies a whitelist rule:

```python
WHITELIST_PREAMBLES = {
    "fiber_cut": ["transceiver_low_power"],
    "transceiver_failure": ["transceiver_low_power"],
}
```

When the cluster matches a whitelisted fault pattern, the preamble alarm is treated as evidence and the next-highest primacy alarm becomes headline.

> The strict-max-primacy rule was **dropped** by [ADR-0018](adr/0018-cascade-primacy-lint.md) (cascade alarms on neighbour devices may legitimately exceed the primary's primacy). This whitelist still applies to same-device preambles and is unrelated to the cross-device cascade question.

### Recovery alarms

All recovery alarms share primacy 5 — they never headline. They're evidence of a Situation closing.

### Predicted alarms

Alarms emitted by the Alarm Prediction Agent use `trigger_state="PREDICTED"` and inherit the primacy of the predicted alarm. They headline their own pre-emptive Situations.

---

## Validation gate at correlator load

```python
def validate_primacy_table(table):
    for alarm_type, primacy in table.items():
        assert 0 <= primacy <= 100, f"primacy out of range: {alarm_type}={primacy}"
    assert len(set(table.keys())) == len(table), "duplicate alarm types"
    # Cross-check against fault catalogue
    for fault in fault_catalogue:
        for cascade_step in fault.cascade + fault.recovery_cascade:
            assert cascade_step.alarm in table, f"fault {fault.fault_id} references unknown alarm: {cascade_step.alarm}"
```

Failure → ingest refuses to start.

---

## Adding new alarm types

1. Add row to this table (must be unique primacy or explicit rationale for collision)
2. Update `01-vendor_specs.md` parser regex map to include the new mnemonic
3. Update fault catalogue if the alarm is part of a fault cascade
4. Update `02-cascade_resolution.md` if it introduces a new selector
5. Add unit test in `tests/ingest/test_primacy.py`

---

## Maintenance principle

Primacy values are stable: once assigned, do not change. Adding new alarms uses unassigned slots. Re-numbering breaks past audit trails and wiki references to specific primacy values.

If the entire scale needs revision: new ADR, document migration plan, scripted update to all wiki references.
