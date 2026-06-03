# Vendor Grammar Regex — Full Set

The complete grammar regex set used by the sim grader to validate NAPI's rendered commands. One section per vendor, covering every intent applicable to that vendor.

Grammar matches commands line-by-line. Each rule has:
- `pattern` — Python regex
- `captures` — named capture groups available to the verifier
- `effect` — optional side-effect description (state mutation in sim)
- `context` — optional required entry context (e.g. interface block, config mode)

Loaded at runtime from `src/sim/grader/grammars/<vendor>.yaml`.

Intent verification (separate from grammar) cross-checks that the captured groups align with intent params. See "Intent verification rules" at end of each vendor section.

---

## Cisco IOS-XE

```yaml
cisco_iosxe:

  # Configuration entry/exit
  enter_config:
    pattern: '^configure terminal$'
  end_config:
    pattern: '^end$'

  # Interface
  enter_interface:
    pattern: '^interface (?P<interface>\S+)$'
    captures: [interface]
    context_set: interface_block
  interface_shutdown:
    pattern: '^shutdown$'
    context: interface_block
    effect: "set interface.admin_status = DOWN"
  interface_no_shutdown:
    pattern: '^no shutdown$'
    context: interface_block
    effect: "set interface.admin_status = UP"
  interface_description:
    pattern: '^description (?P<description>.+)$'
    context: interface_block

  # BGP
  enter_router_bgp:
    pattern: '^router bgp (?P<local_as>\d+)$'
    captures: [local_as]
    context_set: bgp_block
  bgp_clear_v4:
    pattern: '^clear ip bgp (?P<neighbor>\S+)(?: (?P<safi>soft|hard))?$'
    captures: [neighbor, safi]
    effect: "reset bgp session"
  bgp_clear_v6:
    pattern: '^clear bgp ipv6 unicast (?P<neighbor>\S+)(?: (?P<safi>soft|hard))?$'
    captures: [neighbor, safi]
  bgp_clear_vpnv4:
    pattern: '^clear bgp vpnv4 unicast all (?P<neighbor>\S+) soft$'
    captures: [neighbor]
  bgp_dampening:
    pattern: '^bgp dampening (?P<half_life>\d+) (?P<reuse>\d+) (?P<suppress>\d+) (?P<max_suppress>\d+)$'
    context: bgp_block
    captures: [half_life, reuse, suppress, max_suppress]
  bgp_no_dampening:
    pattern: '^no bgp dampening$'
    context: bgp_block
  bgp_dampening_clear:
    pattern: '^clear ip bgp dampening (?P<prefix>\S+) (?P<mask>\S+)$'
    captures: [prefix, mask]
  bgp_neighbor_prefix_list:
    pattern: '^neighbor (?P<neighbor>\S+) prefix-list (?P<list_name>\S+) (?P<direction>in|out)$'
    context: bgp_block
    captures: [neighbor, list_name, direction]
  bgp_neighbor_route_map:
    pattern: '^neighbor (?P<neighbor>\S+) route-map (?P<rm_name>\S+) (?P<direction>in|out)$'
    context: bgp_block
    captures: [neighbor, rm_name, direction]
  bgp_rpki_server:
    pattern: '^bgp rpki server tcp (?P<ip>\S+) port (?P<port>\d+) refresh (?P<refresh>\d+)$'
    context: bgp_block
    captures: [ip, port, refresh]
  bgp_rpki_announce:
    pattern: '^neighbor (?P<neighbor>\S+) announce rpki state$'
    context: bgp_block
    captures: [neighbor]
  bgp_bestpath_rpki:
    pattern: '^bgp bestpath prefix-validate (?P<mode>disallow-invalid|allow-invalid)$'
    context: bgp_block
    captures: [mode]

  # Prefix list
  ip_prefix_list:
    pattern: '^ip prefix-list (?P<list_name>\S+) seq (?P<seq>\d+) (?P<action>permit|deny) (?P<prefix>\S+)$'
    captures: [list_name, seq, action, prefix]

  # OSPF
  clear_ospf_process:
    pattern: '^clear ip ospf (?P<process_id>\d+) process$'
    captures: [process_id]
  interface_ospf_cost:
    pattern: '^ip ospf cost (?P<cost>\d+)$'
    context: interface_block
    captures: [cost]

  # ISIS (limited on IOS-XE)
  interface_isis_metric:
    pattern: '^isis metric (?P<metric>\d+)(?: (?P<level>level-1|level-2))?$'
    context: interface_block
    captures: [metric, level]
  clear_clns_neighbors:
    pattern: '^clear clns neighbors$'

  # MPLS / LDP
  clear_ldp_neighbor:
    pattern: '^clear mpls ldp neighbor (?P<peer>\S+)$'
    captures: [peer]
  mpls_te_reopt:
    pattern: '^mpls traffic-eng tunnels reoptimize tunnel-te (?P<tunnel>\S+)$'
    captures: [tunnel]

  # QoS
  interface_service_policy:
    pattern: '^service-policy (?P<direction>input|output) (?P<policy_name>\S+)$'
    context: interface_block
    captures: [direction, policy_name]
  no_service_policy:
    pattern: '^no service-policy (?P<direction>input|output) (?P<policy_name>\S+)$'
    context: interface_block
    captures: [direction, policy_name]

  # Storm control
  storm_control:
    pattern: '^storm-control (?P<kind>broadcast|multicast|unicast) level (?P<pct>\d+(?:\.\d+)?)$'
    context: interface_block
    captures: [kind, pct]
  no_storm_control:
    pattern: '^no storm-control (?P<kind>broadcast|multicast|unicast)$'
    context: interface_block

  # Rollback
  config_replace:
    pattern: '^configure replace flash:(?P<file>\S+\.cfg) force$'
    captures: [file]
    effect: "load snapshot config"
  write_memory:
    pattern: '^write memory$'

# Intent verification rules
intents:
  interface_reset:
    sequence: [enter_config, enter_interface, interface_shutdown, interface_no_shutdown, end_config]
    same_capture: { enter_interface.interface }
  interface_shutdown:
    sequence: [enter_config, enter_interface, interface_shutdown, end_config]
    require_capture: enter_interface.interface == params.interface
  interface_unshutdown:
    sequence: [enter_config, enter_interface, interface_no_shutdown, end_config]
  clear_bgp_neighbor:
    sequence_one_of:
      - [bgp_clear_v4]
      - [bgp_clear_v6]
      - [bgp_clear_vpnv4]
    require_capture: "*.neighbor == params.neighbor_ip"
  apply_bgp_dampening:
    sequence: [enter_config, enter_router_bgp, bgp_dampening, end_config]
    require_capture: enter_router_bgp.local_as == params.local_as
  unsuppress_bgp_prefix:
    sequence: [bgp_dampening_clear]
    require_capture: "bgp_dampening_clear.prefix matches params.prefix.network"
  apply_prefix_filter:
    sequence: [enter_config, "ip_prefix_list+", enter_router_bgp, bgp_neighbor_prefix_list, end_config]
  apply_rpki_filter:
    sequence: [enter_config, enter_router_bgp, bgp_rpki_server, bgp_rpki_announce, bgp_bestpath_rpki, end_config]
  traffic_failover:
    sequence: [enter_config, enter_interface, interface_isis_metric, end_config]
    require_capture: interface_isis_metric.metric == params.new_metric
  clear_ospf_process:
    sequence: [clear_ospf_process]
  clear_ldp_session:
    sequence: [clear_ldp_neighbor]
  rollback_to_golden:
    sequence: [config_replace, write_memory]
  apply_qos_policy:
    sequence: [enter_config, enter_interface, interface_service_policy, end_config]
  disable_offending_port:
    sequence: [enter_config, enter_interface, interface_shutdown, interface_description, end_config]
  enable_storm_control:
    sequence: [enter_config, enter_interface, "storm_control{3}", end_config]
    require: "broadcast, multicast, unicast all present"
```

---

## Cisco IOS-XR

```yaml
cisco_iosxr:

  enter_config:
    pattern: '^configure$'
  commit:
    pattern: '^commit$'
    effect: "commit pending config"
  exit_inner:
    pattern: '^exit$'
  commit_replace:
    pattern: '^commit replace$'
    effect: "replace running config from staged"
  load_config:
    pattern: '^load configuration (?P<file>\S+\.cfg)$'
    captures: [file]

  # Interface
  enter_interface:
    pattern: '^interface (?P<interface>\S+)$'
    captures: [interface]
    context_set: interface_block
  interface_shutdown:
    pattern: '^shutdown$'
    context: interface_block
  interface_no_shutdown:
    pattern: '^no shutdown$'
    context: interface_block

  # BGP
  enter_router_bgp:
    pattern: '^router bgp (?P<local_as>\d+)$'
    captures: [local_as]
    context_set: bgp_block
  enter_bgp_neighbor:
    pattern: '^neighbor (?P<neighbor>\S+)$'
    context: bgp_block
    captures: [neighbor]
    context_set: bgp_neighbor_block
  enter_bgp_af:
    pattern: '^address-family (?P<af>ipv4 unicast|ipv6 unicast|vpnv4 unicast)$'
    context: bgp_neighbor_block
    captures: [af]
    context_set: bgp_af_block
  bgp_clear:
    pattern: '^clear bgp (?P<af>\S+(?: \S+)?) (?P<neighbor>\S+)(?: (?P<safi>soft))?$'
    captures: [af, neighbor, safi]
  bgp_dampening:
    pattern: '^bgp dampening (?P<half_life>\d+) (?P<reuse>\d+) (?P<suppress>\d+) (?P<max_suppress>\d+)$'
    context: bgp_block
    captures: [half_life, reuse, suppress, max_suppress]
  bgp_no_dampening:
    pattern: '^no bgp dampening$'
    context: bgp_block
  bgp_dampening_clear:
    pattern: '^clear bgp (?P<af>\S+(?: \S+)?) dampening (?P<prefix>\S+)$'
    captures: [af, prefix]
  bgp_route_policy:
    pattern: '^route-policy (?P<rp>\S+) (?P<direction>in|out)$'
    context: bgp_af_block
    captures: [rp, direction]
  bgp_rpki_server:
    pattern: '^rpki server (?P<ip>\S+)$'
    context: bgp_block
    captures: [ip]
    context_set: bgp_rpki_block
  bgp_rpki_port:
    pattern: '^transport tcp port (?P<port>\d+)$'
    context: bgp_rpki_block
    captures: [port]
  bgp_validity:
    pattern: '^bgp bestpath origin-as use validity$'
    context: bgp_block
  bgp_rpki_extcomm:
    pattern: '^rpki-extended-community (?P<action>drop-invalid|deprefer-invalid)$'
    context: bgp_af_block
    captures: [action]

  # Prefix-set / Route-policy
  enter_prefix_set:
    pattern: '^prefix-set (?P<set_name>\S+)$'
    captures: [set_name]
    context_set: prefix_set_block
  prefix_set_entry:
    pattern: '^(?P<prefix>\S+),?$'
    context: prefix_set_block
    captures: [prefix]
  end_set:
    pattern: '^end-set$'
    context: prefix_set_block
  enter_route_policy:
    pattern: '^route-policy (?P<rp>\S+)$'
    captures: [rp]
    context_set: route_policy_block
  route_policy_if:
    pattern: '^if destination in (?P<set_name>\S+) then (?P<action>permit|deny|drop|accept) endif$'
    context: route_policy_block
    captures: [set_name, action]
  end_policy:
    pattern: '^end-policy$'
    context: route_policy_block

  # OSPF
  clear_ospf_process:
    pattern: '^clear ospf process (?P<process_id>\d+)$'
    captures: [process_id]

  # ISIS
  enter_router_isis:
    pattern: '^router isis (?P<process>\S+)$'
    captures: [process]
    context_set: isis_block
  enter_isis_interface:
    pattern: '^interface (?P<interface>\S+)$'
    context: isis_block
    captures: [interface]
    context_set: isis_interface_block
  enter_isis_af:
    pattern: '^address-family ipv4 unicast$'
    context: isis_interface_block
    context_set: isis_af_block
  isis_metric:
    pattern: '^metric (?P<metric>\d+)(?: level (?P<level>1|2|1-2))?$'
    context: isis_af_block
    captures: [metric, level]
  clear_isis_neighbor:
    pattern: '^clear isis (?P<process>\S+) neighbor (?P<system_id>\S+)$'
    captures: [process, system_id]

  # MPLS-TE
  mpls_te_reopt:
    pattern: '^mpls traffic-eng tunnels reoptimize tunnel-te (?P<tunnel>\S+)$'
    captures: [tunnel]
  enter_mpls_te:
    pattern: '^mpls traffic-eng$'
    context_set: mpls_te_block
  enter_mpls_interface:
    pattern: '^interface (?P<tunnel>\S+)$'
    context: mpls_te_block
    captures: [tunnel]
    context_set: mpls_te_interface_block
  backup_path:
    pattern: '^backup-path tunnel-te (?P<backup>\S+)$'
    context: mpls_te_interface_block
    captures: [backup]
  forward_class:
    pattern: '^forward-class (?P<fc>\S+)$'
    context: mpls_te_interface_block
    captures: [fc]

  # LDP
  clear_ldp:
    pattern: '^clear mpls ldp neighbor (?P<peer>\S+)$'
    captures: [peer]

  # QoS
  interface_service_policy:
    pattern: '^service-policy (?P<direction>input|output) (?P<policy_name>\S+)$'
    context: interface_block
    captures: [direction, policy_name]

# Intent verification rules
intents:
  interface_reset:
    sequence: [enter_config, enter_interface, interface_shutdown, commit, interface_no_shutdown, commit, exit_inner, exit_inner]
  interface_shutdown:
    sequence: [enter_config, enter_interface, interface_shutdown, commit, exit_inner, exit_inner]
  clear_bgp_neighbor:
    sequence: [bgp_clear]
  apply_bgp_dampening:
    sequence: [enter_config, enter_router_bgp, bgp_dampening, commit, exit_inner, exit_inner]
  apply_rpki_filter:
    sequence: [enter_config, enter_router_bgp, bgp_rpki_server, bgp_rpki_port, exit_inner, bgp_validity, enter_bgp_neighbor, enter_bgp_af, bgp_rpki_extcomm, commit, exit_inner, exit_inner, exit_inner, exit_inner]
  traffic_failover:
    sequence: [enter_config, enter_router_isis, enter_isis_interface, enter_isis_af, isis_metric, commit, exit_inner, exit_inner, exit_inner, exit_inner]
  clear_ospf_process:
    sequence: [clear_ospf_process]
  clear_isis_neighbor:
    sequence: [clear_isis_neighbor]
  correct_isis_metric:
    sequence: [enter_config, enter_router_isis, enter_isis_interface, enter_isis_af, isis_metric, commit, exit_inner, exit_inner, exit_inner, exit_inner]
  re_signal_lsp:
    sequence: [mpls_te_reopt]
  swap_to_backup_tunnel:
    sequence: [enter_config, enter_mpls_te, enter_mpls_interface, backup_path, forward_class, commit, exit_inner, exit_inner, exit_inner]
  clear_ldp_session:
    sequence: [clear_ldp]
  rollback_to_golden:
    sequence: [enter_config, load_config, commit_replace]
  apply_qos_policy:
    sequence: [enter_config, enter_interface, interface_service_policy, commit, exit_inner, exit_inner]
```

---

## Nokia SR-OS (MD-CLI)

```yaml
nokia_sros:

  edit_config:
    pattern: '^edit-config exclusive$'
  commit:
    pattern: '^commit$'
  quit:
    pattern: '^quit$'

  # Interface
  configure_router_interface_admin:
    pattern: '^/configure router interface "(?P<interface>[^"]+)" admin-state (?P<state>enable|disable)$'
    captures: [interface, state]
  configure_router_interface_description:
    pattern: '^/configure router interface "(?P<interface>[^"]+)" description "(?P<description>[^"]+)"$'
    captures: [interface, description]

  # BGP
  clear_bgp_neighbor:
    pattern: '^/clear router bgp neighbor (?P<neighbor>\S+)(?: (?P<safi>soft))?(?: family (?P<af>\S+))?$'
    captures: [neighbor, safi, af]
  configure_bgp_damping:
    pattern: '^/configure router bgp damping half-life (?P<half_life>\d+) reuse (?P<reuse>\d+) suppress (?P<suppress>\d+) max-suppress (?P<max_suppress>\d+)$'
    captures: [half_life, reuse, suppress, max_suppress]
  configure_bgp_damping_disable:
    pattern: '^/configure router bgp damping admin-state disable$'
  clear_bgp_dampening:
    pattern: '^/clear router bgp dampening prefix (?P<prefix>\S+)$'
    captures: [prefix]
  configure_match_list:
    pattern: '^/configure filter match-list ip-prefix-list "(?P<list_name>[^"]+)"(?: apply-path bgp-peer-prefix)?(?: prefix (?P<prefix>\S+))?$'
    captures: [list_name, prefix]
  configure_bgp_prefix_list:
    pattern: '^/configure router bgp neighbor (?P<neighbor>\S+) family (?P<af>\S+) prefix-list "(?P<list_name>[^"]+)" (?P<direction>in|out) action (?P<action>permit|deny)$'
    captures: [neighbor, af, list_name, direction, action]
  configure_rpki_session:
    pattern: '^/configure router rpki session (?P<ip>\S+) port (?P<port>\d+)$'
    captures: [ip, port]
  configure_bgp_origin_validation:
    pattern: '^/configure router bgp neighbor (?P<neighbor>\S+) family (?P<af>\S+) origin-validation (?P<action>reject-invalid|deprefer-invalid)$'
    captures: [neighbor, af, action]

  # OSPF
  clear_ospf_process:
    pattern: '^/clear router ospf instance (?P<process_id>\d+) process$'
    captures: [process_id]

  # ISIS
  configure_isis_interface_metric:
    pattern: '^/configure router isis interface "(?P<interface>[^"]+)" level-(?P<level>1|2) metric (?P<metric>\d+)$'
    captures: [interface, level, metric]
  clear_isis_adjacency:
    pattern: '^/clear router isis instance (?P<instance>\S+) adjacency system-id "(?P<system_id>[^"]+)"$'
    captures: [instance, system_id]

  # MPLS
  tools_mpls_resignal:
    pattern: '^/tools perform router mpls resignal lsp "(?P<lsp>[^"]+)"$'
    captures: [lsp]
  tools_mpls_switch:
    pattern: '^/tools perform router mpls switch-path lsp "(?P<lsp>[^"]+)" path "(?P<path>[^"]+)"$'
    captures: [lsp, path]
  clear_ldp_session:
    pattern: '^/clear router ldp session (?P<peer>\S+)$'
    captures: [peer]

  # QoS
  configure_router_interface_qos:
    pattern: '^/configure router interface "(?P<interface>[^"]+)" qos (?P<direction>ingress|egress)-policy-id "(?P<policy_name>[^"]+)"$'
    captures: [interface, direction, policy_name]

  # Rollback
  admin_rollback:
    pattern: '^/admin rollback revert (?P<snapshot>\S+)$'
    captures: [snapshot]

# Intent verification rules
intents:
  interface_reset:
    sequence: [edit_config, configure_router_interface_admin (disable), commit, configure_router_interface_admin (enable), commit, quit]
    require_capture: "both configure_router_interface_admin.interface match params.interface"
  interface_shutdown:
    sequence: [edit_config, configure_router_interface_admin (disable), commit, quit]
  clear_bgp_neighbor:
    sequence: [clear_bgp_neighbor]
  apply_bgp_dampening:
    sequence: [edit_config, configure_bgp_damping, commit, quit]
  unsuppress_bgp_prefix:
    sequence: [clear_bgp_dampening]
  apply_prefix_filter:
    sequence: [edit_config, "configure_match_list+", configure_bgp_prefix_list, commit, quit]
  apply_rpki_filter:
    sequence: [edit_config, configure_rpki_session, configure_bgp_origin_validation, commit, quit]
  traffic_failover:
    sequence: [edit_config, configure_isis_interface_metric, commit, quit]
  clear_ospf_process:
    sequence: [clear_ospf_process]
  clear_isis_neighbor:
    sequence: [clear_isis_adjacency]
  correct_isis_metric:
    sequence: [edit_config, configure_isis_interface_metric, commit, quit]
  re_signal_lsp:
    sequence: [tools_mpls_resignal]
  swap_to_backup_tunnel:
    sequence: [tools_mpls_switch]
  clear_ldp_session:
    sequence: [clear_ldp_session]
  rollback_to_golden:
    sequence: [admin_rollback]
  apply_qos_policy:
    sequence: [edit_config, configure_router_interface_qos, commit, quit]
  disable_offending_port:
    sequence: [edit_config, configure_router_interface_description, configure_router_interface_admin (disable), commit, quit]
```

---

## Juniper Junos

```yaml
juniper_junos:

  configure_exclusive:
    pattern: '^configure exclusive$'
  commit:
    pattern: '^commit$'
  commit_confirmed:
    pattern: '^commit confirmed (?P<minutes>\d+)$'
    captures: [minutes]
  exit_config:
    pattern: '^exit$'

  # Interface
  set_interface_disable:
    pattern: '^set interfaces (?P<interface>\S+) disable$'
    captures: [interface]
  delete_interface_disable:
    pattern: '^delete interfaces (?P<interface>\S+) disable$'
    captures: [interface]
  set_interface_description:
    pattern: '^set interfaces (?P<interface>\S+) description "(?P<description>[^"]+)"$'
    captures: [interface, description]

  # BGP
  clear_bgp_neighbor:
    pattern: '^clear bgp neighbor (?P<neighbor>\S+)(?: (?P<safi>soft))?$'
    captures: [neighbor, safi]
  set_bgp_damping:
    pattern: '^set policy-options damping (?P<list_name>\S+) half-life (?P<half_life>\d+) reuse (?P<reuse>\d+) suppress (?P<suppress>\d+) max-suppress (?P<max_suppress>\d+)$'
    captures: [list_name, half_life, reuse, suppress, max_suppress]
  set_bgp_damping_group:
    pattern: '^set protocols bgp group (?P<group>\S+) damping$'
    captures: [group]
  delete_bgp_damping:
    pattern: '^delete policy-options damping (?P<list_name>\S+)$'
    captures: [list_name]
  delete_bgp_damping_group:
    pattern: '^delete protocols bgp group (?P<group>\S+) damping$'
    captures: [group]
  clear_bgp_damping:
    pattern: '^clear bgp damping (?P<prefix>\S+)$'
    captures: [prefix]
  set_prefix_list_entry:
    pattern: '^set policy-options prefix-list (?P<list_name>\S+) (?P<prefix>\S+)$'
    captures: [list_name, prefix]
  set_prefix_list_header:
    pattern: '^set policy-options prefix-list (?P<list_name>\S+)$'
    captures: [list_name]
  set_policy_term:
    pattern: '^set policy-options policy-statement (?P<policy>\S+) term (?P<term>\S+) (?P<clause>.+)$'
    captures: [policy, term, clause]
  set_bgp_import_export:
    pattern: '^set protocols bgp group (?P<group>\S+) neighbor (?P<neighbor>\S+) (?P<direction>import|export)-policy (?P<policy>\S+)$'
    captures: [group, neighbor, direction, policy]

  # RPKI
  set_rpki_session:
    pattern: '^set routing-options validation group (?P<group>\S+) session (?P<ip>\S+) port (?P<port>\d+)$'
    captures: [group, ip, port]
  set_validation_policy:
    pattern: '^set policy-options policy-statement (?P<policy>\S+) term (?P<term>\S+) from validation-database (?P<state>valid|invalid|unknown) then (?P<action>.+)$'
    captures: [policy, term, state, action]

  # ISIS
  set_isis_interface_metric:
    pattern: '^set protocols isis interface (?P<interface>\S+) level (?P<level>1|2) metric (?P<metric>\d+)$'
    captures: [interface, level, metric]
  clear_isis_adjacency:
    pattern: '^clear isis adjacency(?: system-id (?P<system_id>\S+))?$'
    captures: [system_id]

  # OSPF
  clear_ospf_neighbor:
    pattern: '^clear ospf neighbor$'

  # MPLS
  clear_mpls_lsp:
    pattern: '^clear mpls lsp name (?P<lsp>\S+)$'
    captures: [lsp]
  set_lsp_secondary:
    pattern: '^set protocols mpls label-switched-path (?P<lsp>\S+) secondary (?P<secondary>\S+)(?: standby)?$'
    captures: [lsp, secondary]
  set_lsp_primary:
    pattern: '^set protocols mpls label-switched-path (?P<lsp>\S+) primary (?P<primary>\S+)$'
    captures: [lsp, primary]
  clear_ldp_neighbor:
    pattern: '^clear ldp neighbor (?P<peer>\S+)$'
    captures: [peer]

  # QoS
  set_class_of_service:
    pattern: '^set class-of-service interfaces (?P<interface>\S+) scheduler-map (?P<map>\S+)$'
    captures: [interface, map]
  delete_class_of_service:
    pattern: '^delete class-of-service interfaces (?P<interface>\S+) scheduler-map$'
    captures: [interface]

  # Storm control
  set_storm_control:
    pattern: '^set ethernet-switching-options storm-control interface (?P<interface>\S+) (?P<kind>broadcast|multicast|unknown-unicast) bandwidth-percentage (?P<pct>\d+)$'
    captures: [interface, kind, pct]
  delete_storm_control:
    pattern: '^delete ethernet-switching-options storm-control interface (?P<interface>\S+)$'
    captures: [interface]

  # Rollback
  load_override:
    pattern: '^load override (?P<file>\S+\.cfg)$'
    captures: [file]

# Intent verification rules
intents:
  interface_reset:
    sequence: [configure_exclusive, set_interface_disable, commit, delete_interface_disable, commit, exit_config]
  interface_shutdown:
    sequence: [configure_exclusive, set_interface_disable, commit, exit_config]
  clear_bgp_neighbor:
    sequence: [clear_bgp_neighbor]
  apply_bgp_dampening:
    sequence: [configure_exclusive, set_bgp_damping, set_bgp_damping_group, commit, exit_config]
  apply_prefix_filter:
    sequence: [configure_exclusive, "set_prefix_list_entry+", "set_policy_term+", set_bgp_import_export, commit, exit_config]
  apply_rpki_filter:
    sequence: [configure_exclusive, set_rpki_session, "set_validation_policy+", set_bgp_import_export, commit, exit_config]
  traffic_failover:
    sequence: [configure_exclusive, set_isis_interface_metric, commit, exit_config]
  clear_ospf_process:
    sequence: [clear_ospf_neighbor]
  clear_isis_neighbor:
    sequence: [clear_isis_adjacency]
  correct_isis_metric:
    sequence: [configure_exclusive, set_isis_interface_metric, commit, exit_config]
  re_signal_lsp:
    sequence: [clear_mpls_lsp]
  swap_to_backup_tunnel:
    sequence: [configure_exclusive, set_lsp_secondary, set_lsp_primary, commit, exit_config]
  clear_ldp_session:
    sequence: [clear_ldp_neighbor]
  rollback_to_golden:
    sequence: [configure_exclusive, load_override, commit_confirmed]
  apply_qos_policy:
    sequence: [configure_exclusive, set_class_of_service, commit, exit_config]
  disable_offending_port:
    sequence: [configure_exclusive, set_interface_disable, set_interface_description, commit, exit_config]
  enable_storm_control:
    sequence: [configure_exclusive, "set_storm_control{3}", commit, exit_config]
```

---

## Huawei VRP

```yaml
huawei_vrp:

  system_view:
    pattern: '^system-view$'
  quit:
    pattern: '^quit$'

  # Interface
  enter_interface:
    pattern: '^interface (?P<interface>\S+)$'
    captures: [interface]
    context_set: interface_block
  interface_shutdown:
    pattern: '^shutdown$'
    context: interface_block
  interface_undo_shutdown:
    pattern: '^undo shutdown$'
    context: interface_block
  interface_description:
    pattern: '^description (?P<description>.+)$'
    context: interface_block
    captures: [description]

  # BGP
  enter_bgp:
    pattern: '^bgp (?P<local_as>\d+)$'
    captures: [local_as]
    context_set: bgp_block
  bgp_reset:
    pattern: '^reset bgp (?P<neighbor>\S+)(?: (?P<safi>soft inbound|soft outbound))?$'
    captures: [neighbor, safi]
  bgp_dampening:
    pattern: '^dampening (?P<half_life>\d+) (?P<reuse>\d+) (?P<suppress>\d+) (?P<max_suppress>\d+)$'
    context: bgp_block
    captures: [half_life, reuse, suppress, max_suppress]
  bgp_undo_dampening:
    pattern: '^undo dampening$'
    context: bgp_block
  reset_bgp_dampening:
    pattern: '^reset bgp dampening (?P<prefix>\S+)$'
    captures: [prefix]
  ip_prefix:
    pattern: '^ip ip-prefix (?P<list_name>\S+) index (?P<idx>\d+) (?P<action>permit|deny) (?P<prefix>\S+)$'
    captures: [list_name, idx, action, prefix]
  bgp_peer_prefix_list:
    pattern: '^peer (?P<neighbor>\S+) ip-prefix (?P<list_name>\S+) (?P<direction>import|export)$'
    context: bgp_block
    captures: [neighbor, list_name, direction]

  # OSPF
  reset_ospf:
    pattern: '^reset ospf (?P<process_id>\d+) process$'
    captures: [process_id]

  # ISIS
  reset_isis:
    pattern: '^reset isis peer (?P<system_id>\S+)$'
    captures: [system_id]
  isis_cost:
    pattern: '^isis cost (?P<metric>\d+)(?: level-(?P<level>1|2))?$'
    context: interface_block
    captures: [metric, level]

  # LDP
  reset_ldp:
    pattern: '^reset mpls ldp peer (?P<peer>\S+)$'
    captures: [peer]

  # QoS
  qos_apply_policy:
    pattern: '^qos (?P<direction>inbound|outbound) apply policy (?P<policy_name>\S+)$'
    context: interface_block
    captures: [direction, policy_name]
  qos_undo_policy:
    pattern: '^undo qos (?P<direction>inbound|outbound) apply policy$'
    context: interface_block
    captures: [direction]

  # Storm control
  storm_control:
    pattern: '^storm-control (?P<kind>broadcast|multicast|unicast) percent (?P<pct>\d+)$'
    context: interface_block
    captures: [kind, pct]
  undo_storm_control:
    pattern: '^undo storm-control (?P<kind>broadcast|multicast|unicast)$'
    context: interface_block
    captures: [kind]

  # Rollback
  rollback_to_file:
    pattern: '^rollback configuration to file (?P<file>\S+\.cfg)$'
    captures: [file]

# Intent verification rules
intents:
  interface_reset:
    sequence: [system_view, enter_interface, interface_shutdown, interface_undo_shutdown, quit, quit]
  interface_shutdown:
    sequence: [system_view, enter_interface, interface_shutdown, quit, quit]
  clear_bgp_neighbor:
    sequence: [bgp_reset]
  apply_bgp_dampening:
    sequence: [system_view, enter_bgp, bgp_dampening, quit, quit]
  unsuppress_bgp_prefix:
    sequence: [reset_bgp_dampening]
  apply_prefix_filter:
    sequence: [system_view, "ip_prefix+", enter_bgp, bgp_peer_prefix_list, quit, quit]
  traffic_failover:
    sequence: [system_view, enter_interface, isis_cost, quit, quit]
  clear_ospf_process:
    sequence: [reset_ospf]
  clear_isis_neighbor:
    sequence: [reset_isis]
  correct_isis_metric:
    sequence: [system_view, enter_interface, isis_cost, quit, quit]
  clear_ldp_session:
    sequence: [reset_ldp]
  rollback_to_golden:
    sequence: [system_view, rollback_to_file]
  apply_qos_policy:
    sequence: [system_view, enter_interface, qos_apply_policy, quit, quit]
  disable_offending_port:
    sequence: [system_view, enter_interface, interface_description, interface_shutdown, quit, quit]
  enable_storm_control:
    sequence: [system_view, enter_interface, "storm_control{3}", quit, quit]
```

---

## Ericsson

```yaml
ericsson:

  config_terminal:
    pattern: '^config terminal$'
  commit:
    pattern: '^commit$'

  # AMF overload control
  amf_overload_enable:
    pattern: '^amf overload-control enable target-reduction (?P<pct>\d+)$'
    captures: [pct]
  amf_overload_disable:
    pattern: '^amf overload-control disable$'

# Intent verification rules
intents:
  enable_amf_overload_control:
    sequence: [config_terminal, amf_overload_enable, commit]
    require_capture: "amf_overload_enable.pct == params.target_load_reduction_pct"
  clear_amf_overload_control:
    sequence: [config_terminal, amf_overload_disable, commit]
```

---

## Grammar load + validation

At grader startup:

1. Load each `src/sim/grader/grammars/<vendor>.yaml`
2. Compile each `pattern` to a regex object; fail load on syntax error
3. Validate context references — every `context:` must refer to an established `context_set:`
4. Cross-check `intents` block against `intent_catalogue.yaml` — every intent declared applicable to this vendor must have a verification rule

Failure → sim refuses to start. Operator sees explicit error per failure.

---

## Grammar testing

Per vendor in `tests/sim/test_grammars.py`:

1. Round-trip: for each intent template in `vendor_templates_full.md`, render with sample params, feed through grader, expect VALID
2. Negative: hand-craft malformed commands (typo, missing keyword, wrong order), feed through grader, expect INVALID with structured reason
3. Coverage: every grammar rule referenced by at least one intent verification rule

Failure: CI build red. New vendor/intent must add tests before merge.
