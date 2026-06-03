# Vendor Specifications

Per-vendor configuration. OS versions, CLI shells, syslog header formats, command grammars, supported counter sets. Source of truth for both NAPI templates and Sim grader.

Six vendors. Each section is self-contained.

---

## Vendor index

| ID | Vendor / OS | Role coverage |
|---|---|---|
| `cisco_iosxe` | Cisco IOS-XE | PE, CE, branch CPE |
| `cisco_iosxr` | Cisco IOS-XR | Backbone P, RR, transport |
| `nokia_sros` | Nokia SR-OS | Backbone P, PE, optical (UPF removed — Ericsson is the sole 5G vendor in this project) |
| `juniper_junos` | Juniper Junos | Backbone P, RR, PE |
| `huawei_vrp` | Huawei VRP | PE, CE, AGG_SW |
| `ericsson` | Ericsson 5G NFs | AMF, SMF, UPF, NSSF, AUSF, UDM, UDR, PCF, NRF |

---

## `cisco_iosxe`

### OS versions

Allowed values for `device.os_version`:

```
17.06.04, 17.09.05, 17.12.03, 17.15.01
```

Distribution per device: weighted by recency (`17.12.03` 40%, `17.09.05` 30%, `17.15.01` 20%, `17.06.04` 10%).

### CLI shell

- Prompt: `<hostname>#` (enable mode), `<hostname>>` (user mode)
- Enable required for config: `enable`
- Config-mode entry: `configure terminal`
- Commit semantics: implicit on `end`/`exit`; no commit step required
- Comment marker: `!`

### Syslog header

RFC 3164 with Cisco extensions:

```
<PRI>TIMESTAMP HOSTNAME : %FACILITY-SEVERITY-MNEMONIC: MESSAGE-TEXT
```

Example:

```
<189>Mar  5 14:32:11 PE-FRA-03 : %LINK-3-UPDOWN: Interface GigabitEthernet0/0/1, changed state to down
```

Regex (parser-side):

```
^<\d+>\w{3}\s+\d+\s+\d+:\d+:\d+\s+(?P<hostname>\S+)\s+:\s+%(?P<facility>[A-Z]+)-(?P<severity>\d)-(?P<mnemonic>[A-Z_]+):\s+(?P<message>.*)$
```

### Selected command grammar (sim grader)

```yaml
cisco_iosxe:
  enter_config:
    pattern: '^configure terminal$'
  enter_interface:
    pattern: '^interface (?P<interface>\S+)$'
    captures: [interface]
  interface_shutdown:
    pattern: '^shutdown$'
  interface_no_shutdown:
    pattern: '^no shutdown$'
  bgp_clear:
    pattern: '^clear ip bgp (?P<neighbor>\S+) (?P<safi>soft|hard)$'
    captures: [neighbor, safi]
  end_config:
    pattern: '^end$'
```

### Counter set

CPU, memory, interface (in_bps, out_bps, in_errors, out_errors, in_discards, out_discards), temperature_c per sensor, BGP per-neighbor prefix counts.

---

## `cisco_iosxr`

### OS versions

```
7.5.4, 7.8.2, 7.10.2, 7.11.2
```

### CLI shell

- Prompt: `RP/0/RP0/CPU0:<hostname>#`
- Config-mode entry: `configure`
- Commit semantics: explicit `commit` required; uncommitted changes discarded on session close
- Comment marker: `!`

### Syslog header

```
<PRI>TIMESTAMP HOSTNAME RP/0/RP0/CPU0:TIMESTAMP : %FACILITY-MODULE-SEVERITY-MNEMONIC : MESSAGE
```

Example:

```
<189>Mar  5 14:32:11 PE-LON-02 RP/0/RP0/CPU0:Mar  5 14:32:11.243 UTC: bgp[1056]: %ROUTING-BGP-5-ADJCHANGE : neighbor 10.0.1.2 Down - Hold time expired
```

### Selected command grammar

```yaml
cisco_iosxr:
  enter_config:
    pattern: '^configure$'
  enter_interface:
    pattern: '^interface (?P<interface>\S+)$'
    captures: [interface]
  shutdown:
    pattern: '^shutdown$'
  no_shutdown:
    pattern: '^no shutdown$'
  isis_metric:
    pattern: '^router isis (?P<process>\S+) interface (?P<interface>\S+) address-family ipv4 unicast metric (?P<metric>\d+) level (?P<level>1|2|1-2)$'
    captures: [process, interface, metric, level]
  commit:
    pattern: '^commit$'
```

### Counter set

CPU per process, memory per process, interface counters as above, ISIS per-adjacency hellos, LSP per-tunnel signalled/protected status.

---

## `nokia_sros`

### OS versions

```
22.10.R4, 23.3.R3, 23.7.R2, 23.10.R1
```

### CLI shell

- Prompt: `*A:<hostname># ` (asterisk indicates uncommitted changes)
- Modes: `classic`, `md-cli`. Project standard: `md-cli`.
- Config-mode entry: `edit-config exclusive`
- Commit semantics: explicit `commit` required
- Comment marker: `# `

### Syslog header

```
<PRI>TIMESTAMP HOSTNAME EVENT_SEQUENCE Base FACILITY-SEVERITY-EVENT_NAME [SUBJECT]: MESSAGE
```

Example:

```
<189>Mar  5 14:32:11 PE-PAR-01 472 Base PORT-3-tmnxPortStateChangeProcessed [Port 1/1/c1]: Port state changed to down
```

### Selected command grammar

```yaml
nokia_sros:
  edit_config:
    pattern: '^edit-config exclusive$'
  configure_router_interface_shutdown:
    pattern: '^/configure router interface "(?P<interface>[^"]+)" shutdown$'
    captures: [interface]
  configure_router_interface_no_shutdown:
    pattern: '^/configure router interface "(?P<interface>[^"]+)" no shutdown$'
    captures: [interface]
  configure_isis_interface_metric:
    pattern: '^/configure router isis interface "(?P<interface>[^"]+)" level-(?P<level>1|2) metric (?P<metric>\d+)$'
    captures: [interface, level, metric]
  commit:
    pattern: '^commit$'
```

### Counter set

CPU, memory, optical-tx-power per port, optical-rx-power per port, interface utilisation, ISIS adjacency, BGP per-peer.

---

## `juniper_junos`

### OS versions

```
21.4R3, 22.2R3, 22.4R2, 23.2R1
```

### CLI shell

- Prompt: `<user>@<hostname>>` (operational), `<user>@<hostname>#` (config)
- Config-mode entry: `configure exclusive`
- Commit semantics: explicit `commit`; `commit confirmed <minutes>` available for rollback safety
- Comment marker: `/* ... */` or `#`

### Syslog header

Structured Junos format (RFC 5424-shaped):

```
<PRI>TIMESTAMP HOSTNAME PROCESS[PID]: TAG: MESSAGE
```

Example:

```
<189>2026-03-05T14:32:11.123Z PE-AMS-04 rpd[1453]: RPD_BGP_NEIGHBOR_STATE_CHANGED: BGP peer 10.0.2.5 (External AS 65010) changed state from Established to Idle (event HoldTime)
```

### Selected command grammar

```yaml
juniper_junos:
  configure_exclusive:
    pattern: '^configure exclusive$'
  set_interface_disable:
    pattern: '^set interfaces (?P<interface>\S+) disable$'
    captures: [interface]
  delete_interface_disable:
    pattern: '^delete interfaces (?P<interface>\S+) disable$'
    captures: [interface]
  set_isis_metric:
    pattern: '^set protocols isis interface (?P<interface>\S+) level (?P<level>1|2) metric (?P<metric>\d+)$'
    captures: [interface, level, metric]
  commit:
    pattern: '^commit$'
```

### Counter set

CPU per RE, memory per RE, interface counters, BGP per-peer, MPLS LSP, ISIS adjacencies.

---

## `huawei_vrp`

### OS versions

```
V800R022C00, V800R022C10, V800R023C00, V800R023C10
```

### CLI shell

- Prompt: `<<hostname>>` (user view), `[<hostname>]` (system view)
- Config-mode entry: `system-view`
- Commit semantics: implicit on `quit` to user view; no commit step
- Comment marker: `#`

### Syslog header

```
<PRI>TIMESTAMP HOSTNAME %%FACILITY/SEVERITY/MNEMONIC(SOURCE): MESSAGE
```

Example:

```
<189>Mar  5 14:32:11 PE-BJ-02 %%01IFNET/3/LINK_STATE(l): The line protocol IP on the interface GigabitEthernet0/0/1 has entered the DOWN state.
```

### Selected command grammar

```yaml
huawei_vrp:
  enter_system_view:
    pattern: '^system-view$'
  enter_interface:
    pattern: '^interface (?P<interface>\S+)$'
    captures: [interface]
  shutdown:
    pattern: '^shutdown$'
  undo_shutdown:
    pattern: '^undo shutdown$'
  isis_cost:
    pattern: '^isis cost (?P<metric>\d+) level-(?P<level>1|2)$'
    captures: [metric, level]
  quit:
    pattern: '^quit$'
```

### Counter set

CPU, memory, interface counters, BGP per-peer, ISIS per-adjacency.

---

## `ericsson`

5G NFs only. Configuration via NETCONF/YANG or vendor CLI shim. Sim models the CLI shim.

### OS versions

```
CNIS-23.4.0, CNIS-24.1.0, CNIS-24.3.0
```

### CLI shell

- Prompt: `<nf-instance># `
- Config-mode entry: `config terminal`
- Commit semantics: explicit `commit` with optional `validate`
- Comment marker: `!`

### Telemetry channel — Prometheus, not syslog

> **Per [ADR-0018](adr/0018-cascade-primacy-lint.md) and [01-counter_matrix.md](01-counter_matrix.md)**: Ericsson 5G NFs emit Prometheus-style metrics over `/metrics` endpoints, **not** syslog. The historical syslog block below (3GPP-shaped alarm format) is **deprecated** — kept only to document the wire format any future syslog-side integration would need to parse. The fault catalogue loader's lint rule exempts Ericsson from the "syslog template per applicable vendor" requirement.

Prometheus metric example for the `AMF_OVERLOAD` alarm equivalent:

```
# HELP amf_n1_nas_reject_total Total N1 NAS rejections by cause
# TYPE amf_n1_nas_reject_total counter
amf_n1_nas_reject_total{nf_id="amf-instance-01",cause="overload"} 12847
amf_overload_state{nf_id="amf-instance-01"} 1
```

Historical 3GPP-shaped alarm format (deprecated for Ericsson; retained for reference):

```
<PRI>TIMESTAMP HOSTNAME NF_TYPE/INSTANCE_ID: ALARM_NAME ALARM_SEVERITY [PROBABLE_CAUSE]: MESSAGE
```

Example (deprecated):

```
<188>2026-03-05T14:32:11.001Z AMF-PAR-01 AMF/amf-instance-01: AMF_OVERLOAD CRITICAL [excessiveResourceConsumption]: N1 NAS rejection rate exceeded threshold
```

### Selected command grammar

```yaml
ericsson:
  config_terminal:
    pattern: '^config terminal$'
  amf_overload_control_enable:
    pattern: '^amf overload-control enable target-reduction (?P<target_pct>\d+)$'
    captures: [target_pct]
  amf_overload_control_disable:
    pattern: '^amf overload-control disable$'
  commit:
    pattern: '^commit$'
```

### Counter set

Per-NF: CPU, memory, request_rate, error_rate, p95_latency_ms. AMF: registration_rate, n1_reject_count. SMF: pdu_session_count, session_fail_count. UPF: bytes_in, bytes_out, gtpu_errors. NRF: lookup_rate, registration_count.

---

## Vendor template file layout

```
src/napi/templates/
├── cisco_iosxe.yaml
├── cisco_iosxr.yaml
├── nokia_sros.yaml
├── juniper_junos.yaml
├── huawei_vrp.yaml
└── ericsson.yaml
```

Each template file contains one entry per intent in `intent_catalogue.yaml`:

```yaml
vendor: cisco_iosxe
intent: interface_reset
commands:
  - configure terminal
  - interface {{ interface }}
  - shutdown
  - no shutdown
  - end
```

Jinja2 templating used for variable substitution. Validation: rendered output must match grader grammar.

---

## Sim grader file layout

```
src/sim/grader/templates/
├── cisco_iosxe.yaml
├── cisco_iosxr.yaml
├── nokia_sros.yaml
├── juniper_junos.yaml
├── huawei_vrp.yaml
└── ericsson.yaml
```

Each contains the regex grammar (above) plus intent verification rules:

```yaml
intents:
  interface_reset:
    cisco_iosxe:
      required_sequence:
        - enter_config
        - enter_interface
        - interface_shutdown
        - interface_no_shutdown
        - end_config
      target_consistency:
        - enter_interface.interface == enter_interface.interface
```

---

## Syslog regex fixtures

```
tests/fixtures/vendor_syslogs/
├── cisco_iosxe.txt         # ~50 real-shape lines covering all faults
├── cisco_iosxr.txt
├── nokia_sros.txt
├── juniper_junos.txt
├── huawei_vrp.txt
└── ericsson.txt
```

Each fixture line tagged with expected normalised TMF-642 alarm fields. Round-trip test: `parse(line) == expected_alarm`.

---

## SNMP trap OID coverage

Per vendor, fault-to-OID mapping lives in:

```
src/sim/vendors/{vendor}_snmp_oids.yaml
```

Example (Cisco):

```yaml
cisco_iosxe:
  interface_down: 1.3.6.1.6.3.1.1.5.3
  interface_up:   1.3.6.1.6.3.1.1.5.4
  bgp_state_change: 1.3.6.1.2.1.15.7.2
```

Full OID set lives in `fault_catalogue_spec.md`.

---

## gNMI / OpenConfig paths

All vendors expose a common OpenConfig path set via the sim gNMI server:

```
/interfaces/interface[name=*]/state/{oper-status,in-octets,out-octets,in-errors,out-errors}
/network-instances/network-instance[name=*]/protocols/protocol[identifier=BGP]/bgp/neighbors/neighbor[neighbor-address=*]/state/session-state
/system/cpu/state/avg
/system/memory/state/used
```

Path conformance to OpenConfig YANG modules. Optional vendor-deviation paths supported per vendor.
