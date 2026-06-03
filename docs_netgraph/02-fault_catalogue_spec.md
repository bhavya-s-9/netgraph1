# Fault Catalogue Specification

The JSON schema and content rules for the ~50 fault definitions. Includes CVE references for security faults and real MIB OID assignments per fault.

---

## File location and load

```
data/fault_catalogue.json
```

Loaded by sim at startup, Pydantic-validated, then exposed via `GET /sim/faults/catalogue`.

---

## JSON schema

```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "type": "object",
  "properties": {
    "version": { "type": "string" },
    "faults": {
      "type": "array",
      "items": { "$ref": "#/definitions/Fault" }
    }
  },
  "required": ["version", "faults"],
  "definitions": {
    "Fault": {
      "type": "object",
      "properties": {
        "fault_id":          { "type": "string", "pattern": "^[a-z][a-z0-9_]+$" },
        "category":          { "enum": ["Physical","Hardware","L2","L3 Routing","MPLS","Capacity","Performance","Security","Virtual","5G Core","Configuration","Optical"] },
        "severity":          { "enum": ["critical","high","medium","low"] },
        "urgency":           { "enum": ["immediate","standard","scheduled"] },
        "affected_layer":    { "enum": ["Physical","L2","L3","MPLS","5G","Service","Config","Security","Virtual","Optical"] },
        "applicable_roles":  { "type": "array", "items": { "type": "string" } },
        "applicable_vendors":{ "type": "array", "items": { "type": "string" } },
        "primary_alarm": {
          "type": "object",
          "properties": {
            "type":     { "type": "string" },
            "target":   { "type": "string" },
            "primacy":  { "type": "integer" }
          },
          "required": ["type", "target", "primacy"]
        },
        "cascade": {
          "type": "array",
          "items": {
            "type": "object",
            "properties": {
              "delay_ms": { "type": "integer", "minimum": 0 },
              "alarm":    { "type": "string" },
              "target":   { "type": "string" },
              "primacy":  { "type": "integer" }
            },
            "required": ["delay_ms", "alarm", "target", "primacy"]
          }
        },
        "recovery_cascade": {
          "type": "array",
          "items": { "$ref": "#/definitions/CascadeStep" }
        },
        "snmp_oids": {
          "type": "array",
          "items": {
            "type": "object",
            "properties": {
              "vendor": { "type": "string" },
              "oid":    { "type": "string", "pattern": "^[0-9.]+$" },
              "varbinds": { "type": "object" }
            }
          }
        },
        "syslog_templates": {
          "type": "object",
          "additionalProperties": { "type": "string" }
        },
        "gnmi_paths": {
          "type": "array",
          "items": { "type": "string" }
        },
        "intent_for_resolution": { "type": ["string", "null"] },
        "agent_fixable":         { "enum": ["yes", "no", "partial", "predictive"] },
        "duration_model":        { "enum": ["persistent","self_recovering","cascading"] },
        "self_recover_seconds":  { "type": ["integer", "null"] },
        "cascade_followup":      { "type": ["object", "null"] },
        "cve_references":        { "type": "array", "items": { "type": "string", "pattern": "^CVE-[0-9]{4}-[0-9]+$" } },
        "specification_refs":    { "type": "array", "items": { "type": "string" } },
        "description":           { "type": "string", "minLength": 20 }
      },
      "required": [
        "fault_id","category","severity","urgency","affected_layer",
        "applicable_roles","applicable_vendors",
        "primary_alarm","cascade","recovery_cascade",
        "snmp_oids","syslog_templates","gnmi_paths",
        "intent_for_resolution","agent_fixable","duration_model","description"
      ]
    }
  }
}
```

---

## Example entry — `fiber_cut`

```json
{
  "fault_id": "fiber_cut",
  "category": "Physical",
  "severity": "critical",
  "urgency": "immediate",
  "affected_layer": "Physical",
  "applicable_roles": ["P", "PE", "RR", "AGG_SW", "ROADM"],
  "applicable_vendors": ["cisco_iosxe","cisco_iosxr","nokia_sros","juniper_junos","huawei_vrp"],
  "primary_alarm": {
    "type": "interface_down",
    "target": "primary",
    "primacy": 90
  },
  "cascade": [
    { "delay_ms": 100,  "alarm": "transceiver_low_power", "target": "primary",               "primacy": 95 },
    { "delay_ms": 500,  "alarm": "bgp_lost",              "target": "bgp_peers_over_link",   "primacy": 30 },
    { "delay_ms": 800,  "alarm": "ospf_dead",             "target": "ospf_neighbors_on_interface", "primacy": 50 },
    { "delay_ms": 1200, "alarm": "isis_dead",             "target": "isis_neighbors_on_interface", "primacy": 45 }
  ],
  "recovery_cascade": [
    { "delay_ms": 0,    "alarm": "transceiver_recovered", "target": "primary",               "primacy": 5 },
    { "delay_ms": 200,  "alarm": "interface_up",          "target": "primary",               "primacy": 5 },
    { "delay_ms": 1000, "alarm": "bgp_established",       "target": "bgp_peers_over_link",   "primacy": 5 },
    { "delay_ms": 1500, "alarm": "ospf_adjacency_up",     "target": "ospf_neighbors_on_interface", "primacy": 5 }
  ],
  "snmp_oids": [
    { "vendor": "cisco_iosxe",   "oid": "1.3.6.1.6.3.1.1.5.3", "varbinds": {"ifIndex": "<INTERFACE_IFINDEX>", "ifAdminStatus": 1, "ifOperStatus": 2} },
    { "vendor": "cisco_iosxr",   "oid": "1.3.6.1.6.3.1.1.5.3", "varbinds": {"ifIndex": "<INTERFACE_IFINDEX>", "ifAdminStatus": 1, "ifOperStatus": 2} },
    { "vendor": "nokia_sros",    "oid": "1.3.6.1.4.1.6527.3.1.3.4.1.0.4", "varbinds": {"tmnxPortName": "<INTERFACE>", "tmnxPortOperStatus": 2} },
    { "vendor": "juniper_junos", "oid": "1.3.6.1.4.1.2636.4.1.6", "varbinds": {"jnxIfOperStatus": 2, "ifName": "<INTERFACE>"} },
    { "vendor": "huawei_vrp",    "oid": "1.3.6.1.4.1.2011.5.25.41.1.1.4", "varbinds": {"hwIfMonitorOperStatus": 2, "ifName": "<INTERFACE>"} }
  ],
  "syslog_templates": {
    "cisco_iosxe":   "%LINK-3-UPDOWN: Interface {interface}, changed state to down",
    "cisco_iosxr":   "%PKT_INFRA-LINK-3-UPDOWN : Interface {interface}, changed state to Down",
    "nokia_sros":    "Base PORT-3-tmnxPortStateChangeProcessed [Port {interface}]: Port state changed to down",
    "juniper_junos": "SNMP_TRAP_LINK_DOWN: ifIndex {ifindex}, ifAdminStatus up(1), ifOperStatus down(2), ifName {interface}",
    "huawei_vrp":    "%%01IFNET/3/LINK_STATE(l): The line protocol IP on the interface {interface} has entered the DOWN state."
  },
  "gnmi_paths": [
    "/interfaces/interface[name={interface}]/state/oper-status",
    "/interfaces/interface[name={interface}]/state/last-change"
  ],
  "intent_for_resolution": "traffic_failover",
  "agent_fixable": "partial",
  "duration_model": "persistent",
  "self_recover_seconds": null,
  "cascade_followup": null,
  "cve_references": [],
  "specification_refs": ["RFC 2863 (IF-MIB)", "ITU-T G.694.1"],
  "description": "Physical fiber severed between two devices. Optical signal lost; transceiver reports low/no power; interface enters operational DOWN; routing adjacencies dissolve."
}
```

---

## Security faults — CVE references

| Fault | CVE references |
|---|---|
| `bgp_hijack` | CVE-2019-9512 (BGP related implementation flaws – class), historical incident references AS7007/1997, YouTube/2008 |
| `arp_spoofing` | CVE-2015-3236 (DAI bypass class) |
| `syn_flood` | RFC 4987 (informational mitigations) |
| `unauthorized_access_attempt` | CVE-2017-3881 (Cisco Smart Install RCE), CVE-2020-3158 |
| `prefix_leak` | RFC 7908 (no CVE; design class) |
| `ddos_attack` | RFC 4732 (DDoS considerations) |
| `unauthorized_config_change` | (varies; commonly CVE-2018-0156 IOS XE class) |

CVEs are illustrative for realism. Sim does not reproduce exploit code.

---

## SNMP OID coverage table (selected highlights)

| Fault | Cisco | Nokia | Juniper | Huawei |
|---|---|---|---|---|
| `interface_down`           | 1.3.6.1.6.3.1.1.5.3 | 1.3.6.1.4.1.6527.3.1.3.4.1.0.4 | 1.3.6.1.4.1.2636.4.1.6 | 1.3.6.1.4.1.2011.5.25.41.1.1.4 |
| `interface_up`             | 1.3.6.1.6.3.1.1.5.4 | 1.3.6.1.4.1.6527.3.1.3.4.1.0.5 | 1.3.6.1.4.1.2636.4.1.7 | 1.3.6.1.4.1.2011.5.25.41.1.1.5 |
| `bgp_session_drop`         | 1.3.6.1.2.1.15.7.2 (bgpBackwardTransition) | 1.3.6.1.4.1.6527.3.1.3.14.1.0.4 | 1.3.6.1.4.1.2636.5.1.1.2 | 1.3.6.1.4.1.2011.5.25.177.1.1 |
| `ospf_adjacency_loss`      | 1.3.6.1.2.1.14.16.2.2 (ospfNbrStateChange) | (same standard) | (same) | (same) |
| `isis_adjacency_loss`      | 1.3.6.1.3.37.2.0.17 (isisAdjacencyChange) | (same) | (same) | (same) |
| `linecard_crash`           | 1.3.6.1.4.1.9.9.117.2.0.2 (ciscoEnvMonModuleStatusChange) | 1.3.6.1.4.1.6527.3.1.3.5 | 1.3.6.1.4.1.2636.4.5.6 | 1.3.6.1.4.1.2011.5.25.31.1 |
| `power_supply_fail`        | 1.3.6.1.4.1.9.9.13.1.5 (ciscoEnvMonSupplyStatusChange) | 1.3.6.1.4.1.6527.3.1.3.13.1 | 1.3.6.1.4.1.2636.3.1.13 | 1.3.6.1.4.1.2011.5.25.31.1.4 |
| `thermal_alarm`            | 1.3.6.1.4.1.9.9.13.1.3 (ciscoEnvMonTemperatureStatusChange) | 1.3.6.1.4.1.6527.3.1.3.10 | 1.3.6.1.4.1.2636.3.1.13.1.6 | 1.3.6.1.4.1.2011.5.25.31.1.1 |
| `mpls_lsp_down`            | 1.3.6.1.4.1.9.10.106 (CISCO-MPLS-TE-MIB) | 1.3.6.1.4.1.6527.3.1.3.6 | 1.3.6.1.4.1.2636.3.36 | 1.3.6.1.4.1.2011.5.25.121 |
| `ldp_session_drop`         | 1.3.6.1.4.1.9.10.65 (CISCO-MPLS-LDP-MIB) | 1.3.6.1.4.1.6527.3.1.3.6.2 | 1.3.6.1.4.1.2636.3.36.1 | 1.3.6.1.4.1.2011.5.25.121.4 |
| `5g_amf_overload`          | n/a | n/a | n/a | n/a (3GPP TS 28.532 alarm IRP, not SNMP) |

Full table maintained in `data/fault_catalogue.json`. Validation: every fault must list an OID for each declared `applicable_vendor` where SNMP is the primary mechanism for that vendor.

---

## Specification references per fault category

| Category | Refs |
|---|---|
| L3 Routing — BGP | RFC 4271, RFC 4760, RFC 6286, RFC 4724 (graceful restart) |
| L3 Routing — OSPF | RFC 2328, RFC 5340 (OSPFv3) |
| L3 Routing — ISIS | ISO 10589, RFC 1142, RFC 5301 |
| MPLS | RFC 3031, RFC 3209 (RSVP-TE), RFC 5036 (LDP), RFC 4090 (FRR) |
| 5G Core | 3GPP TS 23.501, TS 23.502, TS 28.530, TS 28.532, TS 29.500 series |
| Optical | ITU-T G.694.1, G.671, G.798 |
| Security | RFC 7908 (route leaks), RFC 4987 (SYN flood), CVE corpus |
| Capacity | None — observational |

---

## Validation gates at load

1. Every fault has a unique `fault_id`
2. Every fault declares at least one `applicable_vendor`
3. Every applicable vendor has a `syslog_template` and an `snmp_oid` entry
4. Every cascade step's `target` is a recognised selector (see `cascade_resolution.md`)
5. Primary alarm primacy is the highest in the cascade (with `transceiver_low_power` whitelist exception)
6. `intent_for_resolution` references a real intent from `intent_catalogue.md` or is `null`
7. `recovery_cascade` mirrors the cascade structurally
8. CVE strings match the regex pattern

Load failure: sim refuses to start; error message lists every validation failure.

---

## ~50 fault IDs (canonical list)

```
fiber_cut, transceiver_degraded, transceiver_failure,
power_supply_fail, fan_failure, thermal_alarm, linecard_crash, chassis_fault,
mac_flap, stp_topology_change, vlan_misconfig, lacp_negotiation_fail, bpdu_guard_trigger, mac_address_table_full,
bgp_flap, bgp_session_drop, bgp_route_dampening, bgp_hijack, ospf_adjacency_loss, ospf_lsa_storm,
isis_adjacency_loss, isis_metric_misconfig, route_loop, black_hole_route, prefix_leak,
lsp_down, te_tunnel_reoptimization, ldp_session_drop, rsvp_session_fail, mpls_label_exhaustion,
high_cpu, memory_exhaustion, interface_congestion, buffer_overrun, qos_drops, jitter_spike,
ddos_attack, arp_spoofing, syn_flood, unauthorized_access_attempt,
vnf_crash, vnf_memory_leak, hypervisor_lost, vnf_resource_starvation,
amf_overload, smf_session_failure, upf_dataplane_drop, nrf_service_unavailable, ausf_auth_failure, network_slice_breach,
config_drift, unauthorized_config_change,
roadm_optical_loss, amp_gain_fail, dwdm_wavelength_drift
```

Count: 54. Catalogue lock at this set unless ADR records a change.

---

## Adding a new fault

1. Append entry to `data/fault_catalogue.json` matching the schema
2. Add syslog regex to the relevant vendor's fixtures
3. Add cascade scheduling test in `tests/sim/test_cascade.py`
4. Add Ingest correlator test if a new alarm type is introduced
5. Add ADR if cascade introduces a new selector
6. Run catalogue lint: `python scripts/lint_fault_catalogue.py`
