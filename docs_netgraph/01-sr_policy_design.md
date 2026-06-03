# SR Policy Design — data model, sim generator, vendor mapping, fault model, what-if integration

Per ADR-0020 (*Segment Routing + FlexAlgo in scope*, 2026-06-01). This
document is the data + behaviour spec for SR Policy and FlexAlgo in
Netgraph. ADR-0020 records the *decision*; this doc records the
*shape*.

References anchored throughout: **RFC 8402** (Segment Routing
Architecture), **RFC 9256** (SR Policy Architecture), **RFC 9350** (IGP
Flexible Algorithm), plus the three primary vendor configuration guides
(Cisco IOS-XR, Nokia SR-OS, Juniper Junos).

---

## 1. Neo4j shape

### 1.1 New node label — `:SR_POLICY`

```cypher
(:SR_POLICY {
  policy_id:          STRING,    // UUID; primary key
  name:               STRING,    // operator-facing name, e.g. "PAR-FRA-LOW-LAT"
  endpoint_router:    STRING,    // hostname of head-end (where policy is signalled)
  destination_prefix: STRING,    // BGP/IGP prefix the policy steers, e.g. "10.0.42.0/24"
  color:              INTEGER,   // SR Policy "color" per RFC 9256 §2.1
  binding_sid:        INTEGER,   // 16-bit binding SID; nullable if not allocated
  preference:         INTEGER,   // candidate-path preference per RFC 9256 §2.7
  state:              STRING,    // up | down | degraded | not_signalled
  routing_mode:       STRING,    // sr_te | sr_be | flex_algo
  flex_algo_id:       INTEGER,   // nullable; 128-255 per RFC 9350 §4.1
  signalled_by:       STRING,    // bgp_sr_te_v6 | pcep | static
  created_at:         DATETIME,
  last_state_change:  DATETIME
})
```

Indexed:

```cypher
CREATE CONSTRAINT sr_policy_id IF NOT EXISTS
  FOR (p:SR_POLICY) REQUIRE p.policy_id IS UNIQUE;
CREATE INDEX sr_policy_endpoint IF NOT EXISTS
  FOR (p:SR_POLICY) ON (p.endpoint_router);
CREATE INDEX sr_policy_color IF NOT EXISTS
  FOR (p:SR_POLICY) ON (p.color);
```

`color` semantics follow RFC 9256 §2.1 — a 32-bit value the operator
assigns to differentiate policies between the same endpoint pair
(typical use: 100 = best-effort, 200 = low-latency, 300 = high-tput).

### 1.2 New relationship — `:HAS_SEGMENT`

Links an `:SR_POLICY` to the ordered list of `:CONNECTED_TO`
edges that form its candidate path. The relationship carries
ordering + SID semantics.

```cypher
(:SR_POLICY)-[:HAS_SEGMENT {
  segment_index: INTEGER,    // 1-based order in the SID list
  sid:           INTEGER,    // prefix-SID or adj-SID per RFC 8402
  sid_type:      STRING,     // prefix_sid | adj_sid | binding_sid
  weight:        INTEGER     // ECMP weight per RFC 9256 §2.11; default 1
}]->(:CONNECTED_TO)
```

A candidate path with N segments produces N `:HAS_SEGMENT` rows. The
head-end (`endpoint_router`) is reachable from any segment row by
following the `:HAS_SEGMENT`'s `:CONNECTED_TO` target back through
`(:Device)-[:CONNECTED_TO]->(:Device)`.

### 1.3 Extensions to `:CONNECTED_TO`

Three new properties on the existing relationship
(`docs_netgraph/04-data_model.md:378-389`):

```cypher
(:Device)-[:CONNECTED_TO {
  // ...existing properties (link_type, isis_metric, capacity_gbps, etc.)
  sr_policy_id:  STRING,   // nullable; FK to :SR_POLICY.policy_id if link is part of a candidate path
  flex_algo_id:  INTEGER,  // nullable; 128-255 if link participates in a Flex-Algo plane
  latency_ms:    FLOAT     // propagation_delay; backfilled from geographic distance in sim
}]->(:Device)
```

`latency_ms` is shared with non-SR uses (per ADR-0020 critical-path
slice and parity-gaps row A1) but the SR routing-mode reads it as the
weight when `flex_algo_id` selects a latency-minimising algorithm.

### 1.4 Property ban (zero-cheat compliance)

Per CLAUDE.md zero-cheat boundary + `docs_netgraph/04-data_model.md:414-416`:

- `:SR_POLICY` nodes must NEVER store `fault_id`, `fault_label`,
  `is_faulty`, `active_fault`. The `state` field carries
  operationally-observable status only (`up`/`down`/`degraded`/
  `not_signalled`) — never the *cause*.
- When an SR policy is down due to an injected fault, the fault state
  lives in `Device._Device__active_fault`; only the *observable
  consequence* (policy `state = "down"`) appears in Neo4j.

---

## 2. Sim generator — how SR policies enter the data

### 2.1 Which links carry SR policies

SR policies are synthesised onto a **subset** of the backbone, not the
whole topology. Selection criteria:

| Criterion | Rule |
|---|---|
| Link type | `backbone` only — never on metro, optical, ibgp_rr, 5g_n3 |
| Vendor pair | Both ends must be in {Cisco IOS-XR, Nokia SR-OS, Juniper Junos} per ADR-0020 vendor scope |
| Role | Head-end must be `role ∈ {P, PE, RR}` — never CE, AGG_SW, branch CPE |
| Region pair | Both endpoints in the OBS European backbone (per `01-sites_full_list.md` — Paris, London, Frankfurt, Madrid, Milan, Amsterdam, Brussels, Stockholm) |

### 2.2 How many policies per region

Density chosen to match a realistic carrier SR-TE deployment without
saturating the graph. Per RFC 9256 deployment guidance, a head-end
typically carries 1-5 policies per remote endpoint.

| Region size | Policies per head-end | Coverage rule |
|---|---|---|
| Tier-1 backbone hubs (PAR, LON, FRA) | 4-6 policies (1 best-effort + 1 low-latency + 1 high-tput + 1-3 customer-specific) | Every Tier-1 pair has at least one bidirectional policy |
| Tier-2 backbone (MAD, MIL, AMS, BRU) | 2-3 policies (best-effort + low-latency) | Each connects to the nearest Tier-1 |
| Tier-3 metro PE (STO + others) | 1 policy (best-effort only) | Optional; lab parameter |

Total target — approximately **30-50 SR policies** across the European
backbone. Tunable via sim-generator config flag `sr_density`.

### 2.3 Generator pseudocode

```python
# src/sim/topology_builder.py — sr_policy_synth section
def synthesise_sr_policies(graph, density="normal"):
    candidates = [
        (head, tail)
        for head in graph.devices_by_role(["P", "PE", "RR"])
        for tail in graph.devices_by_role(["P", "PE", "RR"])
        if head != tail
        and head.vendor in SR_PRIMARY_VENDORS
        and tail.vendor in SR_PRIMARY_VENDORS
        and head.region in OBS_BACKBONE_REGIONS
        and tail.region in OBS_BACKBONE_REGIONS
    ]
    per_head_quota = {
        Tier.HUB: random.randint(4, 6),
        Tier.BACKBONE: random.randint(2, 3),
        Tier.METRO_PE: 1,
    }
    for head, tail in sample_by_quota(candidates, per_head_quota):
        for intent_color in (100, 200, 300):    # BE / low-lat / high-tput
            policy = SrPolicy(
                policy_id=uuid4(),
                name=f"{head.short}-{tail.short}-{COLOR_NAMES[intent_color]}",
                endpoint_router=head.hostname,
                destination_prefix=tail.loopback_prefix,
                color=intent_color,
                preference=200,
                routing_mode="sr_te",
                flex_algo_id=ALGO_FOR_COLOR[intent_color],  # 128 / 129 / None
                signalled_by="pcep" if head.vendor == "cisco_iosxr" else "bgp_sr_te_v6",
                state="up",
            )
            # K-shortest paths under the policy's chosen routing_mode metric
            candidate_path = k_shortest_path(
                graph, head, tail,
                weight=metric_for(intent_color, head.vendor),
                k=1,
            )[0]
            policy.attach_segments(candidate_path)
            graph.add_sr_policy(policy)
```

`metric_for` returns `latency_ms` for color 200, `isis_metric` for
color 100, `inverse_capacity` for color 300. `flex_algo_id` mapping:

| Color | Intent | Flex-Algo ID | Metric |
|---|---|---|---|
| 100 | best-effort | none (uses IGP default) | `isis_metric` |
| 200 | low-latency | 128 (delay-min per RFC 9350 §5.1) | `latency_ms` |
| 300 | high-throughput | 129 (custom) | `inverse_capacity` |

### 2.4 What the sim does NOT generate

- No real PCEP/BGP-SR-TE control-plane signalling (out of scope per
  ADR-0020 Alternatives §3); policies appear pre-installed
- No SR-MPLS data-plane simulation of label-stack push/pop (consistent
  with `01-simulation_logic.md` modelling caveat — sim has no real
  packet forwarding)
- No SRv6 (uses SR-MPLS plane only for v1; SRv6 deferred)

---

## 3. Vendor mapping — intent → real configuration

Per ADR-0020 vendor scope. Each intent maps to a real CLI grammar
documented in the vendor's official configuration guide. **No
fabricated commands.** A code review that adds an intent whose grammar
is not cited here must be rejected.

### 3.1 `apply_sr_policy` — install a new SR-TE policy

**Cisco IOS-XR** (per *Segment Routing Configuration Guide for Cisco IOS XR Software* — chapter *Configure SR-TE Policies*):

```
segment-routing
 traffic-eng
  policy <policy-name>
   color <color> end-point ipv4 <endpoint-ip>
   candidate-paths
    preference <preference>
     explicit segment-list <seglist-name>
     !
    !
   !
  !
 !
!
segment-list <seglist-name>
 index 10 mpls label <sid>
 index 20 mpls label <sid>
!
```

**Nokia SR-OS** (per *Nokia 7750 SR OS Segment Routing and PCE User Guide* — section *Segment routing policies*):

```
configure router segment-routing
    sr-policies
        policy "<policy-name>" create
            color <color>
            endpoint <endpoint-ip>
            distinguisher <id>
            preference <preference>
            segment-list <id> create
                segment 1 mpls-label <sid>
                segment 2 mpls-label <sid>
            exit
            no shutdown
        exit
    exit
exit
```

**Juniper Junos** (per *Junos OS Segment Routing User Guide* — section *Configuring SR-MPLS Policies*):

```
set protocols source-packet-routing source-routing-path <policy-name> color <color>
set protocols source-packet-routing source-routing-path <policy-name> to <endpoint-ip>
set protocols source-packet-routing source-routing-path <policy-name> primary explicit
set protocols source-packet-routing segment-list <seglist-name> 1 mpls-label <sid>
set protocols source-packet-routing segment-list <seglist-name> 2 mpls-label <sid>
```

### 3.2 `change_flex_algo_membership` — add/remove a link from a Flex-Algo plane

**Cisco IOS-XR** (per chapter *Configure SR Flexible Algorithm*):

```
router isis <instance>
 flex-algo <algo-id>
  metric-type {igp | delay | te}
  priority <prio>
 !
 interface <name>
  flex-algo <algo-id>
 !
!
```

**Nokia SR-OS** (per section *Flexible algorithm*):

```
configure router isis flexible-algorithms
    flex-algorithm <algo-id> create
        metric-type {igp | delay | te-metric}
        priority <prio>
    exit
exit
configure router isis interface "<name>"
    flexible-algorithms <algo-id>
exit
```

**Juniper Junos** (per section *Flexible Algorithm Configuration*):

```
set protocols isis flex-algorithm <algo-id> definition metric-type {igp-metric | delay}
set protocols isis interface <name> flex-algorithm <algo-id>
```

### 3.3 `remove_sr_policy` + `re_signal_sr_path`

`remove_sr_policy` reverses §3.1 — `no policy <name>` (IOS-XR),
`shutdown` then `delete` (SR-OS), `delete protocols source-packet-routing
source-routing-path <name>` (Junos).

`re_signal_sr_path` is a clear-and-recompute — `clear segment-routing
traffic-eng policy <name>` (IOS-XR), `tools perform router
segment-routing recompute` (SR-OS), `request mpls source-routing
recompute <name>` (Junos).

### 3.4 SHACL safety constraints (Iter 5 deep retrofit)

Per `docs_netgraph/05-safety_constraints.md` pattern. New constraints
scoped to `srPolicy` predicates:

- `sr_policy_no_orphan_customer`: cannot `remove_sr_policy` if the
  policy is the only path carrying a customer service with
  `service_class ∈ {5g_backhaul, mpls_l3vpn}`
- `sr_policy_no_orphan_pair`: cannot remove the last SR policy
  between a Tier-1 pair if a `routing_mode=sr_policy` what-if scenario
  is in flight
- `flex_algo_min_one_link`: cannot remove the last link from a
  Flex-Algo plane

---

## 4. Fault model — `sr_policy_down` and friends

Per ADR-0020 deep retrofit slice — 4-6 SR-specific faults land in
Iter 2 deep work. The catalogue addition follows
`docs_netgraph/02-fault_catalogue_spec.md` shape.

### 4.1 Fault catalogue entries

| Fault key | Plane | Cause class | Primary observable |
|---|---|---|---|
| `sr_policy_down` | control | policy mis-config / endpoint unreachable | syslog: SR-POLICY-3-DOWN; SNMP trap `srPolicyOperStatusChange` |
| `sr_te_lsp_signalling_fail` | control | PCEP/BGP-SR-TE adjacency loss | syslog: PCEP-2-ADJ-DOWN |
| `flex_algo_plane_partition` | control | flex-algo metric inconsistency across area | syslog: ISIS-4-FA-PARTITION |
| `sid_collision` | data | duplicate prefix-SID allocation | syslog: SR-2-SID-COLLIDE |
| `sr_policy_path_miscompute` | control | head-end PCE computes degenerate path | syslog: SR-PCE-4-MISCOMPUTE |

Per-vendor syslog templates land in `01-vendor_templates_full.md`;
per-vendor SNMP OIDs land in `01-vendor_specs.md` (cited against
each vendor's official MIB — Cisco `CISCO-SR-POLICY-MIB`, Nokia
`TIMETRA-SR-POLICY-MIB`, Juniper `JUNIPER-SRPOLICY-MIB`).

### 4.2 Cascade behaviour

`sr_policy_down` cascade follows the existing pattern in
`docs_netgraph/02-cascade_resolution.md`:

1. **Onset** — head-end emits SR-POLICY-3-DOWN. Twin observes
   `:SR_POLICY.state` flip to `"down"`. Customer services with
   `service_path` touching the policy's segments mark `at_risk`.
2. **Reroute** — if the head-end has an alternate candidate path
   (per `:SR_POLICY` `preference` ordering per RFC 9256 §2.7),
   activate it. Twin observes `:SR_POLICY.state` move to `"degraded"`
   while the backup is signalled.
3. **Failback** — when the primary candidate recovers, head-end
   re-signals. Twin sees `:SR_POLICY.state` return to `"up"`.

Per the primacy table (`02-primacy_table.md`), `sr_policy_down` is
**secondary** to upstream link-down events — a `link_down` on a
segment edge causes `sr_policy_down` as a downstream consequence, not
the other way around. Cascade resolver suppresses the policy fault if
the segment link is already faulty.

### 4.3 Recovery

`sr_policy_down` cleared by either (a) the underlying link recovering
and the policy re-signalling (auto), or (b) operator-issued
`re_signal_sr_path` intent. Per `napi/executor.py` confirmation poller,
the policy `state` field is the postcondition checked — operator's
intent CONFIRMED when twin observes `state = "up"` within
confirmation window.

### 4.4 Zero-cheat compliance

Per ADR-0019 + CLAUDE.md zero-cheat boundary. Fault state for
`sr_policy_*` faults lives **only** in:

- `Device._Device__active_fault` (sim trust band)
- Operator UI Internal Truth panel (per ADR-0019 § Operator UI binding)
- Verdict Oracle sim-side scoring
- `audit_chain` after situation closure

The agents process sees `:SR_POLICY.state = "down"` (observable) but
never sees `fault_id`, `fault_label`, or the cause. Per CLAUDE.md
checklist — new SR routes that expose any of these properties must
be REJECTED at code review.

---

## 5. What-if integration

### 5.1 `routing_mode` parameter on `service_provisioning`

Per ADR-0020 critical-path slice (Iter 4 deliverable). The what-if
engine (`src/twin/whatif/engine.py:283`) accepts:

```python
def service_provisioning(
    src: str,
    dst: str,
    bandwidth_gbps: float,
    routing_mode: Literal["isis", "sr_policy", "flex_algo"] = "isis",
    sr_policy_color: int | None = None,
    flex_algo_id: int | None = None,
    max_latency_ms: float | None = None,
) -> ImpactReport:
    ...
```

Selection by mode:

| routing_mode | Path computation |
|---|---|
| `isis` (default) | Dijkstra over `:CONNECTED_TO.isis_metric` — the OBS Q8 "passive impact" case |
| `sr_policy` | Walk the existing `:SR_POLICY` matching `(endpoint=src, color=sr_policy_color)`; if none exists, return `policy_not_found` error |
| `flex_algo` | Dijkstra over the metric defined for `flex_algo_id` (latency_ms for 128, isis_metric for 129, etc.); restricted to links carrying that `flex_algo_id` |

### 5.2 Behaviour against the OBS Q8 scenario

Vincent's question (`netoai_analysis.md:138`):

> *"What happens if we don't impose a path via Segment Routing — if
> the 50 Gbps just routes by ISIS metric / shortest path? What kind
> of impact would this 50 Gbps have on existing links?"*

Maps to: `service_provisioning(src=A, dst=B, bandwidth_gbps=50,
routing_mode="isis")`. Engine produces:

1. Path under pure IGP metric (no policy override)
2. Per-hop utilization delta from adding 50 Gbps
3. Bottleneck identification (links pushed >85% utilization)
4. Comparison with the SR-policy-imposed alternative — the engine
   also computes the path that *would* be taken if the operator's
   existing `color=200` (low-latency) SR policy carried the new
   service, and renders both side-by-side

This is the comparison view the Planning Agent narrates per Iter 12
D7 Markdown template — the "Under 10% degradation" comparison table
in NetoAI's demo (`Screenshot 2026-05-30 152422.png`) is the visual
analogue.

### 5.3 Latency-bounded shortest path

`max_latency_ms` parameter forces the path computation to reject
candidates whose summed `latency_ms` exceeds the constraint. Direct
answer to Vincent's Q4 (`netoai_analysis.md:135`) — *"comma with a
latency requirement of 10 millisecond"*. Implementation: constrained
Dijkstra; reject any segment that would push cumulative latency past
the cap. If no path satisfies the bound, return `no_path_within_latency`
error with the closest-feasible value.

### 5.4 Side-by-side rendering contract

What-if endpoint `C3 POST /twin/what-if/service` returns:

```json
{
  "scenarios": [
    {
      "routing_mode": "isis",
      "path": [...],
      "per_hop_utilization": [...],
      "bottleneck_segments": [...],
      "total_latency_ms": 18.2,
      "verdict": "feasible_with_bottleneck"
    },
    {
      "routing_mode": "sr_policy",
      "policy_id": "...",
      "policy_color": 200,
      "path": [...],
      "per_hop_utilization": [...],
      "bottleneck_segments": [],
      "total_latency_ms": 12.4,
      "verdict": "feasible_clean"
    }
  ],
  "recommendation": "prefer_sr_policy",
  "reason": "isis_path_pushes_link_X_to_91pct"
}
```

The Planning Agent (Iter 12 D2/D3) consumes this shape and emits the
NetoAI-style Markdown response — per-path drill-down, key findings,
recommendation, Final Verdict — per Iter 12 D7 Markdown template.

---

## 6. Open questions (resolved before Iter 10 starts)

1. **SRv6 — in scope?** No. v1 ships SR-MPLS only. SRv6 reserved for
   a future ADR if OBS asks specifically.
2. **PCEP control plane simulation?** No. Policies appear
   pre-installed; signalling failures are modelled as faults
   (§4.1 `sr_te_lsp_signalling_fail`), not as a stateful PCEP
   protocol implementation.
3. **Cisco IOS-XE — secondary SR support?** No. Backbone P role is
   IOS-XR only in Netgraph (`01-vendor_specs.md` § cisco_iosxe);
   IOS-XE branch CPE role does not host backbone SR policies.

---

## 7. References

- ADR-0020 — *Segment Routing + FlexAlgo in scope* (this doc's
  decision anchor)
- ADR-0019 — *Internal-truth channel + zero-cheat safeguards*
- `docs_netgraph/04-data_model.md:378-389` (existing `:CONNECTED_TO`
  shape)
- `docs_netgraph/02-fault_catalogue_spec.md` (fault catalogue shape)
- `docs_netgraph/02-cascade_resolution.md` (cascade behaviour)
- `docs_netgraph/02-primacy_table.md` (primacy ordering)
- `docs_netgraph/05-safety_constraints.md` (SHACL constraint shape)
- `docs_netgraph/05-intent_catalogue.md` (intent catalogue shape)
- `docs_netgraph/01-vendor_specs.md` (per-vendor OS versions + CLI
  shells + MIB anchors)
- `docs_netgraph/01-vendor_templates_full.md` + `01-vendor_grammars_full.md`
  (where SR command grammar lands per vendor)
- `docs_netgraph/00-iteration_status.md` § Cross-iter SR/FlexAlgo
  retrofit (2026-06-01)
- `docs_netgraph/New folder/netoai_analysis.md` Q4, Q8 (OBS asks
  this doc answers)
- RFC 8402 — *Segment Routing Architecture* (April 2018)
- RFC 9256 — *Segment Routing Policy Architecture* (July 2022)
- RFC 9350 — *IGP Flexible Algorithm* (February 2023)
- Cisco — *Segment Routing Configuration Guide for Cisco IOS XR
  Software* (chapters: *Configure Segment Routing for IS-IS Protocol*,
  *Configure SR-TE Policies*, *Configure SR Flexible Algorithm*)
- Nokia — *7750 SR OS Segment Routing and PCE User Guide* (sections:
  *Segment routing with MPLS data plane (SR-MPLS)*, *Segment routing
  policies*, *Flexible algorithm*)
- Juniper — *Junos OS Segment Routing User Guide* (sections: *Source
  Packet Routing in Networking (SPRING)*, *Configuring SR-MPLS
  Policies*, *Flexible Algorithm Configuration*)
