# ADR-0020 — Segment Routing + FlexAlgo in scope

**Status**: Accepted
**Date**: 2026-06-01

---

## Context

The May 2026 NetoAI demo for Orange Business Services (OBS) ended with
Vincent (OBS) asking the question recorded in `docs_netgraph/New folder/
netoai_analysis.md:138` (Q8):

> *"Is there a way to simulate what happens if we don't impose a path via
> Segment Routing — if the 50 Gbps just routes by ISIS metric / shortest
> path? What kind of impact would this 50 Gbps have on existing links?"*

The question is not idle. OBS's own 2022 ambition slide (captured in
`docs_netgraph/New folder/Screenshot 2026-05-28 151910.png`, transcribed
in `netoai_analysis.md:117-127`) lists **three** pillars for the Backbone
Predict programme — the third pillar reads verbatim:

> *"Manage Network complexity — support large IP-MPLS networks including
> **FlexAlgo + Segment Routing** with mixed routing protocols; hide
> planning complexity behind a single app."*

Segment Routing (SR) and FlexAlgo are therefore not aspirational
NetoAI-parity features; they are **named pillars** of the buyer's own
modernisation roadmap. A backbone-planning product OBS would seriously
evaluate must model SR-policy overrides and FlexAlgo planes as
first-class routing primitives, not as out-of-band annotations.

Netgraph's current state (per `00-iteration_status.md` as of 2026-06-01)
has zero SR/FlexAlgo coverage:

- Sim topology generator (`src/sim/topology_builder.py`) writes link
  attributes (`isis_metric`, `capacity_gbps`, `utilization_pct`) but no
  `sr_policy_id`, no `flex_algo_id`
- Twin's `shortest_path` (`src/twin/store/neo4j_client.py:258`) weights
  on `isis_metric` only; has no concept of an operator-imposed path
- What-if engine (`src/twin/whatif/engine.py:283`) uses Dijkstra over
  the IGP weight; cannot answer "what would happen under SR-policy X?"
- Fault catalogue (`docs_netgraph/02-fault_catalogue_seed.md`) has no
  SR-specific faults (no policy-down, no SID collision, no LSP
  signalling failure)
- Vendor grammars (`docs_netgraph/01-vendor_templates_full.md`,
  `01-vendor_grammars_full.md`) carry interface + BGP + IGP intents
  but no SR-MPLS or SRv6 commands
- Intent catalogue (`docs_netgraph/05-intent_catalogue.md`) has no
  SR-policy mutation intents (`apply_sr_policy`,
  `change_flex_algo_membership`, etc.)

`netoai_parity_gaps.md` rows A10, A11, B4 and B5 record the same gap
from the parity-analysis side.

The decision question is whether SR/FlexAlgo enters the build now (with
cross-iter retrofit cost) or stays deferred. Cost estimate below.

## Decision

**SR Policy + FlexAlgo are IN scope** for the NetoAI-parity build,
starting 2026-06-01. The work splits into a critical-path slice that
must land before Iter 6 agent runtime (so the agent tools see the final
data shape) and a deep retrofit slice that runs in parallel with
Iter 6/7.

### Critical-path SR retrofit (~5-7 days; blocks Iter 6 runtime)

Per `00-iteration_status.md` § Cross-iter SR/FlexAlgo retrofit (2026-06-01):

| Iter | Deliverable | Files |
|---|---|---|
| 0 | Neo4j migration: `sr_policy_id`, `flex_algo_id`, `latency_ms` on `:CONNECTED_TO`; new `:SR_POLICY` node label with `:HAS_SEGMENT` rel | `migrations/00X_sr_policy.py` |
| 1 | Topology generator synthesises SR-policy overlay on a subset of links; writes `latency_ms` from geographic distance | `src/sim/topology_builder.py` |
| 4 | `shortest_path` accepts `weight_field` selector honouring `routing_mode ∈ {isis, sr_policy, flex_algo}`; what-if `service_provisioning` accepts `routing_mode` parameter | `src/twin/store/neo4j_client.py`, `src/twin/whatif/engine.py` |
| 5 | Intent catalogue adds 4 SR intents — Pydantic schema entries only, no grammar yet | `src/napi/catalogue/intents.yaml` |

Data shape and design document: `docs_netgraph/01-sr_policy_design.md`
(this ADR's sibling).

### Deep SR retrofit (~9-12 days; parallel with Iter 6/7)

| Iter | Deliverable |
|---|---|
| 2 | 4-6 new SR faults: `sr_policy_down`, `sr_te_lsp_signalling_fail`, `flex_algo_plane_partition`, `sid_collision`, `sr_policy_path_miscompute`. Per-vendor syslog templates + SNMP OIDs + primacy table entries + cascade recovery |
| 3 | Parser regex for new SR syslog templates; primacy table updates |
| 5 | SHACL safety constraints for SR intents (e.g. *cannot remove last SR policy on a customer-carrying link*); sim grader validates SR command grammar + mutates state; snapshot/restore captures SR policy state |
| 1 | Vendor models: extend Cisco IOS-XR, Nokia SR-OS, Juniper Junos `vendor.py` with SR-MPLS / SRv6 command grammar + counter sets (SR policy uptime, SID misroute count) |

Total cost band: **14-19 days** end-to-end, split across two waves.

### Vendor scope

Three vendors carry primary SR coverage. Each is grounded in an extant
configuration manual (cited so future readers can verify the grammar
choice):

| Vendor | OS | SR-MPLS reference | Why primary |
|---|---|---|---|
| Cisco | IOS-XR | "Segment Routing Configuration Guide for Cisco IOS XR Software" — Chapters *Configure Segment Routing for IS-IS Protocol*, *Configure SR-TE Policies*, *Configure SR Flexible Algorithm* | Backbone P-router role in Netgraph (`01-vendor_specs.md` § cisco_iosxr); Cisco's flagship SR target |
| Nokia | SR-OS | "Nokia 7750 SR OS Segment Routing and PCE User Guide" — sections *Segment routing with MPLS data plane (SR-MPLS)*, *Segment routing policies*, *Flexible algorithm* | PE + backbone P role in Netgraph (`01-vendor_specs.md` § nokia_sros); large carrier deployments |
| Juniper | Junos | "Junos OS Segment Routing User Guide" — sections *Source Packet Routing in Networking (SPRING)*, *Configuring SR-MPLS Policies*, *Flexible Algorithm Configuration* | Backbone P + RR role in Netgraph (`01-vendor_specs.md` § juniper_junos); SR-TE controller integration |

Huawei VRP, Ericsson 5G NFs and Cisco IOS-XE are explicitly **out of
SR scope** for v1 — their roles (PE/CE branch, 5G NF, AGG_SW) don't
host backbone SR policies in the OBS reference architecture.

RFC anchors:

- **RFC 8402** — *Segment Routing Architecture* (April 2018) — the SID,
  SR domain and forwarding semantics
- **RFC 9256** — *Segment Routing Policy Architecture* (July 2022) — the
  SR Policy candidate-path model that the `:SR_POLICY` node mirrors
- **RFC 9350** — *IGP Flexible Algorithm* (February 2023) — the
  flex_algo plane semantics used by `flex_algo_id`

The above three citations are mandatory references for any new code
under SR retrofit. Every synthesised SR detail in the sim must trace to
one of them or to a cited vendor configuration guide, per the
`docs_netgraph/01-network_plan.md` "no fabricated data" rule.

## Alternatives considered

| Alternative | Why rejected |
|---|---|
| **Drop A10/A11/B4 entirely; plain ISIS only** | Directly contradicts OBS's stated 2022 ambition pillar; first follow-up demo would expose the gap immediately |
| **Stub `sr_policy_id` as nullable, ignore in routing** | Lighter (saves ~5 days) but defeats the point — the OBS Q8 scenario *cannot be simulated* without a working `routing_mode` knob in what-if |
| **SR-only, no FlexAlgo** | OBS's slide pairs them ("FlexAlgo **+** Segment Routing"); separating them invites the same Q8 follow-up about flex_algo planes |
| **Real SR control-plane emulation (ISIS-SR PCE, BGP-LS)** | Massive scope blow-up; cross-vendor PCE behaviour alone is a multi-quarter effort. Out of scope per ADR-0001-style "sim is a stand-in for collected state, not a protocol re-implementation" |
| **Synthesise SR data but skip vendor grammar** | Acceptable for Iter 6 agent reads, but blocks NAPI write-back demos (Vincent's Q5 + Q12 — "doesn't require us to build agents from scratch") |
| **Defer until OBS asks again** | Re-introduces the same blocker mid-build; cross-iter retrofit cost doubles once Iter 6 has already shipped against the smaller data shape |

## Consequences

**Positive**

- Direct answer to OBS Q8 (*passive impact under ISIS vs SR-imposed
  path*) is now reachable: what-if engine's `routing_mode` parameter
  defaults to `isis` and can switch to `sr_policy` per request
- OBS's third 2022 pillar (*FlexAlgo + Segment Routing*) lands as a
  first-class feature rather than a roadmap promise
- Three primary SR vendors (IOS-XR, SR-OS, Junos) cover the carrier
  market OBS would actually deploy against
- Cross-iter retrofit is sequenced so Iter 6 agent tools never see a
  pre-SR data shape — no second-pass refactor of agent tool wrappers
- Trust narrative gains a concrete capability bullet ("routing
  alternatives evaluated under the operator's actual IGP/SR
  configuration, not a generic Dijkstra")

**Negative**

- 14-19 dev-days of retrofit across Iter 0/1/2/3/4/5 before Iter 12
  agent orchestration can claim NetoAI-parity on the demo's
  centrepiece what-if scenarios
- Three new vendor grammar surfaces (SR-MPLS / SRv6) to maintain —
  each carries its own counter set and syslog templates
- Fault catalogue grows by 4-6 SR-specific faults; primacy table
  requires re-balancing so SR faults don't dominate over BGP/IGP faults
  in cascade resolution
- SHACL safety surface widens; new constraints needed (e.g.
  *cannot orphan a candidate path that carries the only customer
  service on that pair*)
- Snapshot/restore round-trip (per Iter 5 reaudit, 2026-05-28) must be
  re-verified for SR policy state — the round-trip test
  `tests/napi/test_snapshot_round_trip.py` needs an SR-policy fixture
  extension

## Reversibility

**Medium.** SR-related fields are additive on `:CONNECTED_TO` and live
in a self-contained `:SR_POLICY` subgraph; a future "remove SR" pass
would drop the new label, null out `sr_policy_id` / `flex_algo_id`, and
strip the `routing_mode` parameter — all reachable by migration.

The four SR intents in the catalogue are also additive; SHACL
constraints scoped to `srPolicy` predicates can be removed in one pass.

What is **not** cheaply reversible: the vendor-grammar surfaces.
Removing SR-MPLS command coverage from `cisco_iosxr` / `nokia_sros` /
`juniper_junos` `vendor.py` would invalidate any test fixture that
exercised an SR intent — those fixtures (per `tests/napi/`) would need
to be regenerated against the new minimised grammar.

Practical guidance: treat SR retrofit as a one-way scope expansion. The
reversibility budget is for *individual SR features* (e.g. drop FlexAlgo
but keep SR-Policy), not for the SR programme as a whole.

## References

- `docs_netgraph/01-sr_policy_design.md` (sibling design doc — Neo4j
  shape, sim generator, vendor mapping, fault model, what-if integration)
- `docs_netgraph/New folder/netoai_analysis.md` (OBS Q8 + 2022 ambition
  slide transcript)
- `docs_netgraph/New folder/netoai_parity_gaps.md` rows A10, A11, B4, B5
- `docs_netgraph/New folder/netoai_parity_plan.md` Iter 10 sub-plan
- `docs_netgraph/00-iteration_status.md` § Cross-iter SR/FlexAlgo
  retrofit (2026-06-01)
- ADR-0019 (NetoAI product pattern + internal-truth channel; baseline
  this ADR builds on)
- RFC 8402 — Segment Routing Architecture
- RFC 9256 — Segment Routing Policy Architecture
- RFC 9350 — IGP Flexible Algorithm
- Cisco — *Segment Routing Configuration Guide for Cisco IOS XR Software*
- Nokia — *7750 SR OS Segment Routing and PCE User Guide*
- Juniper — *Junos OS Segment Routing User Guide*
