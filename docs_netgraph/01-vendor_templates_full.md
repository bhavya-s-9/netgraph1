# Vendor CLI Templates — Full Enumeration

Every intent × vendor combination that NAPI must render. Total ~95 valid combinations (some intents are not applicable to every vendor — see `intent_catalogue.md` for the vendor list per intent).

Templates use Jinja2 substitution: `{{ device }}`, `{{ interface }}`, etc. The render step substitutes from `plan.params`; commands are then sent verbatim to the sim grader (or real driver in production).

Loaded at runtime from `src/napi/templates/<vendor>.yaml`.

---

## Cisco IOS-XE

### `interface_reset`

```yaml
- configure terminal
- interface {{ interface }}
- shutdown
- no shutdown
- end
```

### `interface_shutdown`

```yaml
- configure terminal
- interface {{ interface }}
- shutdown
- end
```

### `interface_unshutdown`

```yaml
- configure terminal
- interface {{ interface }}
- no shutdown
- end
```

### `clear_bgp_neighbor`

```yaml
- clear ip bgp {{ neighbor_ip }} {{ "soft" if soft else "hard" }}
```

For `address_family == "ipv6_unicast"`:
```yaml
- clear bgp ipv6 unicast {{ neighbor_ip }} soft
```

For `address_family == "vpnv4"`:
```yaml
- clear bgp vpnv4 unicast all {{ neighbor_ip }} soft
```

### `apply_bgp_dampening`

```yaml
- configure terminal
- router bgp {{ local_as }}
- bgp dampening {{ half_life_min }} {{ reuse_threshold }} {{ suppress_threshold }} {{ max_suppress_min }}
- end
```

Note: Cisco uses minutes for half_life and max_suppress; params converted from seconds at render.

### `unsuppress_bgp_prefix`

```yaml
- clear ip bgp dampening {{ prefix_network }} {{ prefix_mask }}
```

### `apply_prefix_filter`

```yaml
- configure terminal
- ip prefix-list {{ list_name }} seq 5 {{ action }} {{ prefix_list[0] }}
{% for i, p in enumerate(prefix_list[1:], start=10) %}
- ip prefix-list {{ list_name }} seq {{ i*5 }} {{ action }} {{ p }}
{% endfor %}
- router bgp {{ local_as }}
- neighbor {{ neighbor_ip }} prefix-list {{ list_name }} {{ direction }}
- end
```

### `apply_rpki_filter`

```yaml
- configure terminal
- router bgp {{ local_as }}
- bgp rpki server tcp {{ rpki_cache_ip }} port {{ rpki_cache_port }} refresh 600
- neighbor {{ neighbor_ip }} announce rpki state
- bgp bestpath prefix-validate {{ "disallow-invalid" if invalid_action == "drop" else "allow-invalid" }}
- end
```

### `traffic_failover`

```yaml
- configure terminal
- interface {{ interface }}
- isis metric {{ new_metric }} level-2
- end
```

### `clear_ospf_process`

```yaml
- clear ip ospf {{ process_id }} process
```

### `clear_ldp_session`

```yaml
- clear mpls ldp neighbor {{ peer_router_id }}
```

### `rollback_to_golden`

```yaml
- configure replace flash:{{ snapshot_id }}.cfg force
- write memory
```

### `apply_qos_policy`

```yaml
- configure terminal
- interface {{ interface }}
- service-policy {{ direction }} {{ policy_name }}
- end
```

### `disable_offending_port`

```yaml
- configure terminal
- interface {{ interface }}
- shutdown
- description AUTO-DISABLED-{{ reason }}-{{ timestamp_iso }}
- end
```

### `enable_storm_control`

```yaml
- configure terminal
- interface {{ interface }}
- storm-control broadcast level {{ broadcast_pct }}
- storm-control multicast level {{ multicast_pct }}
- storm-control unicast level {{ unicast_pct }}
- end
```

### Not applicable to Cisco IOS-XE

- `clear_isis_neighbor` (no native command; use `clear clns neighbors`, scope-broad — operator must use ISIS-capable platform)
- `correct_isis_metric` (no per-interface command)
- `re_signal_lsp` (no MPLS-TE on IOS-XE base)
- `swap_to_backup_tunnel` (same)
- `enable_amf_overload_control` (5G only)

---

## Cisco IOS-XR

### `interface_reset`

```yaml
- configure
- interface {{ interface }}
- shutdown
- commit
- no shutdown
- commit
- exit
- exit
```

### `interface_shutdown`

```yaml
- configure
- interface {{ interface }}
- shutdown
- commit
- exit
- exit
```

### `interface_unshutdown`

```yaml
- configure
- interface {{ interface }}
- no shutdown
- commit
- exit
- exit
```

### `clear_bgp_neighbor`

```yaml
- clear bgp {{ address_family }} {{ neighbor_ip }} {{ "soft" if soft else "" }}
```

### `apply_bgp_dampening`

```yaml
- configure
- router bgp {{ local_as }}
- bgp dampening {{ half_life_min }} {{ reuse_threshold }} {{ suppress_threshold }} {{ max_suppress_min }}
- commit
- exit
- exit
```

### `unsuppress_bgp_prefix`

```yaml
- clear bgp {{ address_family }} dampening {{ prefix_network }}/{{ prefix_prefix_len }}
```

### `apply_prefix_filter`

```yaml
- configure
- prefix-set {{ list_name }}
{% for p in prefix_list %}
- {{ p }}{% if not loop.last %},{% endif %}
{% endfor %}
- end-set
- route-policy {{ list_name }}-RP
- if destination in {{ list_name }} then {{ action }} endif
- end-policy
- router bgp {{ local_as }}
- neighbor {{ neighbor_ip }}
- address-family {{ address_family }}
- route-policy {{ list_name }}-RP {{ direction }}
- commit
- exit
- exit
- exit
- exit
```

### `apply_rpki_filter`

```yaml
- configure
- router bgp {{ local_as }}
- rpki server {{ rpki_cache_ip }}
- transport tcp port {{ rpki_cache_port }}
- exit
- bgp bestpath origin-as use validity
- neighbor {{ neighbor_ip }}
- address-family {{ address_family }}
- send-community-ebgp
- {{ "rpki-extended-community drop-invalid" if invalid_action == "drop" else "rpki-extended-community deprefer-invalid" }}
- commit
- exit
- exit
- exit
- exit
```

### `traffic_failover`

```yaml
- configure
- router isis {{ isis_process }}
- interface {{ interface }}
- address-family ipv4 unicast
- metric {{ new_metric }}
- commit
- exit
- exit
- exit
- exit
```

### `clear_ospf_process`

```yaml
- clear ospf process {{ process_id }}
```

### `clear_isis_neighbor`

```yaml
- clear isis {{ isis_process }} neighbor {{ system_id }}
```

### `correct_isis_metric`

```yaml
- configure
- router isis {{ isis_process }}
- interface {{ interface }}
- address-family ipv4 unicast
- metric {{ metric }} level {{ level }}
- commit
- exit
- exit
- exit
- exit
```

### `re_signal_lsp`

```yaml
- mpls traffic-eng tunnels reoptimize tunnel-te {{ lsp_name }}
```

### `swap_to_backup_tunnel`

```yaml
- configure
- mpls traffic-eng
- interface {{ tunnel_interface }}
- backup-path tunnel-te {{ backup_tunnel_name }}
- forward-class {{ forward_class }}
- commit
- exit
- exit
- exit
```

### `clear_ldp_session`

```yaml
- clear mpls ldp neighbor {{ peer_router_id }}
```

### `rollback_to_golden`

```yaml
- configure
- load configuration {{ snapshot_id }}.cfg
- commit replace
```

### `apply_qos_policy`

```yaml
- configure
- interface {{ interface }}
- service-policy {{ direction }} {{ policy_name }}
- commit
- exit
- exit
```

### Not applicable to Cisco IOS-XR

- `disable_offending_port` (overlap with interface_shutdown — use that)
- `enable_storm_control` (deprecated on XR routing platforms)
- `enable_amf_overload_control`

---

## Nokia SR-OS (MD-CLI)

All `/configure router ...` and `/clear router ...` paths target the global routing instance `"Base"`. For VPRN/VRF targets the renderer substitutes `/configure service vprn "<vprn-name>" ...` instead — handled by a separate template variant keyed on the device's routing-context attribute in Twin.

### `interface_reset`

```yaml
- edit-config exclusive
- /configure router "Base" interface "{{ interface }}" admin-state disable
- commit
- /configure router "Base" interface "{{ interface }}" admin-state enable
- commit
- quit
```

### `interface_shutdown`

```yaml
- edit-config exclusive
- /configure router "Base" interface "{{ interface }}" admin-state disable
- commit
- quit
```

### `interface_unshutdown`

```yaml
- edit-config exclusive
- /configure router "Base" interface "{{ interface }}" admin-state enable
- commit
- quit
```

### `clear_bgp_neighbor`

```yaml
- /clear router bgp neighbor {{ neighbor_ip }} {{ "soft" if soft else "" }} family {{ address_family }}
```

### `apply_bgp_dampening`

```yaml
- edit-config exclusive
- /configure router "Base" bgp damping half-life {{ half_life_min }} reuse {{ reuse_threshold }} suppress {{ suppress_threshold }} max-suppress {{ max_suppress_min }}
- commit
- quit
```

### `unsuppress_bgp_prefix`

```yaml
- /clear router bgp dampening prefix {{ prefix }}
```

### `apply_prefix_filter`

```yaml
- edit-config exclusive
- /configure filter match-list ip-prefix-list "{{ list_name }}" apply-path bgp-peer-prefix
{% for p in prefix_list %}
- /configure filter match-list ip-prefix-list "{{ list_name }}" prefix {{ p }}
{% endfor %}
- /configure router "Base" bgp neighbor {{ neighbor_ip }} family {{ address_family }} prefix-list "{{ list_name }}" {{ direction }} action {{ action }}
- commit
- quit
```

### `apply_rpki_filter`

```yaml
- edit-config exclusive
- /configure router "Base" rpki session {{ rpki_cache_ip }} port {{ rpki_cache_port }}
- /configure router "Base" bgp neighbor {{ neighbor_ip }} family {{ address_family }} origin-validation {{ "reject-invalid" if invalid_action == "drop" else "deprefer-invalid" }}
- commit
- quit
```

### `traffic_failover`

```yaml
- edit-config exclusive
- /configure router "Base" isis interface "{{ interface }}" level-2 metric {{ new_metric }}
- commit
- quit
```

### `clear_ospf_process`

```yaml
- /clear router ospf instance {{ process_id }} process
```

### `clear_isis_neighbor`

```yaml
- /clear router isis instance {{ isis_instance }} adjacency system-id "{{ system_id }}"
```

### `correct_isis_metric`

```yaml
- edit-config exclusive
- /configure router "Base" isis interface "{{ interface }}" level-{{ level }} metric {{ metric }}
- commit
- quit
```

### `re_signal_lsp`

```yaml
- /tools perform router mpls resignal lsp "{{ lsp_name }}"
```

### `swap_to_backup_tunnel`

```yaml
- /tools perform router mpls switch-path lsp "{{ lsp_name }}" path "{{ backup_path_name }}"
```

### `clear_ldp_session`

```yaml
- /clear router ldp session {{ peer_router_id }}
```

### `rollback_to_golden`

```yaml
- /admin rollback revert {{ snapshot_id }}
```

### `apply_qos_policy`

```yaml
- edit-config exclusive
- /configure router "Base" interface "{{ interface }}" qos {{ direction }}-policy-id "{{ policy_name }}"
- commit
- quit
```

### `disable_offending_port`

```yaml
- edit-config exclusive
- /configure router "Base" interface "{{ interface }}" description "AUTO-DISABLED-{{ reason }}-{{ timestamp_iso }}"
- /configure router "Base" interface "{{ interface }}" admin-state disable
- commit
- quit
```

### Not applicable to Nokia SR-OS

- `enable_storm_control` (storm-control is L2 platform-specific; SR-OS is L3 focused — covered via QoS policy)
- `enable_amf_overload_control`

---

## Juniper Junos

### `interface_reset`

```yaml
- configure exclusive
- set interfaces {{ interface }} disable
- commit
- delete interfaces {{ interface }} disable
- commit
- exit
```

### `interface_shutdown`

```yaml
- configure exclusive
- set interfaces {{ interface }} disable
- commit
- exit
```

### `interface_unshutdown`

```yaml
- configure exclusive
- delete interfaces {{ interface }} disable
- commit
- exit
```

### `clear_bgp_neighbor`

```yaml
- clear bgp neighbor {{ neighbor_ip }} {{ "soft" if soft else "" }}
```

### `apply_bgp_dampening`

```yaml
- configure exclusive
- set policy-options damping {{ list_name }} half-life {{ half_life_min }} reuse {{ reuse_threshold }} suppress {{ suppress_threshold }} max-suppress {{ max_suppress_min }}
- set protocols bgp group {{ group_name }} damping
- commit
- exit
```

### `unsuppress_bgp_prefix`

```yaml
- clear bgp damping {{ prefix }}
```

### `apply_prefix_filter`

```yaml
- configure exclusive
- set policy-options prefix-list {{ list_name }}
{% for p in prefix_list %}
- set policy-options prefix-list {{ list_name }} {{ p }}
{% endfor %}
- set policy-options policy-statement {{ list_name }}-policy term 1 from prefix-list {{ list_name }}
- set policy-options policy-statement {{ list_name }}-policy term 1 then {{ action }}
- set protocols bgp group {{ group_name }} neighbor {{ neighbor_ip }} {{ direction }}-policy {{ list_name }}-policy
- commit
- exit
```

### `apply_rpki_filter`

```yaml
- configure exclusive
- set routing-options validation group {{ rpki_group }} session {{ rpki_cache_ip }} port {{ rpki_cache_port }}
- set policy-options policy-statement validate-rpki term valid from validation-database valid then accept
- set policy-options policy-statement validate-rpki term invalid from validation-database invalid then {{ "reject" if invalid_action == "drop" else "local-preference 50 then accept" }}
- set protocols bgp group {{ group_name }} neighbor {{ neighbor_ip }} import validate-rpki
- commit
- exit
```

### `traffic_failover`

```yaml
- configure exclusive
- set protocols isis interface {{ interface }} level 2 metric {{ new_metric }}
- commit
- exit
```

### `clear_ospf_process`

```yaml
- clear ospf neighbor
```

(Junos OSPF doesn't have multiple processes by default; clears all OSPF.)

### `clear_isis_neighbor`

```yaml
- clear isis adjacency system-id {{ system_id }}
```

### `correct_isis_metric`

```yaml
- configure exclusive
- set protocols isis interface {{ interface }} level {{ level }} metric {{ metric }}
- commit
- exit
```

### `re_signal_lsp`

```yaml
- clear mpls lsp name {{ lsp_name }}
```

### `swap_to_backup_tunnel`

```yaml
- configure exclusive
- set protocols mpls label-switched-path {{ lsp_name }} secondary {{ backup_path_name }} standby
- set protocols mpls label-switched-path {{ lsp_name }} primary {{ backup_path_name }}
- commit
- exit
```

### `clear_ldp_session`

```yaml
- clear ldp neighbor {{ peer_router_id }}
```

### `rollback_to_golden`

```yaml
- configure exclusive
- load override {{ snapshot_id }}.cfg
- commit confirmed 5
```

(Auto-rollback at 5 minutes if not confirmed.)

### `apply_qos_policy`

```yaml
- configure exclusive
- set class-of-service interfaces {{ interface }} scheduler-map {{ policy_name }}
- commit
- exit
```

### `disable_offending_port`

```yaml
- configure exclusive
- set interfaces {{ interface }} disable
- set interfaces {{ interface }} description "AUTO-DISABLED-{{ reason }}-{{ timestamp_iso }}"
- commit
- exit
```

### `enable_storm_control`

```yaml
- configure exclusive
- set ethernet-switching-options storm-control interface {{ interface }} broadcast bandwidth-percentage {{ broadcast_pct }}
- set ethernet-switching-options storm-control interface {{ interface }} multicast bandwidth-percentage {{ multicast_pct }}
- set ethernet-switching-options storm-control interface {{ interface }} unknown-unicast bandwidth-percentage {{ unicast_pct }}
- commit
- exit
```

### Not applicable to Juniper Junos

- `enable_amf_overload_control`

---

## Huawei VRP

### `interface_reset`

```yaml
- system-view
- interface {{ interface }}
- shutdown
- undo shutdown
- quit
- quit
```

### `interface_shutdown`

```yaml
- system-view
- interface {{ interface }}
- shutdown
- quit
- quit
```

### `interface_unshutdown`

```yaml
- system-view
- interface {{ interface }}
- undo shutdown
- quit
- quit
```

### `clear_bgp_neighbor`

```yaml
- reset bgp {{ neighbor_ip }} {{ "soft inbound" if soft else "" }}
```

### `apply_bgp_dampening`

```yaml
- system-view
- bgp {{ local_as }}
- dampening {{ half_life_min }} {{ reuse_threshold }} {{ suppress_threshold }} {{ max_suppress_min }}
- quit
- quit
```

### `unsuppress_bgp_prefix`

```yaml
- reset bgp dampening {{ prefix }}
```

### `apply_prefix_filter`

```yaml
- system-view
{% for i, p in enumerate(prefix_list, start=10) %}
- ip ip-prefix {{ list_name }} index {{ i }} {{ action }} {{ p }}
{% endfor %}
- bgp {{ local_as }}
- peer {{ neighbor_ip }} ip-prefix {{ list_name }} {{ direction }}
- quit
- quit
```

### `traffic_failover`

```yaml
- system-view
- interface {{ interface }}
- isis cost {{ new_metric }} level-2
- quit
- quit
```

### `clear_ospf_process`

```yaml
- reset ospf {{ process_id }} process
```

### `clear_isis_neighbor`

```yaml
- reset isis peer {{ system_id }}
```

### `correct_isis_metric`

```yaml
- system-view
- interface {{ interface }}
- isis cost {{ metric }} level-{{ level }}
- quit
- quit
```

### `clear_ldp_session`

```yaml
- reset mpls ldp peer {{ peer_router_id }}
```

### `rollback_to_golden`

```yaml
- system-view
- rollback configuration to file {{ snapshot_id }}.cfg
```

### `apply_qos_policy`

```yaml
- system-view
- interface {{ interface }}
- qos {{ direction }} apply policy {{ policy_name }}
- quit
- quit
```

### `disable_offending_port`

```yaml
- system-view
- interface {{ interface }}
- description AUTO-DISABLED-{{ reason }}-{{ timestamp_iso }}
- shutdown
- quit
- quit
```

### `enable_storm_control`

```yaml
- system-view
- interface {{ interface }}
- storm-control broadcast percent {{ broadcast_pct }}
- storm-control multicast percent {{ multicast_pct }}
- storm-control unicast percent {{ unicast_pct }}
- quit
- quit
```

### Not applicable to Huawei VRP

- `apply_rpki_filter` (limited in VRP; out of scope for v1)
- `re_signal_lsp` (limited MPLS-TE coverage in our scope)
- `swap_to_backup_tunnel`
- `enable_amf_overload_control`

---

## Ericsson (5G NFs)

Only one intent applies: `enable_amf_overload_control`. Configuration is via Ericsson 5GC CLI / NETCONF.

### `enable_amf_overload_control`

```yaml
- config terminal
- amf overload-control enable target-reduction {{ target_load_reduction_pct }}
- commit
```

To clear:

```yaml
- config terminal
- amf overload-control disable
- commit
```

### Reversal (`clear_amf_overload_control`)

```yaml
- config terminal
- amf overload-control disable
- commit
```

### Not applicable to Ericsson

- All non-5G intents

---

## Reversal templates

Reversal intents (`interface_unshutdown`, `remove_bgp_dampening`, `restore_igp_metric`, etc.) get their own template entries per vendor following the same pattern. Listed under their forward intent's vendor block.

### `restore_igp_metric` (reversal of `traffic_failover`)

Same template as `correct_isis_metric` with the original metric from snapshot. Renderer pulls original_metric from `napi_snapshots`.

### `restore_isis_metric` (reversal of `correct_isis_metric`)

Same as above.

### `remove_bgp_dampening`

Cisco IOS-XE:
```yaml
- configure terminal
- router bgp {{ local_as }}
- no bgp dampening
- end
```

Cisco IOS-XR:
```yaml
- configure
- router bgp {{ local_as }}
- no bgp dampening
- commit
- exit
- exit
```

Nokia SR-OS:
```yaml
- edit-config exclusive
- /configure router "Base" bgp damping admin-state disable
- commit
- quit
```

Juniper Junos:
```yaml
- configure exclusive
- delete policy-options damping {{ list_name }}
- delete protocols bgp group {{ group_name }} damping
- commit
- exit
```

Huawei VRP:
```yaml
- system-view
- bgp {{ local_as }}
- undo dampening
- quit
- quit
```

### `remove_prefix_filter`

Per-vendor: `no` / `delete` / `undo` form of the corresponding filter command.

### `disable_rpki_filter`

Per-vendor: `no` / `delete` / `undo` form of the corresponding RPKI command.

### `detach_qos_policy`

Per-vendor: `no service-policy` / `delete class-of-service` / `undo qos apply` form.

### `restore_primary_tunnel` (reversal of `swap_to_backup_tunnel`)

Per-vendor: revert primary path reference to original.

### `disable_storm_control`

Per-vendor: `no storm-control` / `delete storm-control` / `undo storm-control`.

### `clear_amf_overload_control`

(See Ericsson block above.)

---

## Validation gate at template load

For every (vendor, intent) declared in `intent_catalogue.yaml`:

1. The vendor file must contain an entry for that intent
2. Substitution variables in template must match `params` declared in intent catalogue
3. Rendered output (with stub values) must match grader grammar in `vendor_grammars_full.md`
4. Test fixture: `tests/napi/test_templates.py` parametrized over every (vendor, intent) pair

Missing template → NAPI refuses to start.

---

## Adding a vendor

To add a new vendor (e.g. Ericsson router, Arista EOS):

1. Add OS versions, CLI shell, syslog regex to `01-vendor_specs.md`
2. Add `src/napi/templates/<vendor>.yaml` with all applicable intents
3. Add `src/sim/grader/grammars/<vendor>.yaml` with grammar
4. Update `intent_catalogue.yaml` to include vendor in `vendors` lists
5. Add to counter matrix in `01-counter_matrix.md`
6. Add SNMP OID table entries in `02-fault_catalogue_spec.md`
7. ADR documenting why this vendor matters
