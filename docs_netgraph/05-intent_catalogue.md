# Intent Catalogue

The full set of NAPI write intents. Twenty entries. Each declares params, preconditions, postconditions, reversal intent, vendor coverage, and safety class.

Intent is the unit of operator action. Agents never emit raw CLI. They emit intents; NAPI renders.

---

## Vendor coverage note

"All six" in the entries below is shorthand for **all five router vendors** (Cisco IOS-XE, Cisco IOS-XR, Nokia SR-OS, Juniper Junos, Huawei VRP). **Ericsson is a 5G-core vendor only** in this project — it supplies AMF/SMF/UPF/NRF/AUSF NFs, not routers — so it appears on `enable_amf_overload_control` (and its reversal) only. This matches the per-vendor template enumeration in [01-vendor_templates_full.md](01-vendor_templates_full.md) and NetoAI's real product surface (multi-vendor with per-vendor intent coverage). The YAML at the bottom of this file is illustrative; `src/napi/intent_catalogue.yaml` is the source of truth.

---

## Catalogue structure

Each intent definition has these fields:

| Field | Type | Purpose |
|---|---|---|
| `id` | string | Stable identifier (snake_case) |
| `description` | string | One-line plain English |
| `params` | object | Typed parameters required for rendering |
| `preconditions` | list[string] | Evaluated against Twin before plan presented |
| `postconditions` | list[string] | Evaluated against Twin after confirmation poll |
| `reversal_intent` | string \| null | Intent that undoes this one; `null` if non-reversible |
| `vendors` | list[string] | Vendor IDs supported |
| `safety_class` | enum | `low_risk` / `medium_risk` / `high_risk` / `non_reversible` |
| `default_sla_sec` | int | Convergence SLA for NAPI confirmation poll |

---

## The twenty intents

### 1. `interface_reset`

- **Description**: Shut and unshut an interface to recover from soft fault
- **Params**: `device: str`, `interface: str`
- **Preconditions**: `device.oper_status == "UP"`, `interface.admin_status == "UP"`, `alternate_paths(device) >= 1`
- **Postconditions**: `interface.oper_status == "UP"` within SLA
- **Reversal**: none (action is self-reverting)
- **Vendors**: all six
- **Safety class**: `medium_risk`
- **Default SLA**: 60s

### 2. `interface_shutdown`

- **Description**: Administratively disable an interface
- **Params**: `device: str`, `interface: str`
- **Preconditions**: `alternate_paths(device, interface) >= 1`
- **Postconditions**: `interface.admin_status == "DOWN"`
- **Reversal**: `interface_unshutdown`
- **Vendors**: all six
- **Safety class**: `high_risk`
- **Default SLA**: 10s

### 3. `interface_unshutdown`

- **Description**: Restore an interface from admin-down
- **Params**: `device: str`, `interface: str`
- **Preconditions**: `interface.admin_status == "DOWN"`
- **Postconditions**: `interface.oper_status == "UP"` within SLA
- **Reversal**: `interface_shutdown`
- **Vendors**: all six
- **Safety class**: `low_risk`
- **Default SLA**: 30s

### 4. `clear_bgp_neighbor`

- **Description**: Soft-reset a single BGP session
- **Params**: `device: str`, `neighbor_ip: str`, `address_family: enum[ipv4_unicast, ipv6_unicast, vpnv4]`
- **Preconditions**: `bgp_neighbor.state in [Established, Active, Idle]`
- **Postconditions**: `bgp_neighbor.state == "Established"` within SLA
- **Reversal**: none
- **Vendors**: all six
- **Safety class**: `medium_risk`
- **Default SLA**: 60s

### 5. `apply_bgp_dampening`

- **Description**: Enable RFC 2439 dampening on a neighbor
- **Params**: `device: str`, `neighbor_ip: str`, `half_life_sec: int`, `suppress_threshold: int`, `reuse_threshold: int`, `max_suppress_sec: int`
- **Preconditions**: `bgp_neighbor exists`
- **Postconditions**: dampening config present in running_config
- **Reversal**: `remove_bgp_dampening`
- **Vendors**: cisco_iosxe, cisco_iosxr, nokia_sros, juniper_junos, huawei_vrp
- **Safety class**: `medium_risk`
- **Default SLA**: 30s

### 6. `unsuppress_bgp_prefix`

- **Description**: Manually unsuppress a dampened prefix
- **Params**: `device: str`, `prefix: cidr`
- **Preconditions**: `prefix.dampened == true`
- **Postconditions**: `prefix.dampened == false` and `prefix.in_rib == true`
- **Reversal**: none
- **Vendors**: all six
- **Safety class**: `low_risk`
- **Default SLA**: 15s

### 7. `apply_prefix_filter`

- **Description**: Install an inbound or outbound prefix filter on a BGP neighbor
- **Params**: `device: str`, `neighbor_ip: str`, `direction: enum[in, out]`, `prefix_list: list[cidr]`, `action: enum[permit, deny]`
- **Preconditions**: `bgp_neighbor exists`
- **Postconditions**: filter present in running_config, neighbor session unchanged
- **Reversal**: `remove_prefix_filter`
- **Vendors**: all six
- **Safety class**: `high_risk`
- **Default SLA**: 30s

### 8. `apply_rpki_filter`

- **Description**: Enable RPKI origin validation on a BGP session
- **Params**: `device: str`, `neighbor_ip: str`, `invalid_action: enum[drop, deprefer]`
- **Preconditions**: `bgp_neighbor exists`, RPKI cache reachable
- **Postconditions**: validation_state visible per prefix
- **Reversal**: `disable_rpki_filter`
- **Vendors**: cisco_iosxe, cisco_iosxr, nokia_sros, juniper_junos
- **Safety class**: `medium_risk`
- **Default SLA**: 60s

### 9. `traffic_failover`

- **Description**: Move traffic off a link by bumping IGP metric on the parallel path
- **Params**: `device: str`, `interface: str`, `new_metric: int` (must be higher than current)
- **Preconditions**: `alternate_paths(device) >= 1`, `alternate_path.spare_capacity_gbps >= rerouted_traffic_gbps`, no resulting loops
- **Postconditions**: traffic counters on original link decrease; alternate-path counters increase
- **Reversal**: `restore_igp_metric` (apply prior metric)
- **Vendors**: all six
- **Safety class**: `high_risk`
- **Default SLA**: 120s

### 10. `clear_ospf_process`

- **Description**: Restart OSPF process on a device
- **Params**: `device: str`, `process_id: int`
- **Preconditions**: device has OSPF neighbors; `not device.in_maintenance_window`
- **Postconditions**: OSPF adjacencies re-establish within SLA
- **Reversal**: none
- **Vendors**: cisco_iosxe, cisco_iosxr, nokia_sros, juniper_junos, huawei_vrp
- **Safety class**: `high_risk`
- **Default SLA**: 120s

### 11. `clear_isis_neighbor`

- **Description**: Reset a specific ISIS adjacency
- **Params**: `device: str`, `system_id: str`
- **Preconditions**: ISIS neighbor present
- **Postconditions**: adjacency state `Up` within SLA
- **Reversal**: none
- **Vendors**: cisco_iosxr, nokia_sros, juniper_junos, huawei_vrp
- **Safety class**: `medium_risk`
- **Default SLA**: 60s

### 12. `correct_isis_metric`

- **Description**: Set ISIS metric on an interface to a target value
- **Params**: `device: str`, `interface: str`, `metric: int`, `level: enum[1, 2, 1-2]`
- **Preconditions**: ISIS enabled on interface
- **Postconditions**: SPF runs; updated metric visible in LSDB
- **Reversal**: `restore_isis_metric`
- **Vendors**: cisco_iosxr, nokia_sros, juniper_junos, huawei_vrp
- **Safety class**: `high_risk`
- **Default SLA**: 60s

### 13. `re_signal_lsp`

- **Description**: Force re-signalling of an RSVP-TE LSP
- **Params**: `device: str`, `lsp_name: str`
- **Preconditions**: LSP exists, head-end is `device`
- **Postconditions**: `lsp.state == "Up"` within SLA
- **Reversal**: none
- **Vendors**: cisco_iosxr, nokia_sros, juniper_junos
- **Safety class**: `medium_risk`
- **Default SLA**: 90s

### 14. `swap_to_backup_tunnel`

- **Description**: Force LSP onto its pre-configured backup
- **Params**: `device: str`, `lsp_name: str`
- **Preconditions**: backup tunnel configured and `Up`
- **Postconditions**: active path matches backup ERO
- **Reversal**: `restore_primary_tunnel`
- **Vendors**: cisco_iosxr, nokia_sros, juniper_junos
- **Safety class**: `medium_risk`
- **Default SLA**: 60s

### 15. `clear_ldp_session`

- **Description**: Reset an LDP session with a peer
- **Params**: `device: str`, `peer_router_id: str`
- **Preconditions**: LDP peer exists
- **Postconditions**: LDP session state `Operational` within SLA
- **Reversal**: none
- **Vendors**: cisco_iosxe, cisco_iosxr, nokia_sros, juniper_junos, huawei_vrp
- **Safety class**: `medium_risk`
- **Default SLA**: 60s

### 16. `rollback_to_golden`

- **Description**: Restore device running config to last known-good snapshot
- **Params**: `device: str`, `snapshot_id: uuid`
- **Preconditions**: snapshot exists and matches device vendor
- **Postconditions**: running_config hash equals snapshot hash
- **Reversal**: `rollback_to_snapshot` with prior snapshot id
- **Vendors**: all six
- **Safety class**: `high_risk`
- **Default SLA**: 180s

### 17. `apply_qos_policy`

- **Description**: Attach a QoS policy template to an interface
- **Params**: `device: str`, `interface: str`, `policy_name: str`, `direction: enum[ingress, egress]`
- **Preconditions**: policy_name defined on device or pushable
- **Postconditions**: per-class counters visible
- **Reversal**: `detach_qos_policy`
- **Vendors**: cisco_iosxe, cisco_iosxr, nokia_sros, juniper_junos, huawei_vrp
- **Safety class**: `medium_risk`
- **Default SLA**: 30s

### 18. `disable_offending_port`

- **Description**: Shut a port flagged by L2 fault detection (mac-flap, BPDU guard, storm)
- **Params**: `device: str`, `interface: str`, `reason: str`
- **Preconditions**: interface currently UP, not a critical uplink
- **Postconditions**: `interface.admin_status == "DOWN"`
- **Reversal**: `interface_unshutdown`
- **Vendors**: cisco_iosxe, nokia_sros, juniper_junos, huawei_vrp
- **Safety class**: `medium_risk`
- **Default SLA**: 10s

### 19. `enable_storm_control`

- **Description**: Enable storm-control on a port with broadcast/multicast/unicast thresholds
- **Params**: `device: str`, `interface: str`, `broadcast_pct: float`, `multicast_pct: float`, `unicast_pct: float`
- **Preconditions**: port supports storm-control
- **Postconditions**: storm-control config present
- **Reversal**: `disable_storm_control`
- **Vendors**: cisco_iosxe, juniper_junos, huawei_vrp
- **Safety class**: `low_risk`
- **Default SLA**: 30s

### 20. `enable_amf_overload_control`

- **Description**: Trigger 3GPP TS 23.501 §5.19 AMF overload control
- **Params**: `device: str` (AMF NF), `target_load_reduction_pct: int`
- **Preconditions**: device.role == "AMF", `cpu_pct > 80`
- **Postconditions**: `n1_nas_reject_count` rises, `cpu_pct` declines within SLA
- **Reversal**: `clear_amf_overload_control`
- **Vendors**: ericsson
- **Safety class**: `high_risk`
- **Default SLA**: 120s

---

## Reversal map

```
interface_shutdown        ↔ interface_unshutdown
apply_bgp_dampening       → remove_bgp_dampening
apply_prefix_filter       → remove_prefix_filter
apply_rpki_filter         → disable_rpki_filter
traffic_failover          → restore_igp_metric
correct_isis_metric       → restore_isis_metric
swap_to_backup_tunnel     → restore_primary_tunnel
rollback_to_golden        → rollback_to_snapshot (prior)
apply_qos_policy          → detach_qos_policy
disable_offending_port    → interface_unshutdown
enable_storm_control      → disable_storm_control
enable_amf_overload_control → clear_amf_overload_control
```

Reversal intents inherit safety class of the forward intent.

---

## Catalogue file

Stored at `src/napi/intent_catalogue.yaml`. Loaded at NAPI startup. Pydantic-validated.

```yaml
intents:
  - id: interface_reset
    description: Shut and unshut an interface to recover from soft fault
    params:
      device: {type: str, required: true}
      interface: {type: str, required: true}
    preconditions:
      - device.oper_status == "UP"
      - interface.admin_status == "UP"
      - alternate_paths(device) >= 1
    postconditions:
      - interface.oper_status == "UP"
    reversal_intent: null
    vendors: [cisco_iosxe, cisco_iosxr, nokia_sros, juniper_junos, huawei_vrp]
    safety_class: medium_risk
    default_sla_sec: 60
  # ...nineteen more
```

Ericsson appears in `vendors` lists only for `enable_amf_overload_control` and its reversal; it is the 5G-NF vendor in this project and is not a router. See the vendor-coverage note at the top of this file.

---

## Render-time parameter conversions

A small handful of intent params have unit conversions at render time because vendor templates use different units than the intent contract:

- `apply_bgp_dampening.half_life_sec` (intent, seconds) → templates substitute `half_life_min = half_life_sec // 60` for Cisco / Juniper / Nokia / Huawei syntax which uses minutes
- `apply_bgp_dampening.max_suppress_sec` (intent, seconds) → `max_suppress_min = max_suppress_sec // 60` likewise
- IP prefixes pass as either CIDR string or `(network, mask)` pair depending on vendor

These conversions are renderer-side; the intent catalogue stays in canonical SI / standard units.

---

## Per-intent applicability notes

Some intents don't apply to every vendor in the project — flagged here so vendor-template validation doesn't reject:

- `apply_rpki_filter`: Cisco IOS-XE/XR, Nokia SR-OS, Juniper Junos only. Huawei VRP excluded because the operator-visible RPKI ROV config in our scope is limited; revisit in v1.1.
- `clear_isis_neighbor` / `correct_isis_metric`: not applicable to Cisco IOS-XE (no per-interface ISIS metric in our IOS-XE scope) or Ericsson.
- `re_signal_lsp` / `swap_to_backup_tunnel`: Cisco IOS-XR + Nokia SR-OS + Juniper Junos only (MPLS-TE coverage).
- `enable_storm_control`: L2 platforms only — Cisco IOS-XE + Juniper Junos + Huawei VRP.
- `disable_offending_port`: Cisco IOS-XE + Nokia + Juniper + Huawei (Cisco IOS-XR uses generic interface_shutdown instead).
- All non-5G intents: not applicable to Ericsson.

---

## Adding new intents

1. Append to `intent_catalogue.yaml`
2. Add per-vendor CLI template under `src/napi/templates/{vendor}.yaml`
3. Add per-vendor grader grammar in sim
4. Add safety constraint in `src/napi/safety/constraints.yaml`
5. Add agent prompt awareness (intent appears in tool schema)
6. Add unit test for renderer + grader round-trip
