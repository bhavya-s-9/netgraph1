# Scenarios — seed catalogue

YAML files loaded by `src/sim/scenarios/runner.py` (Iter 9 backend addition).
Spec: [docs_netgraph/02-scenarios_catalogue.md](../../docs_netgraph/02-scenarios_catalogue.md).

All `fault_id` values must exist in the fault catalogue
([docs_netgraph/02-fault_catalogue_seed.md](../../docs_netgraph/02-fault_catalogue_seed.md)).
All selectors are role/site/region/scope-based — never hardcoded hostnames.

| id | scope | steps | category |
|---|---|---|---|
| `fiber_cut_single` | device | 1 | Optical |
| `fiber_cut_then_bgp_flap` | device | 2 | L3 cascade |
| `bgp_flap_then_dampening` | device | 2 | L3 soft recovery |
| `weather_takes_site` | site | 3 | Optical + 5G |
| `amf_overload_with_n3_drops` | region | 2 | 5G core |
| `mac_flap_storm_l2` | site | 2 | L2 |
| `mpls_tunnel_loss_with_backup_swap` | region | 2 | MPLS |
| `regional_isp_outage_simulated` | region | 4 | L3 BGP |
