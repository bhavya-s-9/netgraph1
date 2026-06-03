# Scenarios Catalogue

A **scenario** is a named, ordered sequence of fault injections with offsets.
A **fault** is a single primitive emission (per [02-fault_catalogue_spec.md](02-fault_catalogue_spec.md)).
Scenarios reproduce real-world cascades — e.g. fiber cut now, BGP flap thirty seconds later, optical loss two minutes later — for demos, soak tests, and verdict-oracle ground truth.

This doc is the **source of truth** for what scenarios exist, how they are stored, and how the runner picks targets without hardcoding hostnames.

References:
- Faults: [02-fault_catalogue_seed.md](02-fault_catalogue_seed.md)
- Sites: [01-sites_full_list.md](01-sites_full_list.md)
- UI surface: [08-design_plan.md § Sim Console](08-design_plan.md)

---

## Why scenarios are not "chains of hostnames"

Hardcoding `FRA-P-01` inside a scenario binds it to the current seed. Re-roll the topology and the scenario breaks. The catalogue uses **selectors** instead — at run time the runner resolves the selector against the live device registry and picks a matching target. The same scenario runs identically against any seed, any region.

---

## Scope levels

Every scenario declares its **scope**. The scope constrains which selectors are legal in its steps.

| Scope | Meaning | Valid step selectors |
|---|---|---|
| `device` | Single-device incident. All steps target the same device. | `by_self` only |
| `site` | All steps confined to one site (city). | `by_role_in_site`, `by_random_in_site`, `by_self` |
| `city` | Multi-site within a city (rare in this topology — sites are city-level). Equivalent to `site` today; reserved for future multi-DC-per-city expansion. | same as `site` |
| `region` | Multi-site within a region (e.g. `EU`, `APAC`). | `by_role_in_region`, `by_random_in_region`, `by_self` |
| `global` | Any device. | all selectors above + `by_role_global`, `by_random_global` |

The runner records the **resolved-context** at scenario start: scope value, selected scope instance (e.g. `site=FRA`), and per-step resolved hostnames — written to the audit chain so the run is reproducible after the fact.

---

## Selector vocabulary

Each step picks its target via one of these selectors. Selectors evaluate **at scenario start** against the live registry; resolution is deterministic given a seed.

| Selector | Spec | Notes |
|---|---|---|
| `by_self` | `{kind: by_self}` | Use the device chosen at scenario start. Required for `device`-scope scenarios. |
| `by_hostname` | `{kind: by_hostname, hostname: "FRA-P-01"}` | **Discouraged.** Allowed only in user-saved one-off scenarios; never in shipped catalogue. |
| `by_role_in_site` | `{kind: by_role_in_site, role: "P"}` | Any device with role `P` in the scope's resolved site. |
| `by_random_in_site` | `{kind: by_random_in_site, role?: "P"}` | Random pick; deterministic under the runner's seed. |
| `by_role_in_region` | `{kind: by_role_in_region, role: "PE", region: "EU"}` | Region overrides scope if scope is `global`. |
| `by_random_in_region` | `{kind: by_random_in_region, region: "EU", role?: "PE"}` | |
| `by_role_global` | `{kind: by_role_global, role: "RR"}` | Any device with that role anywhere. |
| `by_random_global` | `{kind: by_random_global, role?: "P"}` | |
| `by_neighbour` | `{kind: by_neighbour, of_step: 0, hops: 1}` | Pick a directly-connected neighbour of the device resolved in an earlier step. Enables cascade-style scenarios across adjacent devices. |
| `by_link_endpoint` | `{kind: by_link_endpoint, of_step: 0, end: "other"}` | The far end of the link involved in an earlier step. |

Role vocabulary matches [01-network_plan.md § Device roles](01-network_plan.md): `P`, `PE`, `RR`, `CE`, `AMF`, `SMF`, `UPF`, `NRF`, `AUSF`, `gNB`, `core_router`, `edge_router`.

If a selector matches zero devices the scenario aborts with `selector_unresolved` and writes the failure to the audit chain. No partial runs.

---

## Step shape

```yaml
- offset_seconds: 0          # delay from scenario start
  fault_id: fiber_cut        # must exist in fault catalogue
  selector: {kind: by_self}  # how to pick target
  interface_selector:        # optional; defaults to fault's primary interface rule
    kind: by_link_endpoint
    of_step: 0
  duration_seconds: null     # null = until cleared; integer = auto-clear after N seconds
```

Steps run in declared order. Each step waits `offset_seconds` from scenario start (not from prior step). Negative offsets are rejected.

---

## Scenario file format

One YAML file per scenario under `data/scenarios/`. Loaded at sim startup by `src/sim/scenarios/runner.py` (new in Iter 1.x — see "Impact" below).

```yaml
id: fiber_cut_then_bgp_flap
name: Fiber cut → BGP flap (tier-1 cascade)
scope: device
description: |
  Classic two-step cascade: optical loss on a P-router, followed thirty
  seconds later by a BGP session collapse on the same router as the IGP
  re-converges and an upstream peer withdraws.
tags: [demo, l3, cascade]
default_target:
  selector: {kind: by_random_global, role: P}
steps:
  - offset_seconds: 0
    fault_id: fiber_cut
    selector: {kind: by_self}
    interface_selector: {kind: by_link_endpoint, of_step: 0}
    duration_seconds: null
  - offset_seconds: 30
    fault_id: bgp_session_down
    selector: {kind: by_self}
    duration_seconds: null
```

For `site`-scope:

```yaml
id: weather_takes_milan
name: Weather event — Milan site degradation
scope: site
description: |
  Storm cascade. Optical loss on two access links, followed by AMF overload
  as traffic redistributes onto the surviving uplink.
default_target:
  selector: {kind: by_random_global, role: P}   # picks the site via the P-router's site_id
steps:
  - offset_seconds: 0
    fault_id: optical_los
    selector: {kind: by_random_in_site, role: P}
    duration_seconds: 300
  - offset_seconds: 45
    fault_id: optical_los
    selector: {kind: by_random_in_site, role: PE}
    duration_seconds: 300
  - offset_seconds: 120
    fault_id: amf_overload
    selector: {kind: by_role_in_region, role: AMF, region: EU}
    duration_seconds: 600
```

The runner picks the **scope target** first (via `default_target`); its site/region propagates to step selectors that need a scope.

---

## Seed catalogue (v1)

Eight reference scenarios shipped under `data/scenarios/`. Each maps to a real-world incident shape we want the agents to recognise.

| id | scope | length | summary |
|---|---|---|---|
| `fiber_cut_single` | device | 1 step | Single fiber cut, no cascade |
| `fiber_cut_then_bgp_flap` | device | 2 steps | Classic L3 cascade |
| `bgp_session_down_then_dampening` | device | 2 steps | Operator-style soft recovery cascade |
| `weather_takes_site` | site | 3 steps | Multi-link optical loss in one site |
| `amf_overload_with_n3_drops` | region | 2 steps | 5G core — AMF saturation + UPF drops |
| `mac_flap_storm_l2` | site | 2 steps | L2 spanning-tree cascade |
| `mpls_tunnel_loss_with_backup_swap` | region | 2 steps | MPLS-TE failover demo |
| `regional_isp_outage_simulated` | region | 4 steps | Multi-PE BGP holddown across one region |

Detailed YAML for each ships in `data/scenarios/<id>.yaml`. The `id` is stable forever once published — references in tests and the verdict oracle pin to it.

---

## Runner semantics

`POST /sim/scenarios/{id}/run` (new endpoint):
1. Load the scenario YAML by id; 404 on miss.
2. Resolve `default_target` against the live registry; bind to `$self`.
3. For each step in declared order:
   a. Wait until `offset_seconds` elapsed from scenario start.
   b. Resolve step selector against the registry. Abort + audit-write on unresolved.
   c. Invoke the existing single-fault inject path with the resolved target.
4. Return the run record: scenario id, start ts, per-step `(resolved_hostname, fault_instance_id, ok|error)`.

`GET /sim/scenarios` lists `id + name + scope + step_count + description`.

`GET /sim/scenarios/active` returns the in-flight run record(s) — only one scenario active at a time per process.

---

## UI surface

[08-design_plan.md § Sim Console › 2. Fault Injection tab](08-design_plan.md) "Bulk Scenario button" now sources its picker from `GET /sim/scenarios`. The picker shows id, name, scope, step count, description; clicking Run triggers `POST /sim/scenarios/{id}/run` and the UI watches the run via the existing internal-truth WS stream (each step injection appears as a `fault.injected` event).

The Reset tab's "Replay scenario" uses the same picker.

The Sim Console **never hardcodes** scenario ids or hostnames in the client bundle; everything is data-driven from the API.

---

## Impact on Iter 1 / 2 / 3

| Iteration | Impact | What changes |
|---|---|---|
| **Iter 1 — Simulator Foundation** | New runner module | `src/sim/scenarios/runner.py` (loader + selector resolver + step scheduler). Reuses existing `ScenarioEngine.inject` for each step. New REST endpoints under `src/sim/routes/scenarios.py`. Seed catalogue lands under `data/scenarios/`. |
| **Iter 2 — Fault Catalogue** | None | Scenarios reference catalogue fault ids by name. The catalogue itself is unchanged. |
| **Iter 3 — Ingest Pipeline** | Indirect — see multi-fault-per-device note | Multi-step scenarios produce overlapping alarms on the same device. The primacy correlator already groups by graph-proximity cluster, so multi-fault alarms cluster into one Situation with multiple alarm rows — no code change required, but a regression test should pin this. |

Engine constraint change (separate ticket): the current `FaultAlreadyActive` 409 in [src/sim/scenarios/engine.py:152](src/sim/scenarios/engine.py#L152) prevents stacking faults on a device. Multi-step scenarios that target the same device in two steps will hit this guard. Resolution: drop the guard, key the active-fault map by `(hostname, fault_id)`, change clear semantics to accept either `target_hostname` (clear all on device) or `(target_hostname, fault_id)` (clear specific). Tracked in iter_status as Iter 9 open item.

---

## Adding a new scenario

1. Pick a stable `id` (snake_case, no dates, no seeds).
2. Write the YAML under `data/scenarios/<id>.yaml`.
3. Validate against `src/sim/scenarios/scenario_schema.py` (Pydantic model loaded by the runner).
4. Add a round-trip test under `tests/sim/scenarios/test_<id>.py` confirming that resolution succeeds against the default seed.
5. If the scenario reproduces a known wiki case, link the wiki page in `tags`.

Never reference a hostname literal. Never reference a `site_id` literal except as a default selector hint (use `by_random_in_region` + `region: EU` etc.).

---

## Out of scope for v1

- Scenario branching ("if step 2 succeeds, run step 3a; else 3b")
- Time-of-day-conditional scenarios
- Scenarios that mutate fault catalogue entries
- Saving operator-authored ad-hoc scenarios via the UI (read-only catalogue in v1; save lands in v1.1)
