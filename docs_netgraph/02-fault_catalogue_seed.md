# Fault Catalogue Seed — Full 59 Entries (54 baseline + 5 SR/FlexAlgo)

The complete content of `data/fault_catalogue.json`. Schema in `02-fault_catalogue_spec.md`. This file is the data the schema describes.

Per-fault sections show the JSON entry inline. Field semantics in the spec doc.

Vendor placeholder values use the `{interface}`, `{neighbor}`, etc. format substituted at injection time.

---

## Physical / Hardware (8)

### 1. `fiber_cut`

```json
{
  "fault_id": "fiber_cut",
  "category": "Physical",
  "severity": "critical",
  "urgency": "immediate",
  "affected_layer": "Physical",
  "applicable_roles": ["P","PE","RR","AGG_SW","ROADM"],
  "applicable_vendors": ["cisco_iosxe","cisco_iosxr","nokia_sros","juniper_junos","huawei_vrp"],
  "primary_alarm": {"type":"interface_down","target":"primary","primacy":90},
  "cascade": [
    {"delay_ms":100,"alarm":"transceiver_low_power","target":"primary","primacy":95},
    {"delay_ms":500,"alarm":"bgp_lost","target":"bgp_peers_over_link","primacy":30},
    {"delay_ms":800,"alarm":"ospf_dead","target":"ospf_neighbors_on_interface","primacy":50},
    {"delay_ms":1200,"alarm":"isis_dead","target":"isis_neighbors_on_interface","primacy":45}
  ],
  "recovery_cascade": [
    {"delay_ms":0,"alarm":"transceiver_recovered","target":"primary","primacy":5},
    {"delay_ms":200,"alarm":"interface_up","target":"primary","primacy":5},
    {"delay_ms":1000,"alarm":"bgp_established","target":"bgp_peers_over_link","primacy":5},
    {"delay_ms":1500,"alarm":"ospf_adjacency_up","target":"ospf_neighbors_on_interface","primacy":5}
  ],
  "snmp_oids": [
    {"vendor":"cisco_iosxe","oid":"1.3.6.1.6.3.1.1.5.3","varbinds":{"ifIndex":"<INTERFACE_IFINDEX>","ifOperStatus":2}},
    {"vendor":"cisco_iosxr","oid":"1.3.6.1.6.3.1.1.5.3","varbinds":{"ifIndex":"<INTERFACE_IFINDEX>","ifOperStatus":2}},
    {"vendor":"nokia_sros","oid":"1.3.6.1.4.1.6527.3.1.3.4.1.0.4","varbinds":{"tmnxPortName":"<INTERFACE>","tmnxPortOperStatus":2}},
    {"vendor":"juniper_junos","oid":"1.3.6.1.4.1.2636.4.1.6","varbinds":{"jnxIfOperStatus":2,"ifName":"<INTERFACE>"}},
    {"vendor":"huawei_vrp","oid":"1.3.6.1.4.1.2011.5.25.41.1.1.4","varbinds":{"hwIfMonitorOperStatus":2,"ifName":"<INTERFACE>"}}
  ],
  "syslog_templates": {
    "cisco_iosxe":"%LINK-3-UPDOWN: Interface {interface}, changed state to down",
    "cisco_iosxr":"%PKT_INFRA-LINK-3-UPDOWN : Interface {interface}, changed state to Down",
    "nokia_sros":"Base PORT-3-tmnxPortStateChangeProcessed [Port {interface}]: Port state changed to down",
    "juniper_junos":"SNMP_TRAP_LINK_DOWN: ifIndex {ifindex}, ifAdminStatus up(1), ifOperStatus down(2), ifName {interface}",
    "huawei_vrp":"%%01IFNET/3/LINK_STATE(l): The line protocol IP on the interface {interface} has entered the DOWN state."
  },
  "gnmi_paths":["/interfaces/interface[name={interface}]/state/oper-status","/interfaces/interface[name={interface}]/state/last-change"],
  "intent_for_resolution":"traffic_failover",
  "agent_fixable":"partial",
  "duration_model":"persistent",
  "self_recover_seconds":null,
  "cve_references":[],
  "specification_refs":["RFC 2863","ITU-T G.694.1"],
  "description":"Physical fibre severed between two devices. Optical signal lost; transceiver reports low/no power; interface enters operational DOWN; routing adjacencies dissolve."
}
```

### 2. `transceiver_degraded`

```json
{
  "fault_id":"transceiver_degraded",
  "category":"Hardware",
  "severity":"high",
  "urgency":"standard",
  "affected_layer":"Physical",
  "applicable_roles":["P","PE","RR","ROADM"],
  "applicable_vendors":["cisco_iosxe","cisco_iosxr","nokia_sros","juniper_junos","huawei_vrp"],
  "primary_alarm":{"type":"transceiver_low_power_warning","target":"primary","primacy":78},
  "cascade":[
    {"delay_ms":3600000,"alarm":"transceiver_low_power","target":"primary","primacy":95,"conditional":"unaddressed_after_60min"}
  ],
  "recovery_cascade":[{"delay_ms":0,"alarm":"transceiver_recovered","target":"primary","primacy":5}],
  "snmp_oids":[
    {"vendor":"cisco_iosxe","oid":"1.3.6.1.4.1.9.9.91.2.0.2","varbinds":{"ifIndex":"<IFINDEX>","entSensorValue":"<RX_DBM>"}},
    {"vendor":"cisco_iosxr","oid":"1.3.6.1.4.1.9.9.91.2.0.2","varbinds":{"ifIndex":"<IFINDEX>","entSensorValue":"<RX_DBM>"}},
    {"vendor":"nokia_sros","oid":"1.3.6.1.4.1.6527.3.1.3.4.1.0.6","varbinds":{"tmnxPortName":"<INTERFACE>"}},
    {"vendor":"juniper_junos","oid":"1.3.6.1.4.1.2636.4.5.0.1","varbinds":{"ifName":"<INTERFACE>"}},
    {"vendor":"huawei_vrp","oid":"1.3.6.1.4.1.2011.5.25.213.1.5","varbinds":{"ifName":"<INTERFACE>"}}
  ],
  "syslog_templates":{
    "cisco_iosxe":"%OPTICAL-4-RX_POWER_WARN: {interface}: Rx power {rx_dbm}dBm approaching threshold",
    "cisco_iosxr":"%L1-OPTICS-4-RX_POWER_WARN : Optics {interface}: Rx power degrading, current {rx_dbm}dBm",
    "nokia_sros":"PORT-4-tmnxPortRxOpticalPowerCrossed [Port {interface}]: Rx optical power {rx_dbm} dBm crossed warning threshold",
    "juniper_junos":"CHASSISD_OPTICAL_LOW_RX_WARNING: {interface}: Rx power {rx_dbm}dBm warning",
    "huawei_vrp":"%%01TRANSCEIVER/4/RX_POWER_WARN(l): Optical Rx power {rx_dbm}dBm on interface {interface} below pre-alarm threshold."
  },
  "gnmi_paths":["/interfaces/interface[name={interface}]/state/transceiver/state/input-power/instant"],
  "intent_for_resolution":"manual_escalation",
  "agent_fixable":"predictive",
  "duration_model":"cascading",
  "self_recover_seconds":null,
  "cve_references":[],
  "specification_refs":["ITU-T G.694.1","SFF-8472"],
  "description":"Optical transceiver Rx power trending below operational threshold. Predictable failure trajectory; agent should pre-emptively warn before fiber_cut conditions emerge."
}
```

### 3. `transceiver_failure`

```json
{
  "fault_id":"transceiver_failure",
  "category":"Hardware",
  "severity":"critical",
  "urgency":"immediate",
  "affected_layer":"Physical",
  "applicable_roles":["P","PE","RR","ROADM"],
  "applicable_vendors":["cisco_iosxe","cisco_iosxr","nokia_sros","juniper_junos","huawei_vrp"],
  "primary_alarm":{"type":"transceiver_removed","target":"primary","primacy":95},
  "cascade":[{"delay_ms":100,"alarm":"interface_down","target":"primary","primacy":90}],
  "recovery_cascade":[{"delay_ms":0,"alarm":"transceiver_present","target":"primary","primacy":5}],
  "snmp_oids":[
    {"vendor":"cisco_iosxe","oid":"1.3.6.1.4.1.9.9.117.2.0.3","varbinds":{"ifIndex":"<IFINDEX>"}},
    {"vendor":"cisco_iosxr","oid":"1.3.6.1.4.1.9.9.117.2.0.3","varbinds":{"ifIndex":"<IFINDEX>"}},
    {"vendor":"nokia_sros","oid":"1.3.6.1.4.1.6527.3.1.3.4.1.0.3","varbinds":{"tmnxPortName":"<INTERFACE>"}},
    {"vendor":"juniper_junos","oid":"1.3.6.1.4.1.2636.4.5.0.3","varbinds":{"ifName":"<INTERFACE>"}},
    {"vendor":"huawei_vrp","oid":"1.3.6.1.4.1.2011.5.25.213.1.6","varbinds":{"ifName":"<INTERFACE>"}}
  ],
  "syslog_templates":{
    "cisco_iosxe":"%PLATFORM-3-MODULE_REMOVED: Module {slot} SFP removed unexpectedly",
    "cisco_iosxr":"%L1-OPTICS-3-OPTIC_REMOVED : Optic in {interface} not detected",
    "nokia_sros":"PORT-1-tmnxPortSfpRemoved [Port {interface}]: SFP module removed or failed",
    "juniper_junos":"CHASSISD_SFP_REMOVED: {interface}: SFP module removed/failed",
    "huawei_vrp":"%%01TRANSCEIVER/3/MODULE_REMOVED(l): Transceiver removed or failed on interface {interface}."
  },
  "gnmi_paths":["/interfaces/interface[name={interface}]/state/transceiver/state/present"],
  "intent_for_resolution":"manual_escalation",
  "agent_fixable":"no",
  "duration_model":"persistent",
  "self_recover_seconds":null,
  "cve_references":[],
  "specification_refs":["SFF-8472"],
  "description":"Optical transceiver hard failure or removal. No predictive warning; instant interface loss. Requires field replacement."
}
```

### 4. `power_supply_fail`

```json
{
  "fault_id":"power_supply_fail",
  "category":"Hardware",
  "severity":"high",
  "urgency":"immediate",
  "affected_layer":"Physical",
  "applicable_roles":["P","PE","RR","AGG_SW","ROADM","MGMT_SW"],
  "applicable_vendors":["cisco_iosxe","cisco_iosxr","nokia_sros","juniper_junos","huawei_vrp"],
  "primary_alarm":{"type":"psu_fail","target":"primary","primacy":80},
  "cascade":[{"delay_ms":5000,"alarm":"chassis_degraded","target":"primary","primacy":85,"conditional":"no_redundant_psu"}],
  "recovery_cascade":[{"delay_ms":0,"alarm":"psu_recovered","target":"primary","primacy":5}],
  "snmp_oids":[
    {"vendor":"cisco_iosxe","oid":"1.3.6.1.4.1.9.9.13.1.5","varbinds":{"ciscoEnvMonSupplyStatusIndex":"<PSU>","ciscoEnvMonSupplyState":3}},
    {"vendor":"cisco_iosxr","oid":"1.3.6.1.4.1.9.9.13.1.5","varbinds":{"ciscoEnvMonSupplyStatusIndex":"<PSU>","ciscoEnvMonSupplyState":3}},
    {"vendor":"nokia_sros","oid":"1.3.6.1.4.1.6527.3.1.3.13.1","varbinds":{"tmnxPsuId":"<PSU>"}},
    {"vendor":"juniper_junos","oid":"1.3.6.1.4.1.2636.3.1.13.1.6","varbinds":{"jnxFruName":"PEM <PSU>","jnxFruState":7}},
    {"vendor":"huawei_vrp","oid":"1.3.6.1.4.1.2011.5.25.31.1.1.4","varbinds":{"hwEntityPwrId":"<PSU>","hwEntityPwrState":4}}
  ],
  "syslog_templates":{
    "cisco_iosxe":"%PLATFORM_ENV-1-PEM_FAIL: PEM {psu_id} failed",
    "cisco_iosxr":"%PKT_INFRA-FM-3-FAULT_MAJOR : POWER_MODULE_PEM_FAILURE: Power Module 0/PM{psu_id} has failed",
    "nokia_sros":"CHASSIS-1-tmnxPsuFailure [Psu {psu_id}]: Power supply has failed",
    "juniper_junos":"CHASSISD_PSU_FAILURE: PEM {psu_id} has failed",
    "huawei_vrp":"%%01DEVM/1/POWER_FAULT(l): Power module {psu_id} is in fault state."
  },
  "gnmi_paths":["/components/component[name=PSU{psu_id}]/state/oper-status"],
  "intent_for_resolution":"manual_escalation",
  "agent_fixable":"no",
  "duration_model":"persistent",
  "cve_references":[],
  "specification_refs":["RFC 4133 ENTITY-MIB"],
  "description":"Power supply unit failure. Redundant PSU continues to power chassis; non-redundant deployment risks total device loss within minutes."
}
```

### 5. `fan_failure`

```json
{
  "fault_id":"fan_failure",
  "category":"Hardware",
  "severity":"medium",
  "urgency":"standard",
  "affected_layer":"Physical",
  "applicable_roles":["P","PE","RR","AGG_SW","ROADM","MGMT_SW"],
  "applicable_vendors":["cisco_iosxe","cisco_iosxr","nokia_sros","juniper_junos","huawei_vrp"],
  "primary_alarm":{"type":"fan_fail","target":"primary","primacy":75},
  "cascade":[{"delay_ms":1800000,"alarm":"thermal_warn","target":"primary","primacy":78,"conditional":"unaddressed"}],
  "recovery_cascade":[{"delay_ms":0,"alarm":"fan_recovered","target":"primary","primacy":5}],
  "snmp_oids":[
    {"vendor":"cisco_iosxe","oid":"1.3.6.1.4.1.9.9.13.1.4","varbinds":{"ciscoEnvMonFanStatusIndex":"<FAN>"}},
    {"vendor":"cisco_iosxr","oid":"1.3.6.1.4.1.9.9.13.1.4","varbinds":{"ciscoEnvMonFanStatusIndex":"<FAN>"}},
    {"vendor":"nokia_sros","oid":"1.3.6.1.4.1.6527.3.1.3.12.1","varbinds":{"tmnxFanId":"<FAN>"}},
    {"vendor":"juniper_junos","oid":"1.3.6.1.4.1.2636.3.1.13.1.6","varbinds":{"jnxFruName":"FAN <FAN>","jnxFruState":7}},
    {"vendor":"huawei_vrp","oid":"1.3.6.1.4.1.2011.5.25.31.1.1.4","varbinds":{"hwEntityFanId":"<FAN>","hwEntityFanState":4}}
  ],
  "syslog_templates":{
    "cisco_iosxe":"%PLATFORM_ENV-2-FAN_FAILED: Fan {fan_id} failed",
    "cisco_iosxr":"%PKT_INFRA-FM-4-FAULT_MINOR : FAN_FAILURE: Fan Tray 0/FT0/SP fan {fan_id} RPM low/zero",
    "nokia_sros":"CHASSIS-2-tmnxFanFailure [Fan {fan_id}]: Fan failure detected",
    "juniper_junos":"CHASSISD_FAN_FAILED: Fan {fan_id} has failed or is removed",
    "huawei_vrp":"%%01DEVM/3/FAN_FAULT(l): Fan {fan_id} is faulty."
  },
  "gnmi_paths":["/components/component[name=FAN{fan_id}]/state/oper-status"],
  "intent_for_resolution":"manual_escalation",
  "agent_fixable":"predictive",
  "duration_model":"cascading",
  "cve_references":[],
  "specification_refs":["RFC 4133"],
  "description":"Fan failure. Redundant fans maintain cooling temporarily; sustained operation without redundancy triggers thermal cascade."
}
```

### 6. `thermal_alarm`

```json
{
  "fault_id":"thermal_alarm",
  "category":"Hardware",
  "severity":"high",
  "urgency":"immediate",
  "affected_layer":"Physical",
  "applicable_roles":["P","PE","RR","AGG_SW","ROADM"],
  "applicable_vendors":["cisco_iosxe","cisco_iosxr","nokia_sros","juniper_junos","huawei_vrp"],
  "primary_alarm":{"type":"thermal_warn","target":"primary","primacy":78},
  "cascade":[
    {"delay_ms":600000,"alarm":"thermal_critical","target":"primary","primacy":85,"conditional":"unaddressed"},
    {"delay_ms":1200000,"alarm":"linecard_crash","target":"primary","primacy":70,"conditional":"thermal_protection_triggers"}
  ],
  "recovery_cascade":[{"delay_ms":0,"alarm":"thermal_normal","target":"primary","primacy":5}],
  "snmp_oids":[
    {"vendor":"cisco_iosxe","oid":"1.3.6.1.4.1.9.9.13.1.3","varbinds":{"ciscoEnvMonTemperatureStatusIndex":"<SENSOR>"}},
    {"vendor":"cisco_iosxr","oid":"1.3.6.1.4.1.9.9.13.1.3","varbinds":{"ciscoEnvMonTemperatureStatusIndex":"<SENSOR>"}},
    {"vendor":"nokia_sros","oid":"1.3.6.1.4.1.6527.3.1.3.10","varbinds":{"tmnxTempSensorId":"<SENSOR>"}},
    {"vendor":"juniper_junos","oid":"1.3.6.1.4.1.2636.3.1.13.1.7","varbinds":{"jnxOperatingTemp":"<TEMP>"}},
    {"vendor":"huawei_vrp","oid":"1.3.6.1.4.1.2011.5.25.31.1.1.1.11","varbinds":{"hwEntityTemperature":"<TEMP>"}}
  ],
  "syslog_templates":{
    "cisco_iosxe":"%ENVMON-2-TEMP_WARN: Inlet sensor exceeds warning threshold: {temp}C",
    "cisco_iosxr":"%PKT_INFRA-FM-2-FAULT_CRITICAL : TEMP_HOTSPOT_CRITICAL: Temperature {temp}C exceeds critical",
    "nokia_sros":"CHASSIS-2-tmnxTempCrossed [Sensor {sensor}]: Temperature {temp}C exceeds threshold",
    "juniper_junos":"CHASSISD_TEMP_THRESHOLD_WARN: {component} temperature {temp}C exceeds warning",
    "huawei_vrp":"%%01DEVM/2/TEMPERATURE_TOO_HIGH(l): Temperature exceeded threshold on {component}, current {temp}C."
  },
  "gnmi_paths":["/components/component[name={component}]/state/temperature/instant"],
  "intent_for_resolution":"manual_escalation",
  "agent_fixable":"partial",
  "duration_model":"cascading",
  "cve_references":[],
  "specification_refs":["RFC 3433"],
  "description":"Temperature sensor crossed warning threshold. Cooling intervention required; linecards self-shutdown at thermal protection threshold."
}
```

### 7. `linecard_crash`

```json
{
  "fault_id":"linecard_crash",
  "category":"Hardware",
  "severity":"critical",
  "urgency":"immediate",
  "affected_layer":"Physical",
  "applicable_roles":["P","PE","RR","AGG_SW","ROADM"],
  "applicable_vendors":["cisco_iosxe","cisco_iosxr","nokia_sros","juniper_junos","huawei_vrp"],
  "primary_alarm":{"type":"linecard_down","target":"primary","primacy":70},
  "cascade":[
    {"delay_ms":50,"alarm":"interface_down","target":"interfaces_on_linecard","primacy":90,"multiplier":"per_interface"},
    {"delay_ms":500,"alarm":"bgp_lost","target":"bgp_peers_via_linecard","primacy":30},
    {"delay_ms":800,"alarm":"ospf_dead","target":"ospf_neighbors_via_linecard","primacy":50}
  ],
  "recovery_cascade":[
    {"delay_ms":0,"alarm":"linecard_up","target":"primary","primacy":5},
    {"delay_ms":1000,"alarm":"interface_up","target":"interfaces_on_linecard","primacy":5}
  ],
  "snmp_oids":[
    {"vendor":"cisco_iosxe","oid":"1.3.6.1.4.1.9.9.117.2.0.2","varbinds":{"slot":"<SLOT>"}},
    {"vendor":"cisco_iosxr","oid":"1.3.6.1.4.1.9.9.117.2.0.2","varbinds":{"slot":"<SLOT>"}},
    {"vendor":"nokia_sros","oid":"1.3.6.1.4.1.6527.3.1.3.5","varbinds":{"tmnxCardSlot":"<SLOT>"}},
    {"vendor":"juniper_junos","oid":"1.3.6.1.4.1.2636.4.5.6","varbinds":{"slot":"<SLOT>"}},
    {"vendor":"huawei_vrp","oid":"1.3.6.1.4.1.2011.5.25.31.1","varbinds":{"hwEntityBoardId":"<SLOT>"}}
  ],
  "syslog_templates":{
    "cisco_iosxe":"%PLATFORM-2-MODULE_FAIL: Module {slot} failed and is being reset",
    "cisco_iosxr":"%PKT_INFRA-INVMGR-3-NODE_DOWN : Node 0/{slot}/CPU0 transitioned to DOWN",
    "nokia_sros":"CARD-1-tmnxCardFailure [Card {slot}]: Card has failed and is offline",
    "juniper_junos":"CHASSISD_FPC_FAILURE: FPC {slot} has failed",
    "huawei_vrp":"%%01DEVM/1/BOARD_FAULT(l): Board in slot {slot} is faulty and offline."
  },
  "gnmi_paths":["/components/component[name=Linecard{slot}]/state/oper-status"],
  "intent_for_resolution":"restart_linecard",
  "agent_fixable":"yes",
  "duration_model":"persistent",
  "cve_references":[],
  "specification_refs":["RFC 4133"],
  "description":"Linecard crash. All interfaces on the card lost. Restart may recover; persistent failure requires field replacement."
}
```

### 8. `chassis_fault`

```json
{
  "fault_id":"chassis_fault",
  "category":"Hardware",
  "severity":"critical",
  "urgency":"immediate",
  "affected_layer":"Physical",
  "applicable_roles":["P","PE","CE","RR","AGG_SW","ROADM"],
  "applicable_vendors":["cisco_iosxe","cisco_iosxr","nokia_sros","juniper_junos","huawei_vrp"],
  "primary_alarm":{"type":"device_unreachable","target":"primary","primacy":85,"detection":"keepalive_loss"},
  "cascade":[
    {"delay_ms":50,"alarm":"interface_down","target":"all_interfaces","primacy":90,"multiplier":"per_interface"}
  ],
  "recovery_cascade":[{"delay_ms":0,"alarm":"device_reachable","target":"primary","primacy":5}],
  "snmp_oids":[],
  "syslog_templates":{"_note":"Device goes silent after platform-fatal messages; detection via keepalive loss"},
  "gnmi_paths":["/system/state/oper-status"],
  "intent_for_resolution":"manual_escalation",
  "agent_fixable":"partial",
  "duration_model":"persistent",
  "cve_references":[],
  "specification_refs":["RFC 4133"],
  "description":"Catastrophic device failure. Management plane lost; all interfaces dropped. Detected via SNMP keepalive or gNMI subscription loss."
}
```

---

## Layer 2 (6)

### 9. `mac_flap`

```json
{
  "fault_id":"mac_flap",
  "category":"L2",
  "severity":"medium",
  "urgency":"standard",
  "affected_layer":"L2",
  "applicable_roles":["AGG_SW","PE","LEAF"],
  "applicable_vendors":["cisco_iosxe","cisco_iosxr","nokia_sros","juniper_junos","huawei_vrp"],
  "primary_alarm":{"type":"mac_flapping","target":"primary","primacy":40},
  "cascade":[],
  "recovery_cascade":[{"delay_ms":0,"alarm":"mac_stable","target":"primary","primacy":5}],
  "snmp_oids":[{"vendor":"cisco_iosxe","oid":"1.3.6.1.4.1.9.9.215.2","varbinds":{"mac":"<MAC>","vlan":"<VLAN>"}}],
  "syslog_templates":{
    "cisco_iosxe":"%SW_MATM-4-MACFLAP_NOTIF: Host {mac} in vlan {vlan} is flapping between port {port_a} and {port_b}",
    "cisco_iosxr":"%L2-L2FIB-4-MAC_FLAP : MAC {mac} in BD {bd} moved from {port_a} to {port_b}",
    "nokia_sros":"SVCMGR-4-tmnxFdbMacMove [Svc {svc_id}]: MAC {mac} moved between SAP {sap_a} and SAP {sap_b}",
    "juniper_junos":"BRIDGE_L2ALD_MAC_MOVE: MAC {mac} moving between interfaces in vlan {vlan}",
    "huawei_vrp":"%%01MAC/4/MAC_FLAPPING(l): MAC {mac} in VLAN {vlan} flapping between {port_a} and {port_b}."
  },
  "gnmi_paths":["/network-instances/network-instance/fdb/mac-table/entries/entry[mac-address={mac}]/state"],
  "intent_for_resolution":"clear_mac_table",
  "agent_fixable":"yes",
  "duration_model":"self_recovering",
  "self_recover_seconds":300,
  "cve_references":[],
  "specification_refs":["IEEE 802.1Q"],
  "description":"Same MAC address learned repeatedly on multiple ports. Indicates loop, misconfiguration, or VM migration."
}
```

### 10. `stp_topology_change`

```json
{
  "fault_id":"stp_topology_change",
  "category":"L2",
  "severity":"medium",
  "urgency":"standard",
  "affected_layer":"L2",
  "applicable_roles":["AGG_SW","LEAF"],
  "applicable_vendors":["cisco_iosxe","cisco_iosxr","nokia_sros","juniper_junos","huawei_vrp"],
  "primary_alarm":{"type":"stp_topology_change","target":"primary","primacy":35},
  "cascade":[],
  "recovery_cascade":[{"delay_ms":30000,"alarm":"stp_converged","target":"primary","primacy":5}],
  "snmp_oids":[{"vendor":"cisco_iosxe","oid":"1.3.6.1.2.1.17.0.1","varbinds":{"vlan":"<VLAN>"}}],
  "syslog_templates":{
    "cisco_iosxe":"%SPANTREE-5-TOPOTRAP: Topology Change Trap for vlan {vlan}",
    "cisco_iosxr":"%L2-STP-5-TOPOLOGY_CHANGE : Topology change on VLAN {vlan} port {port}",
    "nokia_sros":"STP-4-tmnxStpTopologyChange [Region {region}]: Topology change detected",
    "juniper_junos":"RPD_MSTP_TOPOLOGY_CHANGE: Topology change in MSTP instance {mst_id}",
    "huawei_vrp":"%%01MSTP/4/TC_GUARD(l): Topology change detected on MST instance {mst_id}."
  },
  "gnmi_paths":["/network-instances/network-instance/protocols/protocol[identifier=STP]/spanning-tree/state"],
  "intent_for_resolution":"manual_escalation",
  "agent_fixable":"partial",
  "duration_model":"self_recovering",
  "self_recover_seconds":60,
  "cve_references":[],
  "specification_refs":["IEEE 802.1D","IEEE 802.1w"],
  "description":"Spanning Tree Protocol topology change event. Brief connectivity disruption during reconvergence."
}
```

### 11. `vlan_misconfig`

```json
{
  "fault_id":"vlan_misconfig",
  "category":"L2",
  "severity":"high",
  "urgency":"standard",
  "affected_layer":"L2",
  "applicable_roles":["AGG_SW","PE"],
  "applicable_vendors":["cisco_iosxe","nokia_sros","juniper_junos","huawei_vrp"],
  "primary_alarm":{"type":"vlan_mismatch","target":"primary","primacy":40},
  "cascade":[],
  "recovery_cascade":[{"delay_ms":0,"alarm":"vlan_consistent","target":"primary","primacy":5}],
  "snmp_oids":[],
  "syslog_templates":{
    "cisco_iosxe":"%SW_VLAN-4-VLAN_MISMATCH: VLAN {vlan_a} on port {port_a} mismatches neighbor VLAN {vlan_b}",
    "nokia_sros":"SVCMGR-4-tmnxVlanMismatch [Port {port}]: VLAN configuration inconsistent with peer",
    "juniper_junos":"DOT1XD_VLAN_MISMATCH: VLAN mismatch detected on {port}",
    "huawei_vrp":"%%01CFM/4/VLAN_MISMATCH(l): VLAN mismatch on interface {port}, expected {vlan_a} received {vlan_b}."
  },
  "gnmi_paths":["/interfaces/interface[name={interface}]/ethernet/switched-vlan/state"],
  "intent_for_resolution":"rollback_to_golden",
  "agent_fixable":"yes",
  "duration_model":"persistent",
  "cve_references":[],
  "specification_refs":["IEEE 802.1Q"],
  "description":"VLAN tag mismatch between connected ports. Traffic dropped on misaligned tags."
}
```

### 12. `lacp_negotiation_fail`

```json
{
  "fault_id":"lacp_negotiation_fail",
  "category":"L2",
  "severity":"medium",
  "urgency":"standard",
  "affected_layer":"L2",
  "applicable_roles":["AGG_SW","P","PE"],
  "applicable_vendors":["cisco_iosxe","cisco_iosxr","nokia_sros","juniper_junos","huawei_vrp"],
  "primary_alarm":{"type":"lacp_member_down","target":"primary","primacy":45},
  "cascade":[],
  "recovery_cascade":[{"delay_ms":0,"alarm":"lacp_member_up","target":"primary","primacy":5}],
  "snmp_oids":[{"vendor":"cisco_iosxe","oid":"1.3.6.1.4.1.9.9.498","varbinds":{"bundle":"<BUNDLE>","member":"<MEMBER>"}}],
  "syslog_templates":{
    "cisco_iosxe":"%EC-4-NOTIN: Could not bundle {port} with {bundle}: incompatible parameters",
    "cisco_iosxr":"%L2-BM-5-INACTIVE : Interface {port} removed from Bundle-Ether{id}: {reason}",
    "nokia_sros":"LAG-4-tmnxLagMemberInactive [LAG {lag_id}]: Member {port} moved to standby due to LACP negotiation failure",
    "juniper_junos":"LACP_INTF_MUX_STATE_CHANGED: {port}: LACP mux state changed to DETACHED",
    "huawei_vrp":"%%01LACP/4/MEMBER_DOWN(l): LACP member {port} in Eth-Trunk{id} down due to negotiation failure."
  },
  "gnmi_paths":["/lacp/interfaces/interface[name={bundle}]/members/member[interface={port}]/state"],
  "intent_for_resolution":"interface_reset",
  "agent_fixable":"partial",
  "duration_model":"persistent",
  "cve_references":[],
  "specification_refs":["IEEE 802.3ad"],
  "description":"LACP negotiation failure on bundle member. Bundle bandwidth reduced; service degraded if no alternate paths."
}
```

### 13. `bpdu_guard_trigger`

```json
{
  "fault_id":"bpdu_guard_trigger",
  "category":"L2",
  "severity":"high",
  "urgency":"immediate",
  "affected_layer":"L2",
  "applicable_roles":["AGG_SW","LEAF"],
  "applicable_vendors":["cisco_iosxe","juniper_junos","huawei_vrp"],
  "primary_alarm":{"type":"bpdu_guard_triggered","target":"primary","primacy":60},
  "cascade":[{"delay_ms":0,"alarm":"interface_down","target":"triggered_interface","primacy":90}],
  "recovery_cascade":[{"delay_ms":0,"alarm":"interface_up","target":"triggered_interface","primacy":5}],
  "snmp_oids":[],
  "syslog_templates":{
    "cisco_iosxe":"%PM-4-ERR_DISABLE: bpduguard error detected on {port}, putting {port} in err-disable state",
    "juniper_junos":"RPD_BPDU_BLOCK: BPDU Block on interface {port}, disabling",
    "huawei_vrp":"%%01MSTP/4/BPDU_GUARD(l): BPDU received on edge port {port}, port disabled."
  },
  "gnmi_paths":["/interfaces/interface[name={port}]/state/admin-status"],
  "intent_for_resolution":"interface_unshutdown",
  "agent_fixable":"yes",
  "duration_model":"persistent",
  "cve_references":[],
  "specification_refs":["IEEE 802.1D"],
  "description":"BPDU Guard triggered on edge port — unexpected BPDU received. Port admin-disabled until manually reset."
}
```

### 14. `mac_address_table_full`

```json
{
  "fault_id":"mac_address_table_full",
  "category":"L2",
  "severity":"high",
  "urgency":"immediate",
  "affected_layer":"L2",
  "applicable_roles":["AGG_SW","LEAF"],
  "applicable_vendors":["cisco_iosxe","nokia_sros","juniper_junos","huawei_vrp"],
  "primary_alarm":{"type":"mac_table_overflow","target":"primary","primacy":50},
  "cascade":[],
  "recovery_cascade":[{"delay_ms":0,"alarm":"mac_table_normal","target":"primary","primacy":5}],
  "snmp_oids":[{"vendor":"cisco_iosxe","oid":"1.3.6.1.4.1.9.9.215.2.2"}],
  "syslog_templates":{
    "cisco_iosxe":"%MAC_LIMIT-4-VLAN_LIMIT_EXCEEDED: Vlan {vlan} has reached its mac address limit of {limit}",
    "nokia_sros":"SVCMGR-2-tmnxFdbTableFull [Svc {svc_id}]: FDB table at maximum capacity",
    "juniper_junos":"BRIDGE_MAC_LIMIT_REACHED: MAC table limit reached on bridge-domain {bd}",
    "huawei_vrp":"%%01L2IFPPI/4/MAC_TABLE_FULL(l): MAC address table reached maximum entries on VLAN {vlan}."
  },
  "gnmi_paths":["/network-instances/network-instance/fdb/state/mac-table-size"],
  "intent_for_resolution":"clear_mac_table",
  "agent_fixable":"yes",
  "duration_model":"persistent",
  "cve_references":[],
  "specification_refs":["IEEE 802.1Q"],
  "description":"MAC address table reached platform maximum. New MACs flood; broadcast storm risk."
}
```

---

## L3 Routing (10)

### 15. `bgp_flap`

```json
{"fault_id":"bgp_flap","category":"L3 Routing","severity":"high","urgency":"immediate","affected_layer":"L3","applicable_roles":["P","PE","CE","RR"],"applicable_vendors":["cisco_iosxe","cisco_iosxr","nokia_sros","juniper_junos","huawei_vrp"],"primary_alarm":{"type":"bgp_flapping","target":"primary","primacy":30},"cascade":[],"recovery_cascade":[{"delay_ms":0,"alarm":"bgp_stable","target":"primary","primacy":5}],"snmp_oids":[{"vendor":"cisco_iosxe","oid":"1.3.6.1.2.1.15.7.2","varbinds":{"bgpPeerRemoteAddr":"<NEIGHBOR>"}}],"syslog_templates":{"cisco_iosxe":"%BGP-5-ADJCHANGE: neighbor {neighbor} Down BGP Notification sent\n%BGP-5-ADJCHANGE: neighbor {neighbor} Up","cisco_iosxr":"%ROUTING-BGP-5-ADJCHANGE : neighbor {neighbor} Down - Hold time expired\n%ROUTING-BGP-5-ADJCHANGE : neighbor {neighbor} Up","nokia_sros":"BGP-4-tmnxBgpPeerOper [Peer {neighbor}]: State moved to Idle then Established","juniper_junos":"BGP_NEIGHBOR_STATE_CHANGED: BGP peer {neighbor} changed state from Established to Idle then back","huawei_vrp":"%%01BGP/5/STATE_CHG(l): The status of the peer {neighbor} changed from ESTABLISHED to IDLE\n%%01BGP/5/STATE_CHG_UP(l): The status of the peer {neighbor} changed from OPENCONFIRM to ESTABLISHED"},"gnmi_paths":["/network-instances/network-instance/protocols/protocol[identifier=BGP]/bgp/neighbors/neighbor[neighbor-address={neighbor}]/state/session-state"],"intent_for_resolution":"apply_bgp_dampening","agent_fixable":"yes","duration_model":"self_recovering","self_recover_seconds":180,"cve_references":[],"specification_refs":["RFC 4271","RFC 2439"],"description":"BGP session rapidly transitioning between Established and Idle. Indicates instability — peer reachability, hold-timer, or policy issue."}
```

### 16. `bgp_session_drop`

```json
{"fault_id":"bgp_session_drop","category":"L3 Routing","severity":"high","urgency":"immediate","affected_layer":"L3","applicable_roles":["P","PE","CE","RR"],"applicable_vendors":["cisco_iosxe","cisco_iosxr","nokia_sros","juniper_junos","huawei_vrp"],"primary_alarm":{"type":"bgp_session_drop","target":"primary","primacy":55},"cascade":[],"recovery_cascade":[{"delay_ms":0,"alarm":"bgp_established","target":"primary","primacy":5}],"snmp_oids":[{"vendor":"cisco_iosxe","oid":"1.3.6.1.2.1.15.7.2","varbinds":{"bgpPeerRemoteAddr":"<NEIGHBOR>"}}],"syslog_templates":{"cisco_iosxe":"%BGP-5-ADJCHANGE: neighbor {neighbor} Down Hold timer expired","cisco_iosxr":"%ROUTING-BGP-5-ADJCHANGE : neighbor {neighbor} Down - Hold time expired","nokia_sros":"BGP-4-tmnxBgpPeerOper [Peer {neighbor}]: Peer moved to Idle","juniper_junos":"BGP_NEIGHBOR_STATE_CHANGED: BGP peer {neighbor} state Established to Idle, reason HoldTime","huawei_vrp":"%%01BGP/5/STATE_CHG(l): The status of the peer {neighbor} changed from ESTABLISHED to IDLE"},"gnmi_paths":["/network-instances/network-instance/protocols/protocol[identifier=BGP]/bgp/neighbors/neighbor[neighbor-address={neighbor}]/state/session-state"],"intent_for_resolution":"clear_bgp_neighbor","agent_fixable":"yes","duration_model":"persistent","cve_references":["CVE-2008-2122","CVE-2019-1648","CVE-2020-3175"],"specification_refs":["RFC 4271"],"description":"BGP session dropped and remains Down. Single clear event; prefixes from peer withdrawn."}
```

### 17. `bgp_route_dampening`

```json
{"fault_id":"bgp_route_dampening","category":"L3 Routing","severity":"medium","urgency":"standard","affected_layer":"L3","applicable_roles":["P","PE","RR"],"applicable_vendors":["cisco_iosxe","cisco_iosxr","nokia_sros","juniper_junos","huawei_vrp"],"primary_alarm":{"type":"bgp_dampened","target":"primary","primacy":25},"cascade":[],"recovery_cascade":[{"delay_ms":0,"alarm":"bgp_undampened","target":"primary","primacy":5}],"snmp_oids":[],"syslog_templates":{"cisco_iosxe":"%BGP-5-DAMPENING: Route {prefix}/{mask} dampened due to flap, penalty {value}, suppressed for {time}","cisco_iosxr":"%ROUTING-BGP-5-DAMPED : Route {prefix} dampened (penalty: {value})","nokia_sros":"BGP-5-tmnxBgpRouteDampened [Route {prefix}]: Dampening triggered (penalty {value})","juniper_junos":"RPD_BGP_ROUTE_DAMPED: Prefix {prefix} dampened","huawei_vrp":"%%01BGP/5/DAMPED(l): Route {prefix} is being dampened (penalty {value})."},"gnmi_paths":["/network-instances/network-instance/protocols/protocol[identifier=BGP]/bgp/rib/afi-safis/afi-safi/ipv4-unicast/loc-rib/routes/route[prefix={prefix}]/state"],"intent_for_resolution":"manual_escalation","agent_fixable":"partial","duration_model":"self_recovering","self_recover_seconds":900,"cve_references":[],"specification_refs":["RFC 2439"],"description":"BGP route dampening triggered for a prefix. Reachability lost to dampened prefixes until penalty decays."}
```

### 18. `bgp_hijack`

```json
{"fault_id":"bgp_hijack","category":"L3 Routing","severity":"critical","urgency":"immediate","affected_layer":"L3","applicable_roles":["P","PE","RR"],"applicable_vendors":["cisco_iosxe","cisco_iosxr","juniper_junos"],"primary_alarm":{"type":"bgp_rpki_invalid","target":"primary","primacy":60},"cascade":[],"recovery_cascade":[{"delay_ms":0,"alarm":"bgp_rpki_valid","target":"primary","primacy":5}],"snmp_oids":[],"syslog_templates":{"cisco_iosxe":"%BGP-4-MAXPFXEXCEED: No. of prefix received from {neighbor} exceeds maximum\n%BGP-4-RPKI: Prefix {prefix} received from {neighbor} failed RPKI validation","cisco_iosxr":"%ROUTING-BGP-4-RPKI_VALIDATION : Prefix {prefix} from peer {neighbor} is RPKI invalid","juniper_junos":"RPD_BGP_RPKI_INVALID: Route {prefix} from peer {neighbor} is RPKI invalid"},"gnmi_paths":["/network-instances/network-instance/protocols/protocol[identifier=BGP]/bgp/rib/afi-safis/afi-safi/ipv4-unicast/loc-rib/routes/route[prefix={prefix}]/state/origin-as"],"intent_for_resolution":"apply_rpki_filter","agent_fixable":"partial","duration_model":"persistent","cve_references":["CVE-2019-9512"],"specification_refs":["RFC 6480","RFC 7908"],"description":"Suspicious prefix announcement detected — unexpected origin AS or RPKI-invalid. Possible route hijack or misconfiguration upstream. References: AS7007 (1997), Pakistan/YouTube (2008)."}
```

### 19. `ospf_adjacency_loss`

```json
{"fault_id":"ospf_adjacency_loss","category":"L3 Routing","severity":"high","urgency":"immediate","affected_layer":"L3","applicable_roles":["P","PE","RR"],"applicable_vendors":["cisco_iosxe","cisco_iosxr","nokia_sros","juniper_junos","huawei_vrp"],"primary_alarm":{"type":"ospf_adjacency_loss","target":"primary","primacy":50},"cascade":[],"recovery_cascade":[{"delay_ms":0,"alarm":"ospf_adjacency_up","target":"primary","primacy":5}],"snmp_oids":[{"vendor":"cisco_iosxe","oid":"1.3.6.1.2.1.14.16.2.2","varbinds":{"ospfNbrIpAddr":"<NEIGHBOR>"}}],"syslog_templates":{"cisco_iosxe":"%OSPF-5-ADJCHG: Process {pid}, Nbr {neighbor} on {interface} from FULL to DOWN, Neighbor Down: Dead timer expired","cisco_iosxr":"%ROUTING-OSPF-5-ADJCHG : Process {pid}, Nbr {neighbor} on {interface} from FULL to DOWN, Dead timer expired","nokia_sros":"OSPF-4-tmnxOspfNbrChg [Nbr {neighbor}]: State from FULL to DOWN on interface {interface}","juniper_junos":"RPD_OSPF_NBRDOWN: OSPF neighbor {neighbor} (realm ospf-v2 {interface} area {area}) state changed from Full to Down (event KillNbr)","huawei_vrp":"%%01OSPF/5/NBR_CHG(l): Neighbor state changed. (ProcessId={pid}, NeighborAddress={neighbor}, PreviousState=Full, CurrentState=Down)"},"gnmi_paths":["/network-instances/network-instance/protocols/protocol[identifier=OSPF2]/ospfv2/areas/area/interfaces/interface/state/adjacencies/adjacency[neighbor-id={neighbor}]/state"],"intent_for_resolution":"clear_ospf_process","agent_fixable":"yes","duration_model":"persistent","cve_references":["CVE-2017-6770"],"specification_refs":["RFC 2328"],"description":"OSPF adjacency lost. Dead timer expired or interface fault. Routing recompute follows; possible micro-loops during convergence."}
```

### 20. `ospf_lsa_storm`

```json
{"fault_id":"ospf_lsa_storm","category":"L3 Routing","severity":"critical","urgency":"immediate","affected_layer":"L3","applicable_roles":["P","PE","RR"],"applicable_vendors":["cisco_iosxe","cisco_iosxr","juniper_junos"],"primary_alarm":{"type":"ospf_lsa_flood","target":"primary","primacy":50},"cascade":[{"delay_ms":1000,"alarm":"high_cpu","target":"primary","primacy":10}],"recovery_cascade":[{"delay_ms":0,"alarm":"ospf_normal","target":"primary","primacy":5}],"snmp_oids":[],"syslog_templates":{"cisco_iosxe":"%OSPF-4-FLOOD_WAR: OSPF detected LSA flooding storm from neighbor {neighbor}","cisco_iosxr":"%ROUTING-OSPF-4-LSA_FLOOD_HIGH : LSA flood rate from {neighbor} exceeded threshold","juniper_junos":"RPD_OSPF_LSA_FLOOD: OSPF LSA flood from {neighbor} in area {area}, rate {rate}/sec"},"gnmi_paths":["/network-instances/network-instance/protocols/protocol[identifier=OSPF2]/ospfv2/areas/area/state/lsa-counts"],"intent_for_resolution":"manual_escalation","agent_fixable":"partial","duration_model":"persistent","cve_references":["CVE-2013-4710"],"specification_refs":["RFC 2328"],"description":"OSPF LSA flood from one or more neighbours. High CPU; area-wide instability."}
```

### 21. `isis_adjacency_loss`

```json
{"fault_id":"isis_adjacency_loss","category":"L3 Routing","severity":"high","urgency":"immediate","affected_layer":"L3","applicable_roles":["P","PE","RR"],"applicable_vendors":["cisco_iosxr","nokia_sros","juniper_junos","huawei_vrp"],"primary_alarm":{"type":"isis_adjacency_loss","target":"primary","primacy":45},"cascade":[],"recovery_cascade":[{"delay_ms":0,"alarm":"isis_adjacency_up","target":"primary","primacy":5}],"snmp_oids":[{"vendor":"cisco_iosxr","oid":"1.3.6.1.2.1.138.0.1","varbinds":{"isisISAdjSystemID":"<SYS_ID>"}}],"syslog_templates":{"cisco_iosxr":"%ROUTING-ISIS-5-ADJCHANGE : Adjacency to {neighbor} on {interface} changed state to Down (hold time expired)","nokia_sros":"ISIS-4-tmnxIsisAdjacencyDown [Sys {neighbor}]: Adjacency on interface {interface} down","juniper_junos":"RPD_ISIS_ADJDOWN: ISIS L2 lost {neighbor} on {interface}, reason: Holdtime expired","huawei_vrp":"%%01ISIS/5/ADJ_CHG(l): ISIS adjacency changed. (NeighborSystemID={neighbor}, InterfaceName={interface}, PreviousState=UP, CurrentState=DOWN, Reason=HoldTimeExpired)"},"gnmi_paths":["/network-instances/network-instance/protocols/protocol[identifier=ISIS]/isis/interfaces/interface[interface-id={interface}]/state/adjacencies/adjacency[system-id={neighbor}]/state"],"intent_for_resolution":"clear_isis_neighbor","agent_fixable":"yes","duration_model":"persistent","cve_references":["CVE-2016-1409"],"specification_refs":["ISO 10589","RFC 1142"],"description":"ISIS adjacency lost. SPF recompute; traffic reroutes around affected device."}
```

### 22. `isis_metric_misconfig`

```json
{"fault_id":"isis_metric_misconfig","category":"L3 Routing","severity":"medium","urgency":"standard","affected_layer":"L3","applicable_roles":["P","PE","RR"],"applicable_vendors":["cisco_iosxr","nokia_sros","juniper_junos","huawei_vrp"],"primary_alarm":{"type":"isis_metric_mismatch","target":"primary","primacy":35},"cascade":[],"recovery_cascade":[{"delay_ms":0,"alarm":"isis_metric_consistent","target":"primary","primacy":5}],"snmp_oids":[],"syslog_templates":{"cisco_iosxr":"%ROUTING-ISIS-4-METRIC_MISMATCH : Metric inconsistency on {interface} with peer {neighbor}","nokia_sros":"ISIS-4-tmnxIsisMetricMismatch [Interface {interface}]: Metric inconsistency","juniper_junos":"RPD_ISIS_METRIC_INCONSISTENT: Metric inconsistency on {interface}","huawei_vrp":"%%01ISIS/4/METRIC_MISMATCH(l): ISIS metric on interface {interface} inconsistent with peer."},"gnmi_paths":["/network-instances/network-instance/protocols/protocol[identifier=ISIS]/isis/interfaces/interface/state/metric"],"intent_for_resolution":"correct_isis_metric","agent_fixable":"yes","duration_model":"persistent","cve_references":[],"specification_refs":["ISO 10589"],"description":"ISIS metric misconfigured — local interface metric inconsistent with peer expectation. Suboptimal routing."}
```

### 23. `route_loop`

```json
{"fault_id":"route_loop","category":"L3 Routing","severity":"critical","urgency":"immediate","affected_layer":"L3","applicable_roles":["P","PE","RR"],"applicable_vendors":["cisco_iosxe","cisco_iosxr","nokia_sros","juniper_junos","huawei_vrp"],"primary_alarm":{"type":"route_loop_detected","target":"primary","primacy":25,"detection":"ttl_expiry_spike"},"cascade":[{"delay_ms":500,"alarm":"high_cpu","target":"primary","primacy":10}],"recovery_cascade":[{"delay_ms":0,"alarm":"route_normal","target":"primary","primacy":5}],"snmp_oids":[],"syslog_templates":{"cisco_iosxe":"%IP-3-LOOPPAK: Source {src_ip} destination {dst_ip}, TTL expired"},"gnmi_paths":["/system/processes/process[pid={pid}]/state/cpu-utilization"],"intent_for_resolution":"manual_escalation","agent_fixable":"partial","duration_model":"persistent","cve_references":[],"specification_refs":["RFC 791"],"description":"Routing loop detected. TTL expiry counter spike across affected interfaces. Throughput collapse."}
```

### 24. `black_hole_route`

```json
{"fault_id":"black_hole_route","category":"L3 Routing","severity":"critical","urgency":"immediate","affected_layer":"L3","applicable_roles":["P","PE","RR"],"applicable_vendors":["cisco_iosxe","cisco_iosxr","nokia_sros","juniper_junos","huawei_vrp"],"primary_alarm":{"type":"blackhole_detected","target":"primary","primacy":25,"detection":"service_sla_breach"},"cascade":[],"recovery_cascade":[{"delay_ms":0,"alarm":"service_restored","target":"primary","primacy":5}],"snmp_oids":[],"syslog_templates":{"cisco_iosxe":"%RIB-3-BLACKHOLE: Route {prefix} via {next_hop} is unreachable","juniper_junos":"RPD_ROUTE_BLACKHOLE: Route {prefix} via {next_hop} dropped (blackhole route)"},"gnmi_paths":["/network-instances/network-instance/afts/ipv4-unicast/ipv4-entry[prefix={prefix}]/state"],"intent_for_resolution":"static_route_add","agent_fixable":"yes","duration_model":"persistent","cve_references":[],"specification_refs":["RFC 791"],"description":"Black-hole route — traffic forwarded into discard. Detected via SLA monitoring."}
```

---

## L3 Routing (continued) — entry 25

### 25. `prefix_leak`

```json
{
  "fault_id":"prefix_leak","category":"L3 Routing","severity":"high","urgency":"immediate","affected_layer":"L3",
  "applicable_roles":["P","PE","RR"],
  "applicable_vendors":["cisco_iosxe","cisco_iosxr","nokia_sros","juniper_junos","huawei_vrp"],
  "primary_alarm":{"type":"prefix_leak_detected","target":"primary","primacy":50},
  "cascade":[],
  "recovery_cascade":[{"delay_ms":0,"alarm":"prefix_filter_applied","target":"primary","primacy":5}],
  "snmp_oids":[
    {"vendor":"cisco_iosxe","oid":"1.3.6.1.4.1.9.9.187.0.3","varbinds":{"bgpPeerRemoteAddr":"<NEIGHBOR>","prefix":"<PREFIX>"}},
    {"vendor":"cisco_iosxr","oid":"1.3.6.1.4.1.9.9.187.0.3","varbinds":{"bgpPeerRemoteAddr":"<NEIGHBOR>","prefix":"<PREFIX>"}},
    {"vendor":"juniper_junos","oid":"1.3.6.1.4.1.2636.5.1.1.4","varbinds":{"ifName":"<NEIGHBOR>","prefix":"<PREFIX>"}}
  ],
  "syslog_templates":{
    "cisco_iosxe":"%BGP-4-PREFIX_LEAK: Prefix {prefix} received unexpectedly from peer {neighbor}",
    "cisco_iosxr":"%ROUTING-BGP-4-PREFIX_LEAK : Internal prefix {prefix} announced externally to peer {neighbor}",
    "nokia_sros":"BGP-4-tmnxBgpPrefixLeak [Peer {neighbor}]: Unexpected prefix {prefix} received",
    "juniper_junos":"RPD_BGP_PREFIX_LEAK: Internal prefix {prefix} announced externally to peer {neighbor}",
    "huawei_vrp":"%%01BGP/4/PREFIX_LEAK(l): Unexpected prefix {prefix} from peer {neighbor}."
  },
  "gnmi_paths":["/network-instances/network-instance/protocols/protocol[identifier=BGP]/bgp/rib/afi-safis/afi-safi/ipv4-unicast/loc-rib/routes/route[prefix={prefix}]/state"],
  "intent_for_resolution":"apply_prefix_filter",
  "agent_fixable":"yes",
  "duration_model":"persistent",
  "cve_references":[],
  "specification_refs":["RFC 7908"],
  "description":"Internal prefix leaked externally or external prefix accepted via misconfigured policy. Traffic engineering disruption; potential security exposure."
}
```

---

## MPLS / Traffic Engineering (5) — entries 26-30

### 26. `lsp_down`

```json
{
  "fault_id":"lsp_down","category":"MPLS","severity":"high","urgency":"immediate","affected_layer":"MPLS",
  "applicable_roles":["P","PE"],
  "applicable_vendors":["cisco_iosxe","cisco_iosxr","nokia_sros","juniper_junos","huawei_vrp"],
  "primary_alarm":{"type":"lsp_down","target":"primary","primacy":60},
  "cascade":[],
  "recovery_cascade":[{"delay_ms":0,"alarm":"lsp_up","target":"primary","primacy":5}],
  "snmp_oids":[
    {"vendor":"cisco_iosxe","oid":"1.3.6.1.4.1.9.10.106.0.1","varbinds":{"mplsTunnelName":"<LSP>","mplsTunnelOperStatus":2}},
    {"vendor":"cisco_iosxr","oid":"1.3.6.1.4.1.9.10.106.0.1","varbinds":{"mplsTunnelName":"<LSP>","mplsTunnelOperStatus":2}},
    {"vendor":"nokia_sros","oid":"1.3.6.1.4.1.6527.3.1.3.6","varbinds":{"vRtrMplsLspName":"<LSP>","vRtrMplsLspOperState":2}},
    {"vendor":"juniper_junos","oid":"1.3.6.1.4.1.2636.3.36","varbinds":{"mplsLspName":"<LSP>","mplsLspState":2}},
    {"vendor":"huawei_vrp","oid":"1.3.6.1.4.1.2011.5.25.121","varbinds":{"mplsLspName":"<LSP>","mplsLspState":2}}
  ],
  "syslog_templates":{
    "cisco_iosxe":"%MPLS_TE-5-LSP_DOWN: Tunnel{tunnel_id}: LSP went down, reason: {reason}",
    "cisco_iosxr":"%ROUTING-MPLS_TE-5-LSP_DOWN : Tunnel-te{tunnel_id}: LSP went down, reason: {reason}",
    "nokia_sros":"MPLS-4-tmnxMplsLspDown [LSP {lsp_name}]: Path operational status changed to down",
    "juniper_junos":"RPD_MPLS_LSP_DOWN: LSP {lsp_name} down on path {path_name}: {reason}",
    "huawei_vrp":"%%01MPLS_LSPM/4/LSP_DOWN(l): MPLS LSP {lsp_name} is down. Reason: {reason}."
  },
  "gnmi_paths":["/mpls/lsps/constrained-path/tunnels/tunnel[name={lsp_name}]/state/oper-status"],
  "intent_for_resolution":"re_signal_lsp",
  "agent_fixable":"yes",
  "duration_model":"persistent",
  "cve_references":["CVE-2022-20929"],
  "specification_refs":["RFC 3209","RFC 3812"],
  "description":"MPLS LSP transitioned to Down. Underlying path failure or signalling error. Backup tunnel takes over if configured."
}
```

### 27. `te_tunnel_reoptimization`

```json
{
  "fault_id":"te_tunnel_reoptimization","category":"MPLS","severity":"low","urgency":"scheduled","affected_layer":"MPLS",
  "applicable_roles":["P","PE"],
  "applicable_vendors":["cisco_iosxe","cisco_iosxr","juniper_junos"],
  "primary_alarm":{"type":"te_reoptimization","target":"primary","primacy":20},
  "cascade":[],
  "recovery_cascade":[],
  "snmp_oids":[],
  "syslog_templates":{
    "cisco_iosxe":"%MPLS_TE-5-LSP_REOPT: Tunnel{tunnel_id}: Path reoptimized",
    "cisco_iosxr":"%ROUTING-MPLS_TE-5-LSP_REOPT : Tunnel-te{tunnel_id} path reoptimized",
    "juniper_junos":"RPD_MPLS_LSP_REOPT: LSP {lsp_name} path reoptimized"
  },
  "gnmi_paths":["/mpls/lsps/constrained-path/tunnels/tunnel[name={lsp_name}]/state/signaled-path"],
  "intent_for_resolution":"manual_escalation",
  "agent_fixable":"yes",
  "duration_model":"self_recovering",
  "self_recover_seconds":0,
  "cve_references":[],
  "specification_refs":["RFC 3209"],
  "description":"Routine MPLS-TE LSP path reoptimisation event. Informational; brief traffic shift to new path."
}
```

### 28. `ldp_session_drop`

```json
{
  "fault_id":"ldp_session_drop","category":"MPLS","severity":"high","urgency":"immediate","affected_layer":"MPLS",
  "applicable_roles":["P","PE"],
  "applicable_vendors":["cisco_iosxe","cisco_iosxr","nokia_sros","juniper_junos","huawei_vrp"],
  "primary_alarm":{"type":"ldp_session_drop","target":"primary","primacy":55},
  "cascade":[{"delay_ms":30000,"alarm":"lsp_down","target":"lsps_using_ldp_peer","primacy":60,"_note":"LDP keepalive timer ~15s; LSP impact realised ~30s after session loss as label bindings age out"}],
  "recovery_cascade":[{"delay_ms":0,"alarm":"ldp_session_up","target":"primary","primacy":5}],
  "snmp_oids":[
    {"vendor":"cisco_iosxe","oid":"1.3.6.1.4.1.9.10.65","varbinds":{"mplsLdpPeerLdpId":"<PEER>"}},
    {"vendor":"cisco_iosxr","oid":"1.3.6.1.4.1.9.10.65","varbinds":{"mplsLdpPeerLdpId":"<PEER>"}},
    {"vendor":"nokia_sros","oid":"1.3.6.1.4.1.6527.3.1.3.6.2","varbinds":{"vRtrLdpPeerOperState":2}},
    {"vendor":"juniper_junos","oid":"1.3.6.1.4.1.2636.3.36.1","varbinds":{"mplsLdpEntityID":"<PEER>"}},
    {"vendor":"huawei_vrp","oid":"1.3.6.1.4.1.2011.5.25.121.4","varbinds":{"mplsLdpPeerLdpId":"<PEER>"}}
  ],
  "syslog_templates":{
    "cisco_iosxe":"%LDP-5-NBRCHG: {peer}:0 ({interface}) is DOWN",
    "cisco_iosxr":"%ROUTING-LDP-5-NBR_CHANGE : LDP peer {peer} state changed to Down: {reason}",
    "nokia_sros":"LDP-4-tmnxLdpSessionDown [Peer {peer}]: Session down",
    "juniper_junos":"RPD_LDP_SESSIONDOWN: LDP session with peer {peer} down, reason: {reason}",
    "huawei_vrp":"%%01LDP/4/SESSION_DOWN(l): LDP session with peer {peer} down. Reason: {reason}."
  },
  "gnmi_paths":["/network-instances/network-instance/mpls/signaling-protocols/ldp/neighbors/neighbor[lsr-id={peer}]/state/session-state"],
  "intent_for_resolution":"clear_ldp_session",
  "agent_fixable":"yes",
  "duration_model":"persistent",
  "cve_references":["CVE-2019-12646"],
  "specification_refs":["RFC 5036"],
  "description":"LDP session with peer transitioned to Down. Label exchange halts; LSPs traversing the peer fail until session re-established."
}
```

### 29. `rsvp_session_fail`

```json
{
  "fault_id":"rsvp_session_fail","category":"MPLS","severity":"high","urgency":"immediate","affected_layer":"MPLS",
  "applicable_roles":["P","PE"],
  "applicable_vendors":["cisco_iosxe","cisco_iosxr","juniper_junos"],
  "primary_alarm":{"type":"rsvp_session_fail","target":"primary","primacy":55},
  "cascade":[{"delay_ms":60000,"alarm":"lsp_down","target":"lsps_signaled_by_rsvp","primacy":60,"_note":"RSVP-TE soft-state refresh 30s; LSP teardown realised within ~60s unless explicit PathTear received (which fires sub-second)"}],
  "recovery_cascade":[{"delay_ms":0,"alarm":"rsvp_session_up","target":"primary","primacy":5}],
  "snmp_oids":[
    {"vendor":"cisco_iosxe","oid":"1.3.6.1.4.1.9.10.106.0.2","varbinds":{"rsvpSessionDestAddr":"<DST>"}},
    {"vendor":"cisco_iosxr","oid":"1.3.6.1.4.1.9.10.106.0.2","varbinds":{"rsvpSessionDestAddr":"<DST>"}},
    {"vendor":"juniper_junos","oid":"1.3.6.1.4.1.2636.3.36","varbinds":{"rsvpSessionName":"<SESSION>"}}
  ],
  "syslog_templates":{
    "cisco_iosxe":"%RSVP-4-PATHERR: PATH error received: {error_code}",
    "cisco_iosxr":"%ROUTING-RSVP-4-PATH_ERR : Path error from {peer}: {error_code}",
    "juniper_junos":"RPD_RSVP_PATHERR: RSVP Path error from {peer}: {error_code}"
  },
  "gnmi_paths":["/network-instances/network-instance/mpls/signaling-protocols/rsvp-te/sessions/session[local-index={idx}]/state"],
  "intent_for_resolution":"re_signal_lsp",
  "agent_fixable":"yes",
  "duration_model":"persistent",
  "cve_references":[],
  "specification_refs":["RFC 3209"],
  "description":"RSVP-TE session signalling failure. Path or Resv error received from peer. LSPs depending on this signalling teared down."
}
```

### 30. `mpls_label_exhaustion`

```json
{
  "fault_id":"mpls_label_exhaustion","category":"MPLS","severity":"critical","urgency":"immediate","affected_layer":"MPLS",
  "applicable_roles":["P","PE"],
  "applicable_vendors":["cisco_iosxe","cisco_iosxr","juniper_junos","huawei_vrp"],
  "primary_alarm":{"type":"mpls_label_exhaustion","target":"primary","primacy":65},
  "cascade":[],
  "recovery_cascade":[{"delay_ms":0,"alarm":"mpls_label_available","target":"primary","primacy":5}],
  "snmp_oids":[
    {"vendor":"cisco_iosxe","oid":"1.3.6.1.4.1.9.10.106.0.3","varbinds":{"mplsLabelPoolName":"<POOL>"}},
    {"vendor":"cisco_iosxr","oid":"1.3.6.1.4.1.9.10.106.0.3","varbinds":{"mplsLabelPoolName":"<POOL>"}}
  ],
  "syslog_templates":{
    "cisco_iosxe":"%MPLS-2-LABEL_EXHAUST: No more labels available in pool {pool_name}",
    "cisco_iosxr":"%ROUTING-MPLS-2-LABEL_EXHAUST : Label pool {pool_name} exhausted",
    "juniper_junos":"RPD_MPLS_LABEL_EXHAUST: MPLS label pool exhausted",
    "huawei_vrp":"%%01MPLS_LSPM/2/LABEL_EXHAUSTED(l): MPLS label pool exhausted, new LSP cannot be established."
  },
  "gnmi_paths":["/network-instances/network-instance/mpls/global/state/label-blocks"],
  "intent_for_resolution":"manual_escalation",
  "agent_fixable":"partial",
  "duration_model":"persistent",
  "cve_references":["CVE-2021-1377"],
  "specification_refs":["RFC 3031"],
  "description":"MPLS label pool exhausted. New LSPs and label-switched paths cannot be established. Indicates capacity planning issue or label leak."
}
```

---

## Capacity / Performance (6) — entries 31-36

### 31. `high_cpu`

```json
{
  "fault_id":"high_cpu","category":"Capacity","severity":"high","urgency":"immediate","affected_layer":"L3",
  "applicable_roles":["P","PE","CE","RR","AGG_SW","ROADM","AMF","SMF","UPF"],
  "applicable_vendors":["cisco_iosxe","cisco_iosxr","nokia_sros","juniper_junos","huawei_vrp","ericsson"],
  "primary_alarm":{"type":"high_cpu","target":"primary","primacy":15},
  "cascade":[
    {"delay_ms":30000,"alarm":"bgp_queue_depth_growing","target":"primary","primacy":15,"conditional":"sustained_control_plane_starvation","_note":"30s: BGP Keepalive emission lagging; peer not yet timed out"},
    {"delay_ms":90000,"alarm":"bgp_session_drop","target":"all_bgp_neighbors","primacy":55,"conditional":"sustained_control_plane_starvation","_note":"90s: peer hold timer (90s default) expires; full session drop without BFD; with BFD this fires earlier (200-500ms after BFD detects loss-of-control-plane heartbeat)"}
  ],
  "recovery_cascade":[{"delay_ms":0,"alarm":"cpu_normal","target":"primary","primacy":5}],
  "snmp_oids":[
    {"vendor":"cisco_iosxe","oid":"1.3.6.1.4.1.9.9.109.1.1.1.1.7","varbinds":{"cpmCPUTotal1minRev":"<PCT>"}},
    {"vendor":"cisco_iosxr","oid":"1.3.6.1.4.1.9.9.109.1.1.1.1.6","varbinds":{"cpmCPUTotalMonIntervalValue":"<PCT>"}},
    {"vendor":"nokia_sros","oid":"1.3.6.1.4.1.6527.3.1.2.1.1","varbinds":{"tmnxSysCpuPct":"<PCT>"}},
    {"vendor":"juniper_junos","oid":"1.3.6.1.4.1.2636.3.1.13.1.8","varbinds":{"jnxOperatingCPU":"<PCT>"}},
    {"vendor":"huawei_vrp","oid":"1.3.6.1.4.1.2011.5.25.31.1.1.1.5","varbinds":{"hwEntityCpuUsage":"<PCT>"}}
  ],
  "syslog_templates":{
    "cisco_iosxe":"%SYS-3-CPUHOG: Task is running for {time}msecs, more than (2000)msecs ({pct}%/{pct}%), Process = {process}",
    "cisco_iosxr":"%INFRA-PROCESS-4-CPU_HIGH : CPU usage exceeds threshold: {pct}%",
    "nokia_sros":"SYSTEM-2-tmnxCpuUtilHigh: CPU utilisation {pct}% exceeds threshold",
    "juniper_junos":"CHASSISD_CPU_THRESHOLD_EXCEEDED: CPU utilization {pct}% exceeds threshold",
    "huawei_vrp":"%%01CPU/4/CPU_USAGE_HIGH(l): CPU usage exceeded threshold. Usage={pct}%, Threshold={thr}%.",
    "ericsson":"AMF/{nf_id}: NF_CPU_HIGH WARNING [{pct}%]: NF process CPU exceeded threshold"
  },
  "gnmi_paths":["/system/cpu/state/avg"],
  "intent_for_resolution":"manual_escalation",
  "agent_fixable":"partial",
  "duration_model":"persistent",
  "cve_references":[],
  "specification_refs":[],
  "description":"Sustained CPU utilisation above threshold. Indicates control-plane starvation; may cascade to protocol-adjacency loss if untreated."
}
```

### 32. `memory_exhaustion`

```json
{
  "fault_id":"memory_exhaustion","category":"Capacity","severity":"critical","urgency":"immediate","affected_layer":"L3",
  "applicable_roles":["P","PE","CE","RR","AGG_SW","ROADM"],
  "applicable_vendors":["cisco_iosxe","cisco_iosxr","nokia_sros","juniper_junos","huawei_vrp","ericsson"],
  "primary_alarm":{"type":"memory_exhaustion","target":"primary","primacy":65},
  "cascade":[{"delay_ms":60000,"alarm":"device_unreachable","target":"primary","primacy":85,"conditional":"oom_kill"}],
  "recovery_cascade":[{"delay_ms":0,"alarm":"memory_normal","target":"primary","primacy":5}],
  "snmp_oids":[
    {"vendor":"cisco_iosxe","oid":"1.3.6.1.4.1.9.9.48.1.1.1.5","varbinds":{"ciscoMemoryPoolUsed":"<BYTES>"}},
    {"vendor":"cisco_iosxr","oid":"1.3.6.1.4.1.9.9.221.1.1.1.1.18","varbinds":{"cMemoryAvailable":"<BYTES>"}},
    {"vendor":"nokia_sros","oid":"1.3.6.1.4.1.6527.3.1.2.1.2","varbinds":{"tmnxSysMemoryPct":"<PCT>"}},
    {"vendor":"juniper_junos","oid":"1.3.6.1.4.1.2636.3.1.13.1.11","varbinds":{"jnxOperatingMemory":"<PCT>"}},
    {"vendor":"huawei_vrp","oid":"1.3.6.1.4.1.2011.5.25.31.1.1.1.7","varbinds":{"hwEntityMemUsage":"<PCT>"}}
  ],
  "syslog_templates":{
    "cisco_iosxe":"%SYS-2-MALLOCFAIL: Memory allocation of {bytes} bytes failed",
    "cisco_iosxr":"%OS-MEM-2-LOW_MEMORY : Memory pool low (free: {bytes})",
    "nokia_sros":"SYSTEM-1-tmnxMemoryCritical: Memory utilisation {pct}% critical",
    "juniper_junos":"kernel: out of memory: kill process {process} pid {pid}",
    "huawei_vrp":"%%01SYSMIB/4/MEM_USAGE_HIGH(l): Memory usage exceeded threshold. Usage={pct}%, Threshold={thr}%."
  },
  "gnmi_paths":["/system/memory/state/used"],
  "intent_for_resolution":"manual_escalation",
  "agent_fixable":"partial",
  "duration_model":"cascading",
  "cve_references":["CVE-2018-0291","CVE-2020-3209"],
  "specification_refs":[],
  "description":"Memory exhaustion. Allocation failures begin; eventual OOM kills critical processes or crashes device."
}
```

### 33. `interface_congestion`

```json
{
  "fault_id":"interface_congestion","category":"Performance","severity":"medium","urgency":"standard","affected_layer":"L3",
  "applicable_roles":["P","PE","CE","RR","AGG_SW","ROADM"],
  "applicable_vendors":["cisco_iosxe","cisco_iosxr","nokia_sros","juniper_junos","huawei_vrp"],
  "primary_alarm":{"type":"interface_congestion","target":"primary","primacy":20,"detection":"utilisation_threshold"},
  "cascade":[{"delay_ms":120000,"alarm":"qos_drops","target":"primary","primacy":20,"conditional":"sustained"}],
  "recovery_cascade":[{"delay_ms":0,"alarm":"utilisation_normal","target":"primary","primacy":5}],
  "snmp_oids":[
    {"vendor":"cisco_iosxe","oid":"1.3.6.1.2.1.31.1.1.1.6","varbinds":{"ifHCInOctets":"<COUNT>"}},
    {"vendor":"cisco_iosxr","oid":"1.3.6.1.2.1.31.1.1.1.6","varbinds":{"ifHCInOctets":"<COUNT>"}},
    {"vendor":"nokia_sros","oid":"1.3.6.1.2.1.31.1.1.1.6","varbinds":{"ifHCInOctets":"<COUNT>"}},
    {"vendor":"juniper_junos","oid":"1.3.6.1.2.1.31.1.1.1.6","varbinds":{"ifHCInOctets":"<COUNT>"}},
    {"vendor":"huawei_vrp","oid":"1.3.6.1.2.1.31.1.1.1.6","varbinds":{"ifHCInOctets":"<COUNT>"}}
  ],
  "syslog_templates":{
    "cisco_iosxe":"%LINK-4-CONGESTION: Interface {interface} sustained utilisation {pct}% exceeds threshold",
    "cisco_iosxr":"%PKT_INFRA-LINK-4-CONGESTION : Interface {interface} congested at {pct}%",
    "nokia_sros":"PORT-4-tmnxPortHighUtilization [Port {interface}]: Utilisation {pct}% above threshold",
    "juniper_junos":"COS_OVERSUBSCRIBED: Interface {interface} oversubscribed",
    "huawei_vrp":"%%01IFNET/4/PORT_HIGH_UTIL(l): Port {interface} utilisation {pct}% exceeds threshold."
  },
  "gnmi_paths":["/interfaces/interface[name={interface}]/state/counters","/interfaces/interface[name={interface}]/state/utilisation"],
  "intent_for_resolution":"traffic_failover",
  "agent_fixable":"yes",
  "duration_model":"persistent",
  "cve_references":[],
  "specification_refs":[],
  "description":"Interface utilisation sustained above threshold. QoS drops follow if congestion continues; reroute alternate path if available."
}
```

### 34. `buffer_overrun`

```json
{
  "fault_id":"buffer_overrun","category":"Performance","severity":"medium","urgency":"standard","affected_layer":"L3",
  "applicable_roles":["P","PE","CE","AGG_SW"],
  "applicable_vendors":["cisco_iosxe","cisco_iosxr","nokia_sros","juniper_junos","huawei_vrp"],
  "primary_alarm":{"type":"buffer_overrun","target":"primary","primacy":20},
  "cascade":[],
  "recovery_cascade":[{"delay_ms":0,"alarm":"buffer_normal","target":"primary","primacy":5}],
  "snmp_oids":[
    {"vendor":"cisco_iosxe","oid":"1.3.6.1.2.1.2.2.1.19","varbinds":{"ifOutDiscards":"<COUNT>"}}
  ],
  "syslog_templates":{
    "cisco_iosxe":"%PLATFORM-4-IF_BUFFER_DROP: Interface {interface} buffer drops: {count}",
    "cisco_iosxr":"%PKT_INFRA-INTERFACE-4-BUFFER_DROP : Interface {interface}: buffer drop count {count}",
    "nokia_sros":"QOS-4-tmnxQosBufferDrop [Port {interface}]: Buffer drops {count}",
    "juniper_junos":"COSD_BUFFER_DROP: {interface} buffer drop count {count}",
    "huawei_vrp":"%%01QOS/4/BUFFER_DROP(l): Buffer drops on {interface}: count={count}."
  },
  "gnmi_paths":["/interfaces/interface[name={interface}]/state/counters/out-discards"],
  "intent_for_resolution":"apply_qos_policy",
  "agent_fixable":"yes",
  "duration_model":"persistent",
  "cve_references":[],
  "specification_refs":[],
  "description":"Interface buffer overrun. Per-queue drop counter increasing. Jitter and packet loss for affected classes."
}
```

### 35. `qos_drops`

```json
{
  "fault_id":"qos_drops","category":"Performance","severity":"medium","urgency":"standard","affected_layer":"L3",
  "applicable_roles":["P","PE","CE","AGG_SW"],
  "applicable_vendors":["cisco_iosxe","cisco_iosxr","nokia_sros","juniper_junos","huawei_vrp"],
  "primary_alarm":{"type":"qos_drops","target":"primary","primacy":20},
  "cascade":[],
  "recovery_cascade":[{"delay_ms":0,"alarm":"qos_normal","target":"primary","primacy":5}],
  "snmp_oids":[],
  "syslog_templates":{
    "cisco_iosxe":"%QOS-4-QUEUE_OUTPUT_DROP: Output drops on {interface} queue {q_id}: {drops} packets",
    "cisco_iosxr":"%QOS-4-QUEUE_DROP : Drops on {interface} queue {q_id}: {drops}",
    "nokia_sros":"QOS-4-tmnxQosClassDrop [Port {interface}]: Queue {q_id} drops {count}",
    "juniper_junos":"COSD_QUEUE_DROPS: {interface} queue {q_id} drop count {count}",
    "huawei_vrp":"%%01QOS/4/QUEUE_DROP(l): Drops on queue {q_id} of interface {interface}, count={count}."
  },
  "gnmi_paths":["/qos/interfaces/interface[interface-id={interface}]/output/queues/queue[name={q_id}]/state/dropped-pkts"],
  "intent_for_resolution":"apply_qos_policy",
  "agent_fixable":"partial",
  "duration_model":"persistent",
  "cve_references":[],
  "specification_refs":[],
  "description":"Per-class QoS drops on interface. Service classes hitting policer/shaper. Application-layer impact for affected traffic classes."
}
```

### 36. `jitter_spike`

```json
{
  "fault_id":"jitter_spike","category":"Performance","severity":"medium","urgency":"standard","affected_layer":"L3",
  "applicable_roles":["P","PE","CE"],
  "applicable_vendors":["cisco_iosxe","cisco_iosxr","nokia_sros","juniper_junos","huawei_vrp"],
  "primary_alarm":{"type":"jitter_spike","target":"primary","primacy":20,"detection":"jitter_threshold_exceeded"},
  "cascade":[],
  "recovery_cascade":[{"delay_ms":0,"alarm":"jitter_normal","target":"primary","primacy":5}],
  "snmp_oids":[],
  "syslog_templates":{
    "cisco_iosxe":"%PERF-4-JITTER_HIGH: Interface {interface} jitter {jitter_us}us exceeds threshold",
    "juniper_junos":"PERFMON_JITTER_HIGH: Interface {interface} jitter {jitter_us}us"
  },
  "gnmi_paths":["/interfaces/interface[name={interface}]/state/jitter"],
  "intent_for_resolution":"manual_escalation",
  "agent_fixable":"partial",
  "duration_model":"self_recovering",
  "self_recover_seconds":300,
  "cve_references":[],
  "specification_refs":[],
  "description":"Latency variance spiked above threshold. Voice/real-time service degradation. Often correlates with congestion or queue contention."
}
```

---

## Security (4) — entries 37-40

### 37. `ddos_attack`

```json
{
  "fault_id":"ddos_attack","category":"Security","severity":"critical","urgency":"immediate","affected_layer":"L3",
  "applicable_roles":["P","PE","CE","RR"],
  "applicable_vendors":["cisco_iosxe","cisco_iosxr","nokia_sros","juniper_junos","huawei_vrp"],
  "primary_alarm":{"type":"ddos_detected","target":"primary","primacy":50},
  "cascade":[{"delay_ms":2000,"alarm":"interface_congestion","target":"ingress_interfaces","primacy":20}],
  "recovery_cascade":[{"delay_ms":0,"alarm":"ddos_cleared","target":"primary","primacy":5}],
  "snmp_oids":[
    {"vendor":"cisco_iosxe","oid":"1.3.6.1.4.1.9.9.682.0.1","varbinds":{"ciscoFirewallDdosDetected":1}}
  ],
  "syslog_templates":{
    "cisco_iosxe":"%FW-4-DDOS_DETECTED: DDoS detected from source {src_range}: {pps} pps SYN flood",
    "cisco_iosxr":"%PKT_INFRA-FW-4-DDOS : DDoS volumetric attack detected, victim {dst_ip}, rate {pps}pps",
    "nokia_sros":"SECURITY-4-tmnxDdosAttack [Victim {dst_ip}]: Volumetric attack {pps}pps",
    "juniper_junos":"RT_FLOW: DDoS_VOLUMETRIC: rate {pps}/sec to {dst_ip}",
    "huawei_vrp":"%%01ATTACK/4/SYN_FLOOD(l): SYN flood detected, source={src_range}, target={dst_ip}, rate={pps}pps."
  },
  "gnmi_paths":["/security/ddos-protection/state/violations"],
  "intent_for_resolution":"blackhole_route",
  "agent_fixable":"yes",
  "duration_model":"persistent",
  "cve_references":[],
  "specification_refs":["RFC 4732"],
  "description":"Volumetric DDoS attack. High traffic rate, source IP diversity, SYN flood signature. Interface congestion downstream."
}
```

### 38. `arp_spoofing`

```json
{
  "fault_id":"arp_spoofing","category":"Security","severity":"high","urgency":"immediate","affected_layer":"L2",
  "applicable_roles":["AGG_SW","PE","CE"],
  "applicable_vendors":["cisco_iosxe","juniper_junos","huawei_vrp"],
  "primary_alarm":{"type":"arp_spoofing","target":"primary","primacy":50},
  "cascade":[],
  "recovery_cascade":[{"delay_ms":0,"alarm":"arp_normal","target":"primary","primacy":5}],
  "snmp_oids":[],
  "syslog_templates":{
    "cisco_iosxe":"%SW_DAI-4-DHCP_SNOOPING_DENY: Dynamic ARP Inspection: invalid ARP {details}",
    "juniper_junos":"DOT1XD_ARP_INSPECTION_DENY: ARP inspection denied on {port}",
    "huawei_vrp":"%%01ARP/4/ARP_SPOOFING(l): Suspected ARP spoofing detected on interface {port}."
  },
  "gnmi_paths":["/security/arp-inspection/state/violations"],
  "intent_for_resolution":"manual_escalation",
  "agent_fixable":"partial",
  "duration_model":"persistent",
  "cve_references":["CVE-2015-3236"],
  "specification_refs":["RFC 826"],
  "description":"ARP cache anomalies; MAC-IP binding inconsistency. Possible man-in-the-middle. Dynamic ARP Inspection flags."
}
```

### 39. `syn_flood`

```json
{
  "fault_id":"syn_flood","category":"Security","severity":"high","urgency":"immediate","affected_layer":"L3",
  "applicable_roles":["PE","CE"],
  "applicable_vendors":["cisco_iosxe","juniper_junos"],
  "primary_alarm":{"type":"syn_flood","target":"primary","primacy":50},
  "cascade":[],
  "recovery_cascade":[{"delay_ms":0,"alarm":"syn_normal","target":"primary","primacy":5}],
  "snmp_oids":[],
  "syslog_templates":{
    "cisco_iosxe":"%FW-4-SYN_FLOOD: TCP SYN flood detected on {interface} from {src}: {pps} SYNs/sec",
    "juniper_junos":"RT_FLOW: SYN_FLOOD: rate {pps}/sec from {src_ip}"
  },
  "gnmi_paths":["/security/syn-flood-protection/state"],
  "intent_for_resolution":"apply_qos_policy",
  "agent_fixable":"yes",
  "duration_model":"persistent",
  "cve_references":[],
  "specification_refs":["RFC 4987"],
  "description":"SYN flood — half-open connections rising. Target device resource exhaustion. SYN cookies or rate-limiting required."
}
```

### 40. `unauthorized_access_attempt`

```json
{
  "fault_id":"unauthorized_access_attempt","category":"Security","severity":"high","urgency":"immediate","affected_layer":"L3",
  "applicable_roles":["P","PE","CE","RR","AGG_SW","ROADM","MGMT_SW"],
  "applicable_vendors":["cisco_iosxe","cisco_iosxr","nokia_sros","juniper_junos","huawei_vrp"],
  "primary_alarm":{"type":"login_fail_spike","target":"primary","primacy":50},
  "cascade":[],
  "recovery_cascade":[{"delay_ms":0,"alarm":"access_normal","target":"primary","primacy":5}],
  "snmp_oids":[],
  "syslog_templates":{
    "cisco_iosxe":"%SEC_LOGIN-4-LOGIN_FAILED: Login failed [user: {user}] [Source: {src_ip}]",
    "cisco_iosxr":"%MGBL-CONFIG-4-LOGIN_FAILED : Login failed for user {user} from {src_ip}",
    "nokia_sros":"SYSTEM-4-tmnxLoginFailed [User {user}]: Login failed from {src_ip}",
    "juniper_junos":"sshd: Failed password for {user} from {src_ip} port {sport} ssh2",
    "huawei_vrp":"%%01SECE/4/SSH_AUTH_FAIL(l): SSH authentication failed. User={user}, SourceIP={src_ip}."
  },
  "gnmi_paths":["/system/aaa/state/failed-logins"],
  "intent_for_resolution":"manual_escalation",
  "agent_fixable":"partial",
  "duration_model":"persistent",
  "cve_references":["CVE-2017-3881","CVE-2018-0156","CVE-2019-12648","CVE-2023-20198"],
  "specification_refs":[],
  "description":"Spike in failed-auth attempts. SSH brute force pattern or similar. Possible lateral movement attempt."
}
```

---

## VNF / Virtual (4) — entries 41-44

### 41. `vnf_crash`

```json
{
  "fault_id":"vnf_crash","category":"Virtual","severity":"high","urgency":"immediate","affected_layer":"Virtual",
  "applicable_roles":["FW_VNF","SDWAN_EDGE","VCPE","UPF","AMF","SMF"],
  "applicable_vendors":["cisco_iosxe","ericsson"],
  "primary_alarm":{"type":"vnf_unreachable","target":"primary","primacy":50},
  "cascade":[{"delay_ms":100,"alarm":"interface_down","target":"vnf_interfaces","primacy":90}],
  "recovery_cascade":[{"delay_ms":0,"alarm":"vnf_running","target":"primary","primacy":5}],
  "snmp_oids":[],
  "syslog_templates":{
    "cisco_iosxe":"%CSR1000V-3-VM_PANIC: Virtual machine encountered fatal exception",
    "ericsson":"NFVO/{vnf_id}: VNF_CRASH CRITICAL [vnfFatalException]: Instance unresponsive"
  },
  "gnmi_paths":["/nfv/vnfs/vnf[id={vnf_id}]/state/oper-status"],
  "intent_for_resolution":"manual_escalation",
  "agent_fixable":"yes",
  "duration_model":"persistent",
  "cve_references":[],
  "specification_refs":["ETSI NFV"],
  "description":"VNF crashed or became unresponsive. Orchestrator detects via heartbeat loss. Services on the VNF degraded."
}
```

### 42. `vnf_memory_leak`

```json
{
  "fault_id":"vnf_memory_leak","category":"Virtual","severity":"medium","urgency":"scheduled","affected_layer":"Virtual",
  "applicable_roles":["FW_VNF","SDWAN_EDGE","VCPE","UPF","AMF","SMF"],
  "applicable_vendors":["cisco_iosxe","ericsson"],
  "primary_alarm":{"type":"vnf_memory_trend","target":"primary","primacy":15,"detection":"memory_slope_positive"},
  "cascade":[{"delay_ms":3600000,"alarm":"vnf_unreachable","target":"primary","primacy":50,"conditional":"unaddressed"}],
  "recovery_cascade":[{"delay_ms":0,"alarm":"vnf_memory_normal","target":"primary","primacy":5}],
  "snmp_oids":[],
  "syslog_templates":{
    "cisco_iosxe":"%CSR1000V-4-MEM_TREND_HIGH: VM memory growth detected, current {pct}%",
    "ericsson":"NFVO/{vnf_id}: VNF_MEMORY_TREND WARNING [{pct}%]: Memory growth slope above threshold"
  },
  "gnmi_paths":["/nfv/vnfs/vnf[id={vnf_id}]/state/memory-usage"],
  "intent_for_resolution":"manual_escalation",
  "agent_fixable":"predictive",
  "duration_model":"cascading",
  "cve_references":[],
  "specification_refs":[],
  "description":"VNF memory utilisation trending upward. Predictable failure trajectory; scheduled restart prevents crash."
}
```

### 43. `hypervisor_lost`

```json
{
  "fault_id":"hypervisor_lost","category":"Virtual","severity":"critical","urgency":"immediate","affected_layer":"Virtual",
  "applicable_roles":["FW_VNF","SDWAN_EDGE","VCPE","UPF","AMF","SMF","NRF","NSSF","AUSF","UDM","UDR","PCF"],
  "applicable_vendors":["cisco_iosxe","ericsson"],
  "primary_alarm":{"type":"hypervisor_unreachable","target":"primary","primacy":80},
  "cascade":[{"delay_ms":45000,"alarm":"vnf_unreachable","target":"vnfs_on_hypervisor","primacy":50,"multiplier":"per_vnf","_note":"NFV-O detects host loss via heartbeat with 30-60s timeout depending on orchestrator config"}],
  "recovery_cascade":[{"delay_ms":0,"alarm":"hypervisor_reachable","target":"primary","primacy":5}],
  "snmp_oids":[],
  "syslog_templates":{
    "cisco_iosxe":"%COMPUTE-1-HYPERVISOR_LOST: Compute host {host} unreachable, {n} VNFs affected",
    "ericsson":"NFVO/{host}: HYPERVISOR_LOST CRITICAL [computeFailure]: Host unreachable, VNFs impacted"
  },
  "gnmi_paths":["/nfv/compute-hosts/host[id={host}]/state/oper-status"],
  "intent_for_resolution":"manual_escalation",
  "agent_fixable":"partial",
  "duration_model":"persistent",
  "cve_references":[],
  "specification_refs":["ETSI NFV"],
  "description":"Compute host unreachable. All VNFs on the host simultaneously down. Mass service impact."
}
```

### 44. `vnf_resource_starvation`

```json
{
  "fault_id":"vnf_resource_starvation","category":"Virtual","severity":"medium","urgency":"standard","affected_layer":"Virtual",
  "applicable_roles":["FW_VNF","SDWAN_EDGE","VCPE","UPF","AMF","SMF"],
  "applicable_vendors":["cisco_iosxe","ericsson"],
  "primary_alarm":{"type":"vnf_resource_throttle","target":"primary","primacy":20},
  "cascade":[],
  "recovery_cascade":[{"delay_ms":0,"alarm":"vnf_resource_normal","target":"primary","primacy":5}],
  "snmp_oids":[],
  "syslog_templates":{
    "cisco_iosxe":"%COMPUTE-4-VNF_THROTTLE: VNF {vnf_id} CPU throttled, host CPU at {pct}%",
    "ericsson":"NFVO/{vnf_id}: VNF_RESOURCE_THROTTLE WARNING [{pct}%]: VNF latency rising"
  },
  "gnmi_paths":["/nfv/vnfs/vnf[id={vnf_id}]/state/resource-pressure"],
  "intent_for_resolution":"manual_escalation",
  "agent_fixable":"yes",
  "duration_model":"persistent",
  "cve_references":[],
  "specification_refs":[],
  "description":"VNF latency rising; queue depth growing; CPU pressure on co-tenant. Migration to less-loaded host recommended."
}
```

---

## 5G Core (6) — entries 45-50

### 45. `amf_overload`

```json
{
  "fault_id":"amf_overload","category":"5G Core","severity":"critical","urgency":"immediate","affected_layer":"5G",
  "applicable_roles":["AMF"],
  "applicable_vendors":["ericsson"],
  "primary_alarm":{"type":"amf_overload","target":"primary","primacy":50},
  "cascade":[],
  "recovery_cascade":[{"delay_ms":0,"alarm":"amf_normal","target":"primary","primacy":5}],
  "snmp_oids":[],
  "syslog_templates":{
    "ericsson":"AMF/{nf_id}: AMF_OVERLOAD CRITICAL [excessiveResourceConsumption]: N1 NAS rejection rate {pct}% exceeds threshold; CPU at {cpu_pct}%"
  },
  "gnmi_paths":["/5gc/amf[id={amf_id}]/state/registration-rate","/5gc/amf[id={amf_id}]/state/cpu-utilisation"],
  "intent_for_resolution":"enable_amf_overload_control",
  "agent_fixable":"yes",
  "duration_model":"persistent",
  "cve_references":[],
  "specification_refs":["3GPP TS 23.501 §5.19","3GPP TS 29.518"],
  "description":"AMF instance overloaded — N1 NAS registration rejection rate rising; CPU saturated. Activate overload control to throttle UE registration rate."
}
```

### 46. `smf_session_failure`

```json
{
  "fault_id":"smf_session_failure","category":"5G Core","severity":"high","urgency":"immediate","affected_layer":"5G",
  "applicable_roles":["SMF"],
  "applicable_vendors":["ericsson"],
  "primary_alarm":{"type":"smf_session_fail","target":"primary","primacy":50},
  "cascade":[],
  "recovery_cascade":[{"delay_ms":0,"alarm":"smf_normal","target":"primary","primacy":5}],
  "snmp_oids":[],
  "syslog_templates":{
    "ericsson":"SMF/{nf_id}: SMF_SESSION_FAILURE MAJOR [pduSessionFailure]: Session establishment failure rate {pct}% over {window}"
  },
  "gnmi_paths":["/5gc/smf[id={smf_id}]/state/session-establishment-success-rate"],
  "intent_for_resolution":"manual_escalation",
  "agent_fixable":"partial",
  "duration_model":"persistent",
  "cve_references":[],
  "specification_refs":["3GPP TS 23.501","3GPP TS 23.502"],
  "description":"PDU session establishment failures spiking. Affects new 5G data service activation. Investigate UPF reachability, charging, policy backends."
}
```

### 47. `upf_dataplane_drop`

```json
{
  "fault_id":"upf_dataplane_drop","category":"5G Core","severity":"critical","urgency":"immediate","affected_layer":"5G",
  "applicable_roles":["UPF"],
  "applicable_vendors":["ericsson","nokia_sros"],
  "primary_alarm":{"type":"upf_dataplane_drop","target":"primary","primacy":60},
  "cascade":[{"delay_ms":60000,"alarm":"network_slice_breach","target":"slices_via_upf","primacy":30}],
  "recovery_cascade":[{"delay_ms":0,"alarm":"upf_dataplane_normal","target":"primary","primacy":5}],
  "snmp_oids":[],
  "syslog_templates":{
    "ericsson":"UPF/{nf_id}: UPF_DATAPLANE_DROP CRITICAL [packetDropExcess]: GTP-U drop rate {pct}% on N3",
    "nokia_sros":"UPF-1-tmnxUpfDataDrop [UPF {nf_id}]: GTP-U drops {pct}% on N3 interface"
  },
  "gnmi_paths":["/5gc/upf[id={upf_id}]/state/gtp-u-drops-per-sec"],
  "intent_for_resolution":"manual_escalation",
  "agent_fixable":"yes",
  "duration_model":"persistent",
  "cve_references":[],
  "specification_refs":["3GPP TS 29.281"],
  "description":"UPF user-plane packet drops. GTP-U error counter rising. Direct customer-visible 5G data service degradation."
}
```

### 48. `nrf_service_unavailable`

```json
{
  "fault_id":"nrf_service_unavailable","category":"5G Core","severity":"critical","urgency":"immediate","affected_layer":"5G",
  "applicable_roles":["NRF"],
  "applicable_vendors":["ericsson"],
  "primary_alarm":{"type":"nrf_unavailable","target":"primary","primacy":70},
  "cascade":[{"delay_ms":45000,"alarm":"smf_session_fail","target":"all_smf_instances","primacy":50,"_note":"SMFs cache NRF discovery results for 30-300s; cascade realised when cached entries expire and SMF cannot re-discover NF dependencies"}],
  "recovery_cascade":[{"delay_ms":0,"alarm":"nrf_available","target":"primary","primacy":5}],
  "snmp_oids":[],
  "syslog_templates":{
    "ericsson":"NRF/{nf_id}: NRF_UNAVAILABLE CRITICAL [discoveryFailure]: NF discovery success rate {pct}% — registry possibly down"
  },
  "gnmi_paths":["/5gc/nrf[id={nrf_id}]/state/health","/5gc/nrf[id={nrf_id}]/state/lookup-success-rate"],
  "intent_for_resolution":"manual_escalation",
  "agent_fixable":"yes",
  "duration_model":"persistent",
  "cve_references":["CVE-2021-21285"],
  "specification_refs":["3GPP TS 29.510"],
  "description":"NRF service discovery failing. All 5G NFs depend on NRF lookups — cascade-wide failure imminent if NRF persistently unavailable."
}
```

### 49. `ausf_auth_failure`

```json
{
  "fault_id":"ausf_auth_failure","category":"5G Core","severity":"high","urgency":"immediate","affected_layer":"5G",
  "applicable_roles":["AUSF"],
  "applicable_vendors":["ericsson"],
  "primary_alarm":{"type":"ausf_auth_fail_rate","target":"primary","primacy":45},
  "cascade":[],
  "recovery_cascade":[{"delay_ms":0,"alarm":"ausf_normal","target":"primary","primacy":5}],
  "snmp_oids":[],
  "syslog_templates":{
    "ericsson":"AUSF/{nf_id}: AUSF_AUTH_FAIL MAJOR [5gAkaRejection]: Authentication reject rate {pct}%"
  },
  "gnmi_paths":["/5gc/ausf[id={ausf_id}]/state/auth-failure-rate"],
  "intent_for_resolution":"manual_escalation",
  "agent_fixable":"partial",
  "duration_model":"persistent",
  "cve_references":[],
  "specification_refs":["3GPP TS 33.501","3GPP TS 29.509"],
  "description":"5G AKA authentication rejection rate spiking. Possible credential database issue, UDM backend fault, or coordinated SIM-related attack."
}
```

### 50. `network_slice_breach`

```json
{
  "fault_id":"network_slice_breach","category":"5G Core","severity":"high","urgency":"immediate","affected_layer":"5G",
  "applicable_roles":["NSSF","AMF","SMF","UPF"],
  "applicable_vendors":["ericsson"],
  "primary_alarm":{"type":"slice_sla_breach","target":"primary","primacy":30},
  "cascade":[],
  "recovery_cascade":[{"delay_ms":0,"alarm":"slice_sla_restored","target":"primary","primacy":5}],
  "snmp_oids":[],
  "syslog_templates":{
    "ericsson":"NSSF/{nf_id}: SLICE_SLA_BREACH MAJOR [sliceQosViolation]: Slice {snssai} latency {latency_ms}ms exceeds target {target_ms}ms; affecting {n_customers} subscribers"
  },
  "gnmi_paths":["/5gc/network-slices/slice[snssai={snssai}]/state/qos-violation"],
  "intent_for_resolution":"manual_escalation",
  "agent_fixable":"yes",
  "duration_model":"persistent",
  "cve_references":[],
  "specification_refs":["3GPP TS 28.530","3GPP TS 28.554"],
  "description":"Network slice KPI breach. Slice falling below contractual SLA on latency, throughput, or reliability. Customer-impacting; SLA credit calculation triggered."
}
```

---

## Configuration (2) — entries 51-52

### 51. `config_drift`

```json
{
  "fault_id":"config_drift","category":"Configuration","severity":"medium","urgency":"standard","affected_layer":"Config",
  "applicable_roles":["P","PE","CE","RR","AGG_SW","ROADM","MGMT_SW"],
  "applicable_vendors":["cisco_iosxe","cisco_iosxr","nokia_sros","juniper_junos","huawei_vrp"],
  "primary_alarm":{"type":"config_drift_detected","target":"primary","primacy":15,"detection":"golden_diff"},
  "cascade":[],
  "recovery_cascade":[{"delay_ms":0,"alarm":"config_aligned","target":"primary","primacy":5}],
  "snmp_oids":[],
  "syslog_templates":{
    "cisco_iosxe":"%SYS-5-CONFIG_I: Configured from console by {user}",
    "cisco_iosxr":"%MGBL-CONFIG-5-COMMIT : Commit from user {user} on terminal {tty}",
    "nokia_sros":"SYSTEM-5-tmnxConfigCommit [User {user}]: Configuration committed",
    "juniper_junos":"mgd: UI_COMMIT: User '{user}' performed commit from {src}",
    "huawei_vrp":"%%01CFM/5/CONFIG_CHANGE(l): Configuration changed by user {user}."
  },
  "gnmi_paths":["/system/state/config-hash"],
  "intent_for_resolution":"rollback_to_golden",
  "agent_fixable":"yes",
  "duration_model":"persistent",
  "cve_references":[],
  "specification_refs":[],
  "description":"Running configuration differs from last-known-good (golden) baseline. Detected by config-management agent diff. May be benign (cosmetic) or risky (security/routing change)."
}
```

### 52. `unauthorized_config_change`

```json
{
  "fault_id":"unauthorized_config_change","category":"Configuration","severity":"high","urgency":"immediate","affected_layer":"Config",
  "applicable_roles":["P","PE","CE","RR","AGG_SW","ROADM","MGMT_SW"],
  "applicable_vendors":["cisco_iosxe","cisco_iosxr","nokia_sros","juniper_junos","huawei_vrp"],
  "primary_alarm":{"type":"unauthorized_commit","target":"primary","primacy":60},
  "cascade":[],
  "recovery_cascade":[{"delay_ms":0,"alarm":"config_reviewed","target":"primary","primacy":5}],
  "snmp_oids":[],
  "syslog_templates":{
    "cisco_iosxe":"%PARSER-5-CFGLOG_LOGGEDCMD: User:{user}  logged command:{command}",
    "cisco_iosxr":"%MGBL-CONFIG-5-COMMIT_UNAUTHORIZED : Commit by unexpected user {user}",
    "nokia_sros":"SYSTEM-4-tmnxConfigUnauth [User {user}]: Configuration commit from unexpected source",
    "juniper_junos":"mgd: UI_COMMIT: User '{user}' performed commit from {src} OUTSIDE CHANGE WINDOW",
    "huawei_vrp":"%%01CFM/4/UNAUTH_CHANGE(l): Configuration change by user {user} outside approved window."
  },
  "gnmi_paths":["/system/state/last-commit-actor"],
  "intent_for_resolution":"rollback_to_golden",
  "agent_fixable":"partial",
  "duration_model":"persistent",
  "cve_references":["CVE-2018-0156"],
  "specification_refs":[],
  "description":"Configuration commit from unexpected user, source, or outside an approved change window. Security event — possible insider or compromised credentials."
}
```

---

## Optical (3) — entries 53-55

### 53. `roadm_optical_loss`

```json
{
  "fault_id":"roadm_optical_loss","category":"Optical","severity":"critical","urgency":"immediate","affected_layer":"Optical",
  "applicable_roles":["ROADM"],
  "applicable_vendors":["nokia_sros"],
  "primary_alarm":{"type":"optical_signal_loss","target":"primary","primacy":90},
  "cascade":[{"delay_ms":100,"alarm":"interface_down","target":"clients_on_wavelength","primacy":90}],
  "recovery_cascade":[{"delay_ms":0,"alarm":"optical_signal_restored","target":"primary","primacy":5}],
  "snmp_oids":[
    {"vendor":"nokia_sros","oid":"1.3.6.1.4.1.6527.6.1.5","varbinds":{"opticalChannel":"<CHANNEL>","powerDbm":-40}}
  ],
  "syslog_templates":{
    "nokia_sros":"OTU-1-tmnxOpticalSignalLoss [Channel {channel}]: Signal loss on port {port}, wavelength {freq}"
  },
  "gnmi_paths":["/terminal-device/logical-channels/channel[index={channel}]/state/oper-status"],
  "intent_for_resolution":"manual_escalation",
  "agent_fixable":"partial",
  "duration_model":"persistent",
  "cve_references":[],
  "specification_refs":["ITU-T G.671","ITU-T G.798"],
  "description":"ROADM optical channel signal loss. Wavelength carrying transit traffic dropped. Protection-switching activates if configured."
}
```

### 54. `amp_gain_fail`

```json
{
  "fault_id":"amp_gain_fail","category":"Optical","severity":"high","urgency":"standard","affected_layer":"Optical",
  "applicable_roles":["ROADM"],
  "applicable_vendors":["nokia_sros"],
  "primary_alarm":{"type":"amplifier_gain_fault","target":"primary","primacy":60},
  "cascade":[{"delay_ms":300000,"alarm":"optical_signal_loss","target":"primary","primacy":90,"conditional":"signal_degradation_continues"}],
  "recovery_cascade":[{"delay_ms":0,"alarm":"amplifier_normal","target":"primary","primacy":5}],
  "snmp_oids":[
    {"vendor":"nokia_sros","oid":"1.3.6.1.4.1.6527.6.1.6","varbinds":{"amplifierId":"<AMP>"}}
  ],
  "syslog_templates":{
    "nokia_sros":"OPTICAL-2-tmnxAmpGainFault [Amp {amp_id}]: Gain control fault"
  },
  "gnmi_paths":["/terminal-device/optical-amplifiers/amplifier[name={amp_id}]/state"],
  "intent_for_resolution":"manual_escalation",
  "agent_fixable":"no",
  "duration_model":"cascading",
  "cve_references":[],
  "specification_refs":["ITU-T G.798"],
  "description":"Optical amplifier gain control failure. Signal-to-noise ratio degrading downstream; bit error rate rises. Field replacement required."
}
```

### 55. `dwdm_wavelength_drift`

```json
{
  "fault_id":"dwdm_wavelength_drift","category":"Optical","severity":"medium","urgency":"scheduled","affected_layer":"Optical",
  "applicable_roles":["ROADM"],
  "applicable_vendors":["nokia_sros"],
  "primary_alarm":{"type":"wavelength_drift","target":"primary","primacy":20,"detection":"drift_slope_exceeds_threshold"},
  "cascade":[{"delay_ms":7200000,"alarm":"optical_signal_loss","target":"primary","primacy":90,"conditional":"drift_continues_until_channel_loss"}],
  "recovery_cascade":[{"delay_ms":0,"alarm":"wavelength_locked","target":"primary","primacy":5}],
  "snmp_oids":[
    {"vendor":"nokia_sros","oid":"1.3.6.1.4.1.6527.6.1.7","varbinds":{"channelId":"<CHANNEL>","driftGhz":"<DRIFT>"}}
  ],
  "syslog_templates":{
    "nokia_sros":"OPTICAL-4-tmnxWavelengthDrift [Channel {channel}]: Wavelength drift {drift_ghz} GHz from expected"
  },
  "gnmi_paths":["/terminal-device/logical-channels/channel[index={channel}]/state/frequency"],
  "intent_for_resolution":"manual_escalation",
  "agent_fixable":"predictive",
  "duration_model":"cascading",
  "cve_references":[],
  "specification_refs":["ITU-T G.694.1"],
  "description":"DWDM wavelength drifting from grid centre. Bit error rate slowly increasing. Predictable failure — laser retune or replacement before signal lost."
}
```

---

## SR / FlexAlgo (5) — added 2026-06-01 (NetoAI-parity SR retrofit, side chat A)

Per `00-iteration_status.md` Cross-iter SR/FlexAlgo retrofit section + Decision 2. Real-vendor citations: Cisco IOS-XR Segment Routing Configuration Guide, Nokia 7750 SR-OS MPLS / IGP guides, Juniper Junos Segment Routing Configuration Guide. Standards: RFC 8402 (SR architecture), RFC 8664 (PCEP-SR), RFC 9256 (SR Policy), RFC 9350 (IGP Flex-Algo), RFC 8667 (IS-IS SR extensions).

> Templates round-trip 100% against existing vendor parsers (Cisco IOS-XR + Nokia SR-OS + Juniper Junos). Nokia format uses RFC 5424 numeric severity per the parser regex at `src/sim/vendors/nokia_sros.py:35-41` (`3` = MAJOR / error, `4` = WARNING).

### 55. `sr_policy_down`

```json
{
  "fault_id": "sr_policy_down",
  "category": "MPLS",
  "severity": "high",
  "urgency": "immediate",
  "affected_layer": "MPLS",
  "applicable_roles": ["P","PE","RR"],
  "applicable_vendors": ["cisco_iosxr","nokia_sros","juniper_junos"],
  "primary_alarm": {"type":"sr_policy_down","target":"primary","primacy":60},
  "cascade": [
    {"delay_ms":200,"alarm":"te_tunnel_reoptimization","target":"backup_sr_policies_on_head_end","primacy":20},
    {"delay_ms":1500,"alarm":"bgp_lost","target":"bgp_peers_over_sr_policy","primacy":30,"conditional":"bgp_uses_sr_policy"}
  ],
  "recovery_cascade":[
    {"delay_ms":0,"alarm":"sr_policy_up","target":"primary","primacy":5},
    {"delay_ms":800,"alarm":"bgp_established","target":"bgp_peers_over_sr_policy","primacy":5,"conditional":"bgp_uses_sr_policy"}
  ],
  "syslog_templates":{
    "cisco_iosxr":"%MPLS_SRTE-3-POLICY_STATE_DOWN : SR-TE policy {path_name}: all candidate paths down, policy operationally down",
    "nokia_sros":"MPLS-3-tmnxSrPolicyOpDown [Policy {path_name}]: SR-TE policy operationally down, all candidate paths invalid",
    "juniper_junos":"RPD_SRTE_POLICY_DOWN: SR-TE policy {path_name} operational status changed to Down, reason: {reason}"
  },
  "intent_for_resolution":"re_signal_sr_path",
  "specification_refs":["RFC 9256","RFC 8402","Cisco IOS-XR Segment Routing Configuration Guide","Nokia 7750 SR-OS MPLS Guide"],
  "description":"SR-TE policy with all candidate paths failed: head-end has no working path to the policy endpoint."
}
```

### 56. `sr_te_lsp_signalling_fail`

```json
{
  "fault_id": "sr_te_lsp_signalling_fail",
  "category": "MPLS",
  "severity": "high",
  "urgency": "immediate",
  "affected_layer": "MPLS",
  "applicable_roles": ["P","PE","RR"],
  "applicable_vendors": ["cisco_iosxr","nokia_sros","juniper_junos"],
  "primary_alarm": {"type":"sr_te_lsp_signalling_fail","target":"primary","primacy":55},
  "cascade": [
    {"delay_ms":5000,"alarm":"sr_policy_down","target":"sr_policies_using_failed_path","primacy":60,"conditional":"all_candidate_paths_failed"}
  ],
  "recovery_cascade":[{"delay_ms":0,"alarm":"sr_te_lsp_signalled","target":"primary","primacy":5}],
  "syslog_templates":{
    "cisco_iosxr":"%MPLS_SRTE-3-CPATH_SIGNALLING_FAIL : SR-TE policy {path_name} candidate path preference {value} signalling failed: {reason}",
    "nokia_sros":"MPLS-3-tmnxSrPcepCpathFail [Policy {path_name}]: PCEP candidate-path signalling failed, error {reason}",
    "juniper_junos":"RPD_SRTE_CPATH_SIGNAL_FAIL: SR-TE policy {path_name} candidate path signalling failed: reason {reason}"
  },
  "intent_for_resolution":"re_signal_sr_path",
  "specification_refs":["RFC 8664","RFC 9256","Cisco IOS-XR SR-PCE Configuration Guide"],
  "description":"SR-TE candidate-path signalling failed: PCEP exchange rejected by SR-PCE, or local CSPF could not compute a path satisfying constraints."
}
```

### 57. `flex_algo_plane_partition`

```json
{
  "fault_id": "flex_algo_plane_partition",
  "category": "MPLS",
  "severity": "high",
  "urgency": "immediate",
  "affected_layer": "L3",
  "applicable_roles": ["P","PE","RR"],
  "applicable_vendors": ["cisco_iosxr","nokia_sros","juniper_junos"],
  "primary_alarm": {"type":"flex_algo_plane_partition","target":"primary","primacy":55},
  "cascade": [
    {"delay_ms":3000,"alarm":"sr_policy_down","target":"sr_policies_on_flex_algo","primacy":60,"conditional":"policy_uses_partitioned_flex_algo"},
    {"delay_ms":1000,"alarm":"isis_metric_mismatch","target":"isis_neighbors_in_flex_algo","primacy":35}
  ],
  "recovery_cascade":[
    {"delay_ms":0,"alarm":"flex_algo_plane_converged","target":"primary","primacy":5},
    {"delay_ms":2000,"alarm":"sr_policy_up","target":"sr_policies_on_flex_algo","primacy":5,"conditional":"policy_uses_partitioned_flex_algo"}
  ],
  "syslog_templates":{
    "cisco_iosxr":"%ROUTING-ISIS-4-FLEX_ALGO_PARTITION : Flex-Algo {area}: plane partitioned, {value} unreachable nodes detected, reason {reason}",
    "nokia_sros":"ISIS-3-tmnxFlexAlgoPartition [FlexAlgo {area}]: plane partitioned, only {value} of member nodes reachable",
    "juniper_junos":"RPD_ISIS_FLEX_ALGO_PARTITION: Flex-Algo {area} plane partitioned: {value} nodes unreachable, reason {reason}"
  },
  "intent_for_resolution":"change_flex_algo_membership",
  "specification_refs":["RFC 9350","RFC 8667","Cisco IOS-XR Flex-Algo Configuration Guide","Nokia 7750 SR-OS IGP Flex-Algorithm Guide"],
  "description":"FlexAlgo plane partitioned: subset of member devices no longer reaches the rest under the algo's constraint set."
}
```

### 58. `sid_collision`

```json
{
  "fault_id": "sid_collision",
  "category": "Configuration",
  "severity": "high",
  "urgency": "immediate",
  "affected_layer": "L3",
  "applicable_roles": ["P","PE","RR"],
  "applicable_vendors": ["cisco_iosxr","nokia_sros","juniper_junos"],
  "primary_alarm": {"type":"sid_collision","target":"primary","primacy":60},
  "cascade": [
    {"delay_ms":2000,"alarm":"sr_policy_path_miscompute","target":"sr_policies_traversing_collision","primacy":35,"conditional":"policy_traverses_colliding_sid"},
    {"delay_ms":10000,"alarm":"blackhole_detected","target":"services_on_colliding_path","primacy":25,"conditional":"collision_drops_traffic"}
  ],
  "recovery_cascade":[
    {"delay_ms":0,"alarm":"sid_resolved","target":"primary","primacy":5},
    {"delay_ms":1000,"alarm":"route_normal","target":"services_on_colliding_path","primacy":5,"conditional":"collision_drops_traffic"}
  ],
  "syslog_templates":{
    "cisco_iosxr":"%ROUTING-ISIS-3-SR_SID_COLLISION : Segment Routing SID {value} announced by both local router and {neighbor}, lowest router-id retains ownership",
    "nokia_sros":"ISIS-3-tmnxSrSidCollision [SID {value}]: collision with peer {neighbor}, local router-id loses arbitration",
    "juniper_junos":"RPD_ISIS_SR_SID_COLLISION: SR SID {value} colliding with router-id {neighbor}, local router demoted, fix configuration"
  },
  "intent_for_resolution":"manual_escalation",
  "specification_refs":["RFC 8402","RFC 8667","Cisco IOS-XR Segment Routing Configuration Guide","Juniper Junos Segment Routing Configuration Guide"],
  "description":"Two devices in the SR domain announce the same SID (Node-SID, Adj-SID, or BSID). Config fault — requires operator intervention."
}
```

### 59. `sr_policy_path_miscompute`

```json
{
  "fault_id": "sr_policy_path_miscompute",
  "category": "MPLS",
  "severity": "medium",
  "urgency": "standard",
  "affected_layer": "MPLS",
  "applicable_roles": ["P","PE","RR"],
  "applicable_vendors": ["cisco_iosxr","nokia_sros","juniper_junos"],
  "primary_alarm": {"type":"sr_policy_path_miscompute","target":"primary","primacy":35,"detection":"ero_differs_from_intent"},
  "cascade": [
    {"delay_ms":30000,"alarm":"interface_congestion","target":"overused_links_on_path","primacy":20,"conditional":"miscomputed_path_overuses_link"}
  ],
  "recovery_cascade":[{"delay_ms":0,"alarm":"sr_policy_path_correct","target":"primary","primacy":5}],
  "syslog_templates":{
    "cisco_iosxr":"%MPLS_SRTE-4-CPATH_INTENT_MISMATCH : SR-TE policy {path_name} computed ERO diverges from intent, reason {reason}",
    "nokia_sros":"MPLS-4-tmnxSrPolicyEroDrift [Policy {path_name}]: computed ERO differs from operator intent",
    "juniper_junos":"RPD_SRTE_CPATH_ERO_DEVIATION: SR-TE policy {path_name} ERO deviated from intent, reason {reason}"
  },
  "intent_for_resolution":"re_signal_sr_path",
  "specification_refs":["RFC 9256","RFC 8664","Cisco IOS-XR Segment Routing Configuration Guide"],
  "description":"SR policy is operational but the head-end programmed an ERO that diverges from operator intent (alternate ECMP branch, unexpected SR-PCE ERO, or post-reopt deviation)."
}
```

> SR intents (`apply_sr_policy`, `change_flex_algo_membership`, `remove_sr_policy`, `re_signal_sr_path`) are slated for the Iter 5 critical-path retrofit (main chat) — the SR fault entries above name them in `intent_for_resolution` so the wiring is in place when the intents land. Until then the schema's `intent_for_resolution: str | None` accepts them as free-form strings; no startup-time validation against the NAPI intent catalogue.

---

## Generation script

```bash
python scripts/generate_fault_catalogue.py --output data/fault_catalogue.json
```

The script reads:
- Fault summary table (this file, machine-parsed)
- Vendor syslog template map (`01-vendor_specs.md`)
- Vendor SNMP OID map (`02-fault_catalogue_spec.md`)

Emits the canonical `fault_catalogue.json` with all 59 entries (54 baseline + 5 SR/FlexAlgo added 2026-06-01). Output validates against the JSON schema at write time.

---

## Validation gates

At sim startup:

1. All 59 fault IDs present (54 baseline + 5 SR/FlexAlgo)
2. Every fault has at least one applicable_vendor
3. Every applicable vendor has a syslog_template AND an snmp_oid entry (or gnmi_path if SNMP-N/A)
4. Cascade target selectors validate against `02-cascade_resolution.md`
5. Primary primacy is highest in the cascade (whitelist exceptions per `02-cascade_resolution.md`)
6. `intent_for_resolution` references a real intent from `intent_catalogue.md` or is null
7. `recovery_cascade` mirrors cascade structurally
8. CVE strings match regex `^CVE-[0-9]{4}-[0-9]+$`

Failure → sim refuses to start.
