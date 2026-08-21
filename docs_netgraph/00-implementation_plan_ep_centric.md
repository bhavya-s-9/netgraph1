# Netgraph v2 EP-centric — implementation plan

Companion to `00-architecture_ep_centric.md`. That doc says **what** v2 is. This doc says **how to build it, in what order**.

**Locked starting order** (per 2026-06-08 user direction):
1. **Topology and network structure first.**
2. **Customer base proper, not vague.**
3. **Synthesize all the data we need.**
4. *Then* adapters, solver, agents, UI.

Phase 0 (the data + topology foundation) gets full detail. Phases 1–5 outlined briefly because they're already in the architecture doc §16.

---

## 0. Why this ordering

Every agent, solver, and UI surface in v2 reads from Twin. If Twin's data is vague, every downstream answer is vague.

Concretely:
- Solver can't compute sellable bandwidth without realistic capacity + carrier dependencies.
- Impact Analysis can't differentiate CDN vs 5G impact without proper service-class metadata.
- Pre-Sales feasibility can't answer "Cisco Viptela only at Madrid POP" without a catalog that knows what's at each POP.
- Post-Sales mitigation can't compute customer impact without realistic service-to-customer mapping.

Land the foundation first. Then build on it.

---

## Phase 0 — Foundation: topology + customers + data

**Total estimate:** 17–22 dev-days. Single dev.

Updated 2026-06-09:
- Includes tariff research for SLA tier numbers (0.5–1d), SLA credit math engine (0.5d), multi-currency display layer with synthetic prices (0.5d), 5% flat tax placeholder (0.5d), bundles research + feasibility model (1d), jurisdictions catalog (1d), quote PDF generator with synthetic prices + DRAFT watermark (1d), persistent workspace model (1d), adapter-principle refinement (no extra effort).
- **Deferred to v3 (only what user explicitly said):** real pricing engine (#1), CRM/Salesforce connector (#2), approval chain for big deals (#5), order workflow handoff TMF-641 (#6), carrier diversification metrics (#14), real per-jurisdiction tax math (#20 — 5% placeholder in v2), no-code agent builder F4 (Phase B).
- **Hybrid harvest from Ng-v1** (see §0.0.0) saves ~2 dev-days by extracting reference data (real SNMP OIDs, syslog grammar, lat/lon, ISIS metric defaults) while rewriting all orchestration code.

### 0.0.0 Harvest strategy from Ng-v1

**Rule: take data values, rewrite all logic.**

Why hybrid not full-harvest:
- v1 code is architecturally coupled to fault-injection + zero-cheat + multi-protocol emitter + 5G core + Huawei. Untangling = cognitive debt.
- v1 reference values (SNMP OIDs, syslog formats, real CLI grammar, city coordinates) are time-consuming to redo and architecturally neutral. Pure data.
- Hybrid = clean v2 codebase + speed of skipping data re-research.

#### Take from Ng-v1 (reference data only)

| Ng-v1 source | Extract | v2 destination |
|---|---|---|
| `Ng-v1/src/sim/vendors/cisco_iosxr_snmp_oids.yaml` | Real Cisco IOS-XR SNMP OIDs | `data/vendor_oids/cisco_iosxr.yaml` |
| `Ng-v1/src/sim/vendors/cisco_iosxe_snmp_oids.yaml` | Real Cisco IOS-XE OIDs | `data/vendor_oids/cisco_iosxe.yaml` |
| `Ng-v1/src/sim/vendors/nokia_sros_snmp_oids.yaml` | Real Nokia SR-OS OIDs | `data/vendor_oids/nokia_sros.yaml` |
| `Ng-v1/src/sim/vendors/juniper_junos_snmp_oids.yaml` | Real Juniper Junos OIDs | `data/vendor_oids/juniper_junos.yaml` |
| `Ng-v1/src/sim/vendors/cisco_iosxr_sr_grammar.yaml` | SR config grammar Cisco | `data/vendor_sr_grammar/cisco_iosxr.yaml` |
| `Ng-v1/src/sim/vendors/nokia_sros_sr_grammar.yaml` | SR config grammar Nokia | `data/vendor_sr_grammar/nokia_sros.yaml` |
| `Ng-v1/src/sim/vendors/juniper_junos_sr_grammar.yaml` | SR config grammar Juniper | `data/vendor_sr_grammar/juniper_junos.yaml` |
| `Ng-v1/src/sim/topology/cities.py` site lat/lon | Real city coordinates for 42 sites (drop 5G core sites) | `data/sites_v2.yaml` |
| `Ng-v1/src/sim/telemetry/syslog_emitter.py` format strings | Vendor-correct syslog templates | `data/splunk_event_templates_v2.yaml` |
| `Ng-v1/src/sim/topology/builder.py` DEFAULT_ISIS_METRIC + DEFAULT_BANDWIDTH_GBPS dicts | ISIS metric + bandwidth default tables | v2 builder constants |
| `Ng-v1/src/sim/topology/roles.py` TIER1_POLICY + TIER2_POLICY count ranges | Per-tier device count rules (without 5G) | v2 roles seed |
| `Ng-v1/src/sim/topology/interfaces.py` allocation logic | Vendor-correct port name patterns (`TenGigE0/0/0/1` etc.) | Reference for new `src/sim/topology/interfaces.py` |
| `Ng-v1/src/sim/topology/ip_plan.py` RFC 1918 allocations | IP plan logic | Reference for new ip_plan.py |
| `Ng-v1/src/sim/topology/geo.py` `nearest_k` | Distance + connectivity helpers | Reference for new geo.py |
| `Ng-v1/src/sim/topology/prng.py` | Seeded reproducibility primitive | Reference for new prng.py |

**Total harvest effort: ~1 dev-day** (careful YAML extract + sanity-check values + drop into v2 layout).

#### Write fresh in v2 (all orchestration code)

| New v2 file | Why rewrite, not port |
|---|---|
| `src/sim/topology/sites.py` | YAML-driven loader; v1 hard-coded the list inline |
| `src/sim/topology/roles.py` | Drop 5G roles (AMF/SMF/UPF/etc.), drop Huawei, add new attrs `vendor_controller` + `management_role` for parallel-mode integration |
| `src/sim/topology/builder.py` | v1 coupled to 5G + ROADM + fault-injection; v2 adds `carrier_id` + `cost_band` + `provisioning_class` on links |
| `src/sim/topology/manifest.py` | New v2 schema with carrier + cost + provisioning_class link attrs |
| `src/sim/topology/interfaces.py` | Rewrite around v2 link types, drop 5G interface kinds |
| `src/sim/topology/geo.py` + `prng.py` + `ip_plan.py` | Small rewrites — clean v2 versions |
| `src/sim/bss/generator.py` | **Completely new.** 50 hand-curated anchor customers (Auralis Bank, MetroCart, etc.) + 1750 background customers generated from Orange-real industry+tier distribution, contract details, relationship health (NPS, ticket trends, churn risk), custom SLA riders per anchor |
| `src/sim/bss/service_classes.py` | **Replace entirely** with Orange-real 4-class model (Real Time / Critical Data / Standard / Best Effort) + 4 overlay classes (cloud_connect_premium / business_talk_voice / iot_telemetry / regulatory_sovereign). v1 service classes don't match Orange's commercial framework. |
| `src/sim/telemetry/counters.py` | v1 missing v2's industry-specific spike patterns (retail Black Friday, banking month-end, manufacturing shift transitions, media prime-time, pharma trial cycles); also 180-day history (was shorter) |
| `src/sim/telemetry/emitter.py` + `alarm_dispatcher.py` | Replace multi-protocol fan-out (syslog/SNMP/gNMI) with Splunk HEC JSON shape only |
| `src/sim/splunk_emitter.py` | **New file.** Picks templates + parameters + POSTs HEC JSON to Splunk Adapter |

#### Drop entirely from Ng-v1

| Component | Reason |
|---|---|
| `Ng-v1/src/sim/internal_truth.py` | Fault-injection ground truth — dropped per v2 pivot |
| `Ng-v1/src/sim/scenarios/` | Fault catalogue + scenarios engine — dropped |
| `Ng-v1/src/sim/device_registry.py` | Fault-coupled |
| `Ng-v1/src/sim/verdict_emitter.py` | Verdict Oracle dropped |
| `Ng-v1/src/sim/vendors/huawei_vrp.py` + YAML | Huawei dropped from vendor mix |
| `Ng-v1/src/sim/vendors/ericsson.py` + YAML | Ericsson was 5G-core only; 5G dropped |
| `Ng-v1/src/sim/telemetry/gnmi_*.py` | gNMI not needed for v2 EP-team scope |
| `Ng-v1/src/agents/` | v1 agents (Troubleshooting CLI proposer, Customer Ops writer, Config Mgmt) — replaced by v2 tool-loop reasoner pattern |
| `Ng-v1/src/napi/write/` legacy | Replaced by intent-driven NAPI-Write (v2 §6.4) |

#### Documentation harvest

| Ng-v1 doc | Action |
|---|---|
| `Ng-v1/docs_netgraph/01-network_plan.md` | **Read for values.** Site BoM, device count targets — cite as footnotes in v2 design docs where reused |
| `Ng-v1/docs_netgraph/01-sites_full_list.md` | **Read once.** Extract 42 non-5G sites into v2 sites YAML |
| `Ng-v1/docs_netgraph/01-topology_algorithms.md` | **Read for values.** Connectivity rules + ISIS metrics + bandwidth defaults |
| `Ng-v1/docs_netgraph/01-topology_types.md` | **Read.** Drop 5G link types; keep backbone/metro/aggregation/service/optical/sdwan_overlay/fw_attach for v2 |
| `Ng-v1/docs_netgraph/01-vendor_specs.md` | **Read for values.** Per-vendor capability matrix — extract for the 4 kept vendors |
| `Ng-v1/docs_netgraph/01-vendor_grammars_full.md` | **Read for values.** CLI grammar — extract for the 4 kept vendors |
| `Ng-v1/docs_netgraph/01-vendor_templates_full.md` | **Read for values.** Per-intent CLI templates — extract for the 4 kept vendors |
| `Ng-v1/docs_netgraph/01-bss_generator.md` | **Skim.** v2 BSS generator is reframed; old rules mostly don't apply |
| `Ng-v1/docs_netgraph/01-network_protocols.md` | **Read for values.** BGP/ISIS/SR protocol-level details — useful for the v2 protocol simulator (§2.3) |

Other v1 docs (audit, fault catalogue, scenarios, verdict oracle) — leave archived, do not reference.

#### Net Phase 0 effort after harvest

Savings ~2 dev-days vs greenfield: extract +1d for values harvest, but save ~3d not redoing OIDs / syslog grammar / lat/lon / ISIS metrics / bandwidth tables.

Phase 0 total: **17–22 dev-days** (was 19–24 before harvest decision).

---

### 0.0 Data fidelity contract — what we synthesize, assume, stub, and skip

Honest inventory of what's real, what's made up, and what's deliberately ignored. Drives every downstream design choice.

#### A. Synthesized — fake but realistic

**A.1 Topology**

| What | Volume | Source of values |
|---|---|---|
| Devices | ~3000 | Generated from POP × role × vendor formulas |
| Sites | ~50 | Hand-picked real cities (Paris, London, Frankfurt, etc.) |
| Links | ~5000–6000 | Generated by topology builder following site-pair connectivity rules |
| Link attributes | each link: capacity, latency, carrier, cost_band, vendor | Capacity from bill-of-materials, latency from geographic distance, carrier random-from-real-list, cost from carrier tier |
| Device attributes | hostname, vendor, role, site, management IP | Hostnames synthesized (PAR-CORE-01), IPs from RFC 1918 private blocks |

**A.2 Customers**

| What | Volume | Source |
|---|---|---|
| Anchor customers | ~50 | Hand-written in seed YAML — Auralis Bank, MetroCart, etc. |
| Background customers | ~1750 | Generated from industry/tier distribution |
| Per-customer attrs | industry, tier, footprint, contract value, relationship age | Anchors: hand-picked. Backgrounds: weighted random. |

**A.3 Services (per customer)**

| What | Volume | Source |
|---|---|---|
| Total services | ~5000–8000 | Anchors: 2–20 per customer. Backgrounds: 1–8 per customer. Distribution by tier. |
| Service attributes | product, class, endpoints, bandwidth, SLA, monthly revenue | Product from catalog. Class from 4-class model. SLA from tier table. Revenue from product price tier × bandwidth. |
| Service paths | ordered interface list per service | Computed by shortest-path algorithm honouring service constraints |

**A.4 Catalog**

| What | Volume | Source |
|---|---|---|
| Products | 6 product families × tiers = ~15 SKUs | Hand-curated to match Orange portfolio |
| POPs in catalog | ~50 | Matches topology sites |
| Carriers | 8 named | Real Orange-used carriers |
| Capacity tiers | per product (10G/100G/200G/400G) | Hand-set |
| Price bands | per tier | Coarse low/mid/high |
| Lead times | per product per tier | Plausible ranges (3–14 days) |

**A.5 Historical counter data**

| What | Volume | Pattern |
|---|---|---|
| Per-device counters | 5 counters × 3000 devices × 180 days × 12 samples/h = ~78M data points | Generated to follow business-hour + weekday + holiday + industry-spike patterns |
| Per-link latency | ~5500 links × 180 days × 24 samples/d = ~24M points | Geographic distance + congestion modulation |
| Downtime accumulators | per-link rolling 30/90/180-day | Sum of synthetic flap events on flaky links |
| Reliability classes | every link gets reliability score | 5% flaky / 10% borderline / 85% stable |

**A.6 Splunk event stream**

| What | Volume | Source |
|---|---|---|
| Event templates | ~40 named templates | Hand-written to match real telecom syslog/SNMP/vendor formats |
| Baseline event rate | 5–10 events/min | Drift from background noise |
| Fault-driven event rate | 50–100 events/min during simulated incidents | Sim emits cascade when fault injected for dev/test |
| Event payload shape | Splunk HEC JSON | Matches Splunk Enterprise's HEC contract |

**A.7 ServiceNow tickets (sim stub)**

| What | Volume | Source |
|---|---|---|
| Tickets | grow over time as incidents close | Sim emits on Splunk events that escalate |
| Maintenance Change Records | ~20 future + history | Hand-seeded for known scenarios |
| Customer tickets | per customer per month | Light distribution; anchors get more |

**A.8 Maintenance windows**

| What | Volume | Pattern |
|---|---|---|
| Future windows | ~20 across next 7 days | Mix: carrier-driven (4h off-hours), vendor-driven (single device firmware), POP-wide (datacenter work) |
| Historical windows | grown from past 90 days | Used for downtime exclusion tests |
| Source attribution | servicenow / carrier_email / vendor_portal | Tagged so multi-source ingestion is testable |

**A.9 NAPI-Read responses**

| What | When called | Source |
|---|---|---|
| Device config (NetConf get-config) | When solver wants config diff | Generated from device's current state in sim |
| BGP routing table | When agent asks for BGP state | Generated from topology + load |
| SR Policy state | If A10 (SR) lands | Generated from synthetic SR policies |
| Interface counters (SNMP) | Frequently polled | Reuses counter history from A.5 |
| Vendor REST device-state | For specific vendor queries | Stubbed responses with realistic shape |

**A.10 Service Health Prober responses**

| What | Volume | Source |
|---|---|---|
| Synthetic probe responses | per service per minute | Computed from service path + link health states |
| Latency / loss / jitter samples | continuous | Derived from underlying link counter values + class targets |
| Green/Yellow/Red verdicts | every 1 minute per service | 3 consecutive green = healthy |

#### B. Assumed — industry-standard defaults

Values we don't synthesize per object — applied uniformly across the simulator.

| Domain | Assumption | Why |
|---|---|---|
| Vendor proportions | Cisco 60 / Juniper 18 / Nokia 15 / Huawei 5 | Realistic Orange post-Huawei restrictions |
| Customer industry mix | Manufacturing 35 / Banking 18 / Tech 14 / Pharma 10 / Public 9 / Hospitality 7 / Telecom 4 / Legal 3 | Plausible Orange Business EMEA book |
| Customer tier mix | Premium 12 / Business 48 / Standard 40 | Matches Orange tier marketing skew |
| SLA tier thresholds | Premium 99.99 / Business 99.95 / Standard 99.5 | Orange-published commercial SLA framework |
| DSCP marking standards | EF/AF41 real-time, AF31/AF21 critical, AF11 standard, DF best-effort | Industry-standard QoS class mapping |
| Intra-EU latency baseline | Capital city pairs 5–25 ms | Realistic fibre routing distances |
| Intercontinental latency | Transatlantic 70–100 ms, Asia-Pacific 150–280 ms | Speed of light through subsea cables |
| Carrier maintenance timing | 02:00–06:00 local, weekends preferred | Industry off-peak maintenance norms |
| Failure rates | links: 0.1%/day flap on stable, 2% on flaky | Plausible MTBF for transport links |
| Load baseline patterns | weekday peak ~70% capacity, off-peak ~30%, weekend ~20% | Typical enterprise traffic curves |
| Industry spike patterns | retail Black Friday +200%, banking month-end +60%, etc. | Real but coarse industry knowledge |
| Vendor failover times | IOS-XR ~3s, Junos ~5s, SR-OS ~2s | Realistic protocol convergence |
| MPLS FRR convergence | ~50 ms | Industry standard |
| SD-WAN tunnel activation | ~30 seconds | Plausible vManage behaviour |
| BGP convergence | ~5–30 seconds depending on table size | Standard BGP |
| Cloud provider regions | AWS eu-west-1/eu-central-1/eu-west-3, Azure equivalent, etc. | Real cloud region names |

#### C. Stubbed connections — real systems pointed at sim endpoints in v2

| Real system | What we stub in v2 |
|---|---|
| Splunk Enterprise / ITSI | Sim's `/splunk/alert` receiver + `/splunk/saved-searches` query endpoint |
| ServiceNow Change Module | Sim's `/snow/change` table reader |
| ServiceNow Incident Module | Sim's `/snow/incident` table reader |
| Shared maintenance mailbox | Sim seeds a YAML; no actual mailbox |
| EP catalog API | Sim's `/ep/catalog` returning the hand-curated catalog |
| Cisco NSO REST | Sim's `/nso/restconf` returning canned device-state responses |
| Cisco vManage REST | Sim's `/vmanage/api` returning canned SD-WAN state |
| SNMP devices | Sim's device-state derived from synthesized topology |
| NetConf devices | Same |
| EP outbound webhook receiver | Sim sink at `/ep/webhooks/*` that just logs payload |

In v3 each row's stub is replaced by the real URL. **Adapter code stays the same.**

#### D. Out of scope — deliberately not modelled

| Domain | Why excluded |
|---|---|
| 5G core network (AMF/SMF/UPF/NSSF/etc.) | Out of EP team's scope. EP doesn't sell 5G core. |
| ROADM optical internals (wavelengths, signal paths) | Too low-level for service-layer reasoning. Optical kept as link attribute only. |
| DNS, application-layer protocols | Not a network-ops concern for path/capacity. |
| Power, cooling, physical security | Out of scope for network-routing tool. |
| Multi-tenant isolation | v2 single-tenant Orange-internal. |
| Billing / invoicing | EP team owns commercial layer. |
| Customer-facing portal | Not customer-facing. |
| Encryption keys, TLS certs | Operational ops layer, not service layer. |
| Mobile RAN (radio access) | Out of scope. |
| IoT device fleet management | Not a service-ops concern. |
| Voice routing (SBC, codec negotiation) | Modelled as service class only, not internals. |
| Customer's internal LAN | Stops at customer's edge router. |

#### E. Known limitations of the synthesis

Honest list of where the data is thinner than real. Captured so future work knows where to invest more.

| Area | Limitation | When it matters |
|---|---|---|
| Latency distribution | Smooth function of distance + congestion. Real latency has more jitter and weird tail behaviour. | Latency-SLA-breach edge cases |
| Flap patterns | Random Poisson events. Real flaps cluster (one flaky port flaps many times in a row). | Reliability-projection tuning |
| Maintenance email format | Hand-written templates. Real carrier emails have wild format variation. | When v3 LLM email parser lands |
| Service classes | Static 4-class taxonomy. Real customers sometimes have custom classes per contract. | Edge contracts with bespoke SLA |
| Cloud Connect latency to peering | Assumed sub-10 ms. Real has dependency on specific peering point. | Cloud Connect feasibility precision |
| Customer revenue | Coarse formula (bandwidth × tier × duration). Real has discounts, bundles, riders. | Planning Agent ROI ranking |
| Multi-vendor compatibility | Sim assumes any vendor can interconnect cleanly. Real has known compatibility gaps. | Pre-Sales feasibility with mixed vendors |

#### F. Summary

| Bucket | What's in it | Purpose |
|---|---|---|
| **Synthesized** | topology, customers, services, history, events, tickets, maintenance | The fake but realistic world |
| **Assumed** | industry mixes, SLA thresholds, latency baselines, failure rates | Defaults applied uniformly |
| **Stubbed** | Splunk, ServiceNow, NSO, vManage, EP catalog endpoints | Connection points for v3 swap |
| **Out of scope** | 5G core, ROADM internals, DNS, billing, RAN | Deliberately not modelled |

---

### 0.1 Topology restructure (3 days)

#### Decisions to lock first
- **Footprint scope:** EMEA-heavy (Orange Business core market) + meaningful NA + APAC presence (mirrors real Orange Business 200+ country footprint at simulator scale).
- **Site count:** **~50 sites** (unchanged from current Netgraph).
  - Tier 1 backbone POPs: ~10 (Paris, London, Frankfurt, Amsterdam, Madrid, Stockholm, New York, San Francisco, Tokyo, Singapore).
  - Tier 2 metro POPs: ~32 across major EMEA + NA + APAC metros.
  - 5G/edge sites: dropped (out of EP scope).
  - DC sites: kept as a few specific POPs (Equinix peering points for Cloud Connect).
- **Device count:** **~3000 devices** (unchanged from current scale — meets Vincent's 500+ ask comfortably with headroom for 10K stress test).
- **Vendor mix (Orange-real, Huawei removed entirely):**
  - **Cisco**: ~63% (IOS-XR for backbone P/RR, IOS-XE for PE/CE, NCS series, Catalyst SD-WAN / Viptela for office-edge)
  - **Juniper**: ~20% (MX series PE routers in major metros, JunOS)
  - **Nokia**: ~17% (SR-OS, 7750 SR series for backbone)
  - **Ciena**: separate optical layer (DWDM), kept as link-attribute only (`optical_vendor: ciena`)
  - **Fortinet + Palo Alto**: firewall VNE deployments
  - **Huawei**: dropped entirely (per 2026-06-09 review — EU regulatory + simpler scope)
  - **Ericsson**: not in IP scope (was 5G core only — dropped with 5G)

#### What to remove
- 5G core (AMF / SMF / UPF / etc.). Not relevant to EP team's SD-WAN + Cloud Connect + Firewall focus.
- ROADM optical detail. Keep optical at a logical level (link with `optical_carrier: Ciena` tag) but don't simulate ROADM internals.
- Fault-catalogue-driven topology seeds. Replace with realistic-traffic-driven seeds.

#### What to add per link
| Attribute | Why | Where in code |
|---|---|---|
| `capacity_gbps` | Math primitive. Already mostly there. | `:CONNECTED_TO` Neo4j edge |
| `latency_ms` | Required for Path Agent + Feasibility (A1 from parity) | `:CONNECTED_TO` edge |
| `carrier_id` | Which upstream carrier owns the underlying transport (Telia, Lumen, Orange Cable, Cogent…). Needed for SLA root-cause attribution. | `:CONNECTED_TO` edge |
| `cost_band` | Coarse cost tier (low / mid / high). Used by Planning Agent for upgrade ROI ranking. | `:CONNECTED_TO` edge |
| `provisioning_class` | bottleneck / healthy / over_provisioned (A3 from parity). Computed at read time. | derived |
| `reliability_3m_pct` | Reliability score (A4 from parity). Derived. | derived |

#### What to add per device
| Attribute | Why |
|---|---|
| `vendor_controller` | Which controller (NSO / vManage / direct) we'd push via in v3 |
| `management_role` | Whether NAPI-Write can touch it (in-scope) or read-only (out-of-scope) |

#### Files touched
- `src/sim/topology_builder.py` — main generator
- `src/sim/sites.py` — POP definitions
- `src/twin/store/neo4j_client.py` — add new fields to read endpoints
- New: `data/topology_seed_v2.yaml` — explicit POP + link definitions (not random)

#### Exit criteria
- ~500–800 devices generate.
- `GET /twin/topology/devices` returns devices with all new attributes.
- `GET /twin/topology/links` returns links with capacity + latency + carrier + cost_band.
- Topology renders in existing Cytoscape canvas without errors.
- Smoke test confirms ≤200 ms p95 read latency.

---

### 0.2 Catalog (products + POPs + carriers) (2 days)

EP team needs Netgraph to know what's sellable where. Catalog model.

#### Decisions to lock first

**Product scope — match real Orange Business portfolio:**
- **Flexible SD-WAN** (3 tiers: Standard / Business / Premium)
- **Business VPN** (MPLS L3VPN — Orange's flagship enterprise service)
- **Cloud Connect** (AWS / Azure / GCP / Oracle / Alibaba)
- **Managed Firewall / VNE** (Cisco / Palo Alto / Fortinet)
- **Transport bandwidth** (10G / 100G / 200G / 400G dark fibre or wavelength)
- **Business Talk** (managed voice / SIP trunking — minimal modelling, just exists)

**Carriers — real Orange Business upstream mix (8 named):**
- **Orange Backbone** (Orange's own global IP network — primary)
- **Telia / Arelion** (Swedish carrier-of-carriers, global)
- **Lumen** (formerly CenturyLink / Level 3 — global)
- **Cogent** (US-heavy, Tier-1 backbone)
- **NTT** (NTT Communications — strong APAC + global)
- **Tata Communications** (strong APAC + India + global)
- **Telxius** (Telefónica's wholesale arm — strong LatAm + EMEA)
- **Sparkle** (Telecom Italia's wholesale arm — Mediterranean + global)

Each carrier has: regions covered, capacity classes, latency class, contract SLA target, monthly cost band per Gbps.

#### What to build
- `data/catalog_seed_v2.yaml` — products + their POP eligibility + vendor/carrier dependencies + price bands + lead times.
- `src/twin/store/catalog.py` — reader.
- Routes `GET /twin/catalog/products`, `GET /twin/catalog/pops`, `GET /twin/catalog/carriers`.

#### Schema
```yaml
products:
  - id: sdwan_premium
    kind: sd_wan
    vendor_options: [cisco_viptela, versa]
    pop_eligibility: [PAR, LON, FRA, AMS, MAD, MIL, STO]
    capacity_grid:
      - tier: 10mbps
        price_band: low
        lead_days: 3
      - tier: 100mbps
        price_band: mid
        lead_days: 5
      - tier: 1gbps
        price_band: high
        lead_days: 10
    carrier_dependencies: [orange, telia]

  - id: cloud_connect_aws
    kind: cloud_connect
    cloud_endpoint: AWS
    pop_eligibility: [PAR, FRA, LON, AMS]
    capacity_grid:
      - tier: 1gbps
        price_band: mid
        lead_days: 7
      - tier: 10gbps
        price_band: high
        lead_days: 14
    aws_regions: [eu-west-1, eu-central-1, eu-west-3]

carriers:
  - id: telia
    name: Telia Carrier
    regions: [EMEA, NA]
    sla_target_uptime_pct: 99.95

pops:
  - id: PAR
    city: Paris
    country: FR
    region: EMEA
    tier: 1
    cloud_zones_reachable: [aws_eu_west_3, azure_france_central]
    products_available: [sdwan_premium, cloud_connect_aws, firewall_palo_alto, transport_400g]
```

#### Exit criteria
- Catalog loads at sim boot.
- Catalog endpoints return data.
- Feasibility Agent (later) can answer "is Palo Alto VNE available at MAD POP?" from catalog alone.

---

### 0.3 Customer base — proper, not vague (3 days)

Today: ~1800 customers, mostly random. EP team can't reason about random.

#### Strategy: tiered with named anchors

- **~50 named anchor customers** — realistic enterprise profiles, used in demos and tests. Industry + size + tier specified. Hand-curated to reflect plausible Orange Business customer book. **Visible in all UI surfaces.**
- **~1750 background customers** — generated, but with realistic distribution by industry and tier. Match scale of current sim (~1800) so impact analysis at scale is non-trivial. **NOT visible in UI — internal noise only.** UI filters surface anchors-only by default; backgrounds inform aggregate math (sellable BW, impact analysis, upgrade roadmap) without cluttering EP team's workspace.
- Total: **~1800 customers (unchanged from current scale).** 50 anchors visible / 1750 backgrounds invisible.

#### Anchor customer profiles

50 named anchors. All synthetic names. Profiles chosen to mirror plausible Orange Business book.

**Each anchor carries full synthesized data:**

- **Contract details** (synthesized):
  - `contract_start_date`, `contract_end_date`, `auto_renewal_terms`, `expansion_clauses`, `right_to_renegotiate`, `renewal_alert_days_before` (e.g. 90)
  - `currency`: EUR / USD / GBP / SGD / JPY based on customer headquarters region

- **Relationship health** (synthesized):
  - `nps_score_q1_to_q4` (rolling 4-quarter trend)
  - `tickets_raised_last_quarter`, `tickets_trend` (up/flat/down)
  - `sla_credits_triggered_last_12mo` (count + cumulative € amount)
  - `recent_escalations` (count to account director or above)
  - `payment_status` (current / 30d / 60d / dispute)
  - `expansion_signals` (RFPs, account growth, new sites added)
  - `churn_risk_score` (Low / Medium / High, derived from above signals)

- **Custom SLA riders** per anchor (synthesized realistic exceptions):
  - `credit_multiplier` (some contracts have 2x or 3x credit clauses)
  - `force_majeure_definition` (per-contract variation)
  - `dispute_window_days` (typically 30, sometimes 60)
  - `excluded_event_types` (planned work, customer-caused outage, third-party cable cut)

Example anchors (full list lives in `data/customers_seed_v2.yaml`):

| Anchor | Industry | Tier | Footprint | Key products |
|---|---|---|---|---|
| Auralis Bank | Banking | Premium | 14 EU + 3 US sites | Business VPN Premium + Cloud Connect AWS + Palo Alto FW |
| MetroCart Retail | Retail | Business | 80 EU sites | Flexible SD-WAN Business + dual Cloud Connect Azure |
| ContentFlux | Media / CDN | Business | 6 hub sites | High-bandwidth transport + AWS Direct Connect |
| O2-Telefonica EU | Telecom peer | Premium | inter-carrier link | 100G transport bandwidth, IP transit |
| EuroPharma Group | Pharma | Premium | 22 EU + 4 APAC | Business VPN Premium + GDPR EU-only routing constraint |
| Nordic AutoMakers | Manufacturing | Business | 6 EU plants + 4 APAC plants | SD-WAN Business + Cloud Connect AWS |
| Praxis Legal LLP | Legal | Premium | 4 EU + 1 US sites | Premium SD-WAN + strict latency for HD video conf |
| SignalStartup AB | Tech | Standard | 1 EU site | Cloud Connect AWS Standard |
| EU Public Health Agency | Public Sector | Premium | 28 EU sites | Business VPN Premium + sovereign cloud constraint |
| GlobalShipping Lines | Logistics | Business | 12 ports + 3 HQ | SD-WAN Business + maritime VSAT failover |
| ArtisanBank | Banking | Business | 6 EU sites | Business VPN + Cloud Connect Azure |
| BioTech Innova | Pharma | Premium | 3 EU R&D + 1 NA | Business VPN Premium + AWS Cloud Connect |
| FreshFood Logistics | Logistics | Standard | 18 EU warehouses | SD-WAN Standard |
| MediaWatch Network | Media | Standard | 1 broadcast hub | Internet + small transport |
| BankCard Processing | Financial Services | Premium | dual EU sites + DR | Business VPN Premium + PCI-DSS constraints |
| ...40 more across Banking / Retail / Manufacturing / Pharma / Tech / Logistics / Public Sector / Media / Legal / Healthcare / Hospitality / Telecom peers |

Each anchor has:
- `customer_id`
- `name`
- `industry`
- `tier` (gold / silver / bronze)
- `home_region`
- `contract_value_eur_year`
- `relationship_age_years`
- Footprint references (which POPs they have services at)

#### Background customers (~1750)
Generated with industry + tier distribution matching realistic Orange Business EMEA-heavy book:

**Industry mix:**
- 35% Manufacturing / Logistics / Retail
- 18% Banking / Insurance / Financial Services
- 14% Tech / Media
- 10% Pharma / Healthcare
- 9% Public Sector / Government
- 7% Hospitality / Travel
- 4% Telecom peer (interconnect)
- 3% Legal / Professional Services

**Tier distribution (Orange's real commercial tiers):**
- 12% Premium (highest SLA, lowest credit threshold — banks, pharma, public sector core, premium SD-WAN)
- 48% Business (mainstream SD-WAN Business + Business VPN — most enterprises)
- 40% Standard (small/mid customers, best-effort or single-site)

#### Files touched
- `data/customers_seed_v2.yaml` — 50 anchors + generator params for ~1750 backgrounds
- `src/sim/bss_generator.py` — rewrite around seed file
- `src/twin/store/postgres_client.py` — extend customer schema with tier + industry + contract value + commercial_segment

#### Exit criteria
- ~1800 customers in Postgres.
- Each customer has industry, tier, footprint references.
- Anchor customers reproducible across sim restarts (seeded).
- TMF-629 endpoint returns the new shape.

---

### 0.4 Service inventory — each customer's services with class + SLA + path (3 days)

Customers are vague without their services. Services are vague without class, SLA, and which path they actually take.

#### Service classes — Orange Business standard four-class model

Orange Business markets four traffic classes (canonical to their Business VPN + SD-WAN portfolio):

| Class name (Orange marketing) | Internal code | DSCP mark | Use cases | Latency target | Loss target | Jitter target |
|---|---|---|---|---|---|---|
| **Real Time** | `real_time` | EF (46) / AF41 (34) | Voice, video conferencing, trading, real-time SCADA | 30 ms intra-EU / 100 ms intercontinental | 0.1% | 5 ms |
| **Critical Data** | `critical_data` | AF31 (26) / AF21 (18) | ERP, CRM, transactions, payments | 50 ms intra-EU / 150 ms intercontinental | 0.3% | 15 ms |
| **Standard** | `standard` | AF11 (10) | Web, email, file sharing | 100 ms intra-EU / 300 ms intercontinental | 1% | n/a |
| **Best Effort** | `best_effort` | DF (0) | Bulk backups, software updates, non-critical | no commit | no commit | n/a |

**Plus product-specific overlays** (apply on top of the four classes):

| Overlay class | Used by | Why it exists |
|---|---|---|
| `cloud_connect_premium` | Cloud Connect products | Private peering to AWS/Azure/GCP gets stricter latency to peering point (typically < 10 ms) |
| `business_talk_voice` | Managed voice service | Always EF + strict jitter, regardless of carrier path |
| `iot_telemetry` | IoT-specific products | High volume, very loss-tolerant, low priority |
| `regulatory_sovereign` | Public sector + sovereign | Hard data residency constraints + audit logging |

Total: 4 commercial classes + 4 overlay flavours = 8 effective taxonomies. Maps cleanly to Vincent's "CDN vs 5G" demo differentiation but with real Orange naming.

Lives in `data/service_classes.yaml` (rewrite of existing file).

#### Per-service metadata
Every service stored with the exact SLA shape Orange Business uses commercially:

```
service_id
customer_id
product_id              ← from catalog (e.g. business_vpn_premium, sdwan_flexible_business)
service_class           ← real_time / critical_data / standard / best_effort
overlay_class           ← cloud_connect_premium / business_talk_voice / iot_telemetry / regulatory_sovereign / null
commercial_tier         ← premium / business / standard (matches customer tier)
endpoint_a (POP)
endpoint_b (POP or cloud zone)
bandwidth_gbps

contracted_sla:
  availability_pct_monthly             ← 99.99 / 99.95 / 99.5 / no_commit
  mttr_business_hours                  ← 4 / 8 / 24 / next_business_day
  latency_ms_p95_intracontinental      ← 30 / 50 / 100 / no_commit
  latency_ms_p95_intercontinental      ← 100 / 150 / 300 / no_commit
  packet_loss_pct_monthly_max          ← 0.1 / 0.3 / 1.0 / no_commit
  jitter_ms_max                        ← 5 / 15 / no_commit / no_commit
  delivery_credit_pct_per_breach       ← variable per Orange tariff
  service_credit_cap_pct_monthly       ← typically 30% of monthly recurring charge

monthly_revenue_eur
activation_date
contract_end_date
contract_renewal_alert_days

service_path:           ← ordered interface list, refreshed on topology change
  - [device, interface]
  - [device, interface]
  - ...
```

#### SLA tier table (numbers pending tariff research)

Placeholder table below. **Validation step required before Phase 0.4 starts** — see §0.4.1 for sources to research. If we cannot find Orange-specific published numbers, the table is marked "industry benchmark" rather than claimed as Orange's.

| Tier | Availability | MTTR | Intra-EU latency p95 | Inter-cont latency p95 | Loss/mo max | Credit per 0.1% below | Credit cap |
|---|---|---|---|---|---|---|---|
| **Premium** | 99.99% | 4 BH | 30 ms (TBC) | 100 ms (TBC) | 0.1% | 5% MRC | 30% MRC |
| **Business** | 99.95% | 8 BH | 50 ms (TBC) | 150 ms (TBC) | 0.3% | 3% MRC | 25% MRC |
| **Standard** | 99.5% | 24 BH | 100 ms (TBC) | 300 ms (TBC) | 1.0% | 1% MRC | 15% MRC |
| **Best Effort** | no commit | NBD | no commit | no commit | no commit | n/a | n/a |

(MRC = Monthly Recurring Charge. BH = Business Hours. NBD = Next Business Day. TBC = to-be-confirmed in 0.4.1 research.)

#### 0.4.1 Tariff research task (0.5–1 day, runs before main 0.4 work)

Sources to consult before validating the table above:

| Source | What to extract |
|---|---|
| `orange-business.com/en/service-descriptions` (public PDFs) | Public SLA tier tables per product |
| Orange Business Master Service Agreement template (redacted public versions) | Standard credit math, exclusions, dispute windows |
| Business VPN service description | Class definitions, DSCP markings, latency commits |
| Flexible SD-WAN datasheet | Tier comparison, MTTR commitments |
| Cloud Connect service description | Peering point latency commits, region availability |
| EU regulatory tariff filings | Wholesale tariffs, interconnect terms |
| Gartner Magic Quadrant for Network Services | Industry benchmarks for context |
| Orange TMF Catalyst project publications | TMF-aligned catalog shapes |

Output: `data/sla_tariffs_v2.yaml` with validated numbers + cited sources per row.

#### 0.4.2 SLA credit math engine

Simple "% per 0.1% below uptime" is too thin. Build a credit calculation engine that handles real Orange tariff complexity.

**Enhancements:**

| Enhancement | Why |
|---|---|
| Per-incident credit (separate from monthly cumulative) | Big outages get bigger credits; small flaps don't pile up to undeserved credit |
| First-hour vs subsequent-hour rates | Real tariffs pay more for first hour (urgency acknowledgment) |
| Force majeure exclusion | Natural disasters, third-party cable cuts excluded |
| Customer-caused exclusion | Customer's own site outage excluded |
| Maintenance window exclusion | Already in scope, formalized |
| Per-service-class credit weighting | Real-Time class costs more to credit than Best Effort |
| Customer-specific multiplier | Some contracts have 2x or 3x credit riders |
| Monthly cumulative cap | Hard cap (e.g. 30% MRC) regardless of incident count |
| Annual cumulative cap | Hard cap (e.g. 50% annual recurring) for repeat-offender services |
| Re-credit rule | Same root-cause outage within 24h = one incident, not two |
| Credit burn-down | Credits apply to next invoice automatically; balance tracked |
| Credit dispute window | Customer has X days to claim before forfeit (typically 30) |
| Per-product-line credit pool | Multi-product customer — Cloud Connect credit doesn't pay SD-WAN incident |

**Suggested algorithm:**
```
calc_credit(incident, customer_contract):
    if incident.in_maintenance_window: return 0
    if incident.cause in customer_contract.exclusions: return 0

    duration = incident.end - incident.start
    first_hour_pct = customer_contract.first_hour_rate * min(duration, 60min)
    sub_hour_pct = customer_contract.subsequent_rate * max(duration - 60min, 0)

    class_multiplier = customer_contract.class_credit_weight[service.class]
    customer_multiplier = customer_contract.credit_multiplier or 1.0

    credit_pct = (first_hour_pct + sub_hour_pct) * class_multiplier * customer_multiplier
    credit_pct = min(credit_pct, customer_contract.monthly_cap)
    credit_pct = min(credit_pct, customer_contract.remaining_monthly_budget)
    credit_pct = min(credit_pct, customer_contract.annual_cap - customer_contract.annual_burn)

    return credit_pct * service.monthly_recurring_charge
```

Lives in `src/twin/sla/credit_engine.py`.

#### 0.4.3 Multi-currency support (0.5 day)

EMEA quotes EUR. NA quotes USD. APAC quotes SGD / JPY / AUD. UK quotes GBP.

Pricing values are **synthetic placeholders** (real Orange tariff engine deferred to v3 per #1 — no real data), but the multi-currency display layer is in v2.

- Catalog stores synthetic prices in EUR base.
- FX table: `data/fx_rates.yaml` with a static snapshot (real daily updates deferred).
- Per-customer `currency` field determines output currency.
- Conversion happens at quote-display time.
- Output shows both customer currency + EUR base.

#### 0.4.4 Tax — flat 5% placeholder (0.5 day)

Apply flat **5% tax** to all quoted amounts in v2. Per 2026-06-09 decision #20: 5% now, real per-jurisdiction VAT / sales-tax / withholding-tax → future scope.

Quote output shows: subtotal + 5% tax (placeholder) + total.

#### Service generation rules
- Each Gold customer: 5–20 services across multiple classes.
- Each Silver: 2–8 services.
- Each Bronze: 1–3 services.
- Industry weights: Banking gets more `cloud_connect_premium`; Media gets `media_burst`; Telecom peers get `enterprise_realtime` 5G backhaul.

#### Service-to-path attachment
Critical: every service has a real path through the topology, not "it's on the network somewhere."

Algorithm:
1. For each service, find shortest path between endpoints honoring constraints (latency, vendor, carrier).
2. Persist ordered interface list on service.
3. Refresh on topology change (link goes down, etc.).

#### Files touched
- `data/service_classes.yaml` — rewrite
- `src/sim/bss_generator.py` — service generator
- `src/twin/store/postgres_client.py` — service schema
- `src/twin/store/service_path.py` — new — path attachment + refresh logic

#### Exit criteria
- ~500 services across 180 customers.
- Every service has a real path through topology.
- TMF-638 endpoint returns the new shape including service_class + contracted_sla + service_path.
- Query "what services traverse link X?" returns deterministic result.

---

### 0.4.5 Bundle research + catalog (0.5 day research + 0.5 day model)

Real Orange Business sells bundles. Single-product feasibility misses opportunities like "Cloud Connect + Managed Firewall together saves 15%."

#### Bundles to research

| Bundle (research required) | Likely contents | Source to verify |
|---|---|---|
| **Business Booster** | SD-WAN + Cloud Connect + Managed Security | orange-business.com solutions pages |
| **Internet Premium Bundle** | Business Internet + Managed Firewall + DDoS Protection | service descriptions |
| **Workplace Together** | Voice + Collaboration + Connectivity | digital workplace pages |
| **Digital Workplace Suite** | Bundled productivity + connectivity + voice | enterprise solutions |
| **SD-WAN + Security** | Flexible SD-WAN + Managed Firewall VNE | SD-WAN datasheet |
| **Cloud Connect + Firewall** | Cloud Connect + Managed Firewall co-activation | Cloud Connect page |
| **Multi-cloud Connect Pack** | Cloud Connect to 2+ providers at discount | Cloud Connect tier comparison |

Output: `data/bundles_v2.yaml` with 4–6 plausible bundles, each declaring:
- product list
- discount % or fixed price reduction
- co-activation requirements (which products must be sold together)
- minimum contract term
- combinable / not-combinable with other bundles

#### Where bundles fit in Feasibility Agent

When a single-product quote exceeds customer's stated budget, agent automatically tries:
1. Try the requested single product → infeasible at budget.
2. Check catalog: which bundles include the requested product?
3. For each candidate bundle, compute feasibility + bundle-discounted price.
4. Return ranked alternatives: "Cloud Connect alone €X (above budget), Cloud Connect + Firewall bundle €Y (within budget, 15% off)."

---

### 0.4.6 Jurisdictions + data residency catalog (1 day)

EuroPharma's EU-only constraint was implied — needs to be formal. Real customers in regulated industries have strict data residency requirements that affect which paths and carriers are eligible.

#### Jurisdictions to model

Comprehensive coverage:

| Region | Jurisdictions | Why |
|---|---|---|
| EU | GDPR (all 27 EU states + EEA) | Most common European constraint |
| EU sovereign | French SecNumCloud, German C5, Italian ACN, Spanish ENS | Public sector + regulated industries |
| UK | UK GDPR + Data Protection Act 2018 | Post-Brexit isolation |
| US | HIPAA (healthcare), FedRAMP (federal), CCPA (California) | US enterprise + public sector |
| US sovereign | ITAR (defense), FISMA, FBI CJIS | Defense + law enforcement |
| APAC | Singapore PDPA, Japan APPI, Korea PIPA, Australia Privacy Act | Local data sovereignty |
| China | PIPL + Cybersecurity Law + Data Security Law | Mandatory data localization |
| Russia | Federal Law 242-FZ (data localization) | Personal data must stay in-country |
| Middle East | UAE Federal Data Protection Law, KSA PDPL | Regional data residency |
| LATAM | Brazil LGPD, Argentina PDPA, Mexico LFPDPPP | Regional privacy regimes |
| Financial sector specific | PCI-DSS (payments), Basel III (banking) | Cross-jurisdictional compliance |
| Healthcare specific | HIPAA (US), GDPR + national addenda (EU) | PHI handling |
| Schrems II ruling | EU-to-US data transfer constraint | Affects US cloud peering for EU customers |

#### Per-jurisdiction catalog entry

```yaml
jurisdictions:
  - id: gdpr_eu
    name: GDPR + EEA
    countries: [AT, BE, BG, CY, CZ, DE, DK, EE, ES, FI, FR, GR, HR, HU, IE, IT, LT, LU, LV, MT, NL, PL, PT, RO, SE, SI, SK, IS, LI, NO]
    eligible_carriers: [orange, telia, sparkle, telxius]
    eligible_pops: [PAR, LON, FRA, AMS, MAD, MIL, STO, BRU, VIE, CPH, OSL]
    excluded_paths: any path transiting non-EU/EEA territory
    excluded_cloud_zones: [aws_us_*, azure_us_*, gcp_us_*]
    notes: Schrems II ruling — US-bound encrypted traffic also restricted

  - id: french_secnumcloud
    name: French SecNumCloud Sovereign
    countries: [FR]
    eligible_carriers: [orange]
    eligible_pops: [PAR, MRS, LYS]  # only French POPs
    excluded_paths: any non-FR
    excluded_cloud_zones: [all non-French sovereign zones]
```

#### Where jurisdictions fit in Feasibility Agent

Customer constraint "GDPR EU-only" → solver reads jurisdiction `gdpr_eu` → filters carriers / POPs / cloud zones before path search.

If no path satisfies all jurisdictions → infeasible with specific reason cited.

Lives in `data/jurisdictions_v2.yaml` + `src/twin/store/jurisdictions.py`.

---

### 0.4.7 Order workflow handoff — **FUTURE SCOPE** (deferred from v2)

Per 2026-06-09 decision: deferred to v3.

Sketch for future: EP analyst clicks "Convert to Order" → TMF-641 Service Ordering Management payload → POST to EP catalog order endpoint → status polling. Hand-off-and-walk-away principle. v2 stops at quote acceptance; "ordering" happens outside Netgraph.

---

### 0.4.8 Quote artifact — downloadable PDF (1 day)

Quote needs to be a downloadable artifact, not just chat Markdown.

Pricing values are synthetic placeholders in v2 (real Orange tariff engine deferred to v3 per #1), but the PDF generator + artifact storage are in v2.

#### What gets generated

PDF per accepted quote with:
- Orange Business branded header
- Customer details
- Product line items with descriptions
- Per-line: capacity, carrier, term, synthetic monthly + one-time + total
- Sub-total + 5% tax (placeholder) + grand total in customer currency
- Validity period (typically 30 days from generation)
- Standard terms-and-conditions page (boilerplate)
- Solver proof object embedded as appendix (for internal audit)
- "DRAFT — synthetic pricing" watermark in v2 (removed when v3 real pricing engine arrives)
- Generated timestamp + Netgraph version

#### Implementation

- Python `weasyprint` or `reportlab` for PDF rendering.
- HTML/CSS template per product family + bundled product.
- Storage: `data/quotes/{quote_id}.pdf` initially; v3 pushes to Salesforce/SharePoint per #2.

Lives in `src/twin/quotes/pdf_generator.py`.

---

### 0.4.9 Operator role — unified to EP-only (per 2026-06-09 decision)

Earlier draft had "operator approves" split between EP team (business view) and NOC team (technical push). **Reverted: a single operator role under EP team holds both authorities.**

- The EP operator sees mitigation proposals on Post-Sales board.
- EP operator clicks **Approve** → NAPI-Write pushes the change via NSO / vManage / direct.
- NOC team gets notified asynchronously (read-only stream of executed actions) for awareness.
- HITL approval token issued to the EP operator's user-ID. Audit logs the EP operator as actor.

**Why:** simpler permission model, faster mitigation (no two-team back-and-forth), single audit trail. EP team carries full accountability for the customer impact, so they hold the trigger.

This reverses the EP-analyst-critique #7 distinction. Architecture doc §10.3 + §14 to be updated to match.

---

### 0.4.10 Persistent workspace conversation cycle (1 day)

EP deal cycles last weeks. Single-session chat memory doesn't work. Move to **DealWorkspace** model.

#### Data model

```
DealWorkspace
  id
  name (e.g. "Auralis Bank Q3 SD-WAN Expansion")
  customer_id (link to anchor customer)
  status: draft / in_review / approved / sent / won / lost
  created_by, created_at
  contributors: [user_id, ...]
  conversations: [chat_thread_id, ...]
  artifacts:
    - quote_pdf_v1.pdf
    - feasibility_runs_v1.json
    - what_if_scenarios_v1.json
    - ...
  audit_log: [{actor, action, timestamp, diff}, ...]
  versions: every major change snapshots the workspace state
```

#### Behaviour

- Each chat thread attaches to a DealWorkspace, not just user-session.
- Multiple EP team members can contribute to one workspace.
- When a new contributor joins, they see full conversation history.
- Search: "find all conversations about Auralis Cloud Connect" returns matched workspaces.
- Versioning: each major change snapshots state for diff/rollback.
- Audit: every action logged (who proposed quote, who edited what-if, who approved).

#### Implementation

- Postgres-backed `deal_workspaces` table.
- Conversation history stored in workspace, not per-user-session.
- UI sidebar lists active workspaces per analyst.
- EP analyst lands on most-recent workspace at login.

Lives in `src/twin/workspaces/` + UI `ui/src/components/workspaces/`.

---

### 0.4.11 Adapter principle clarification — EP team's own systems

Original principle §2.1 said "adapter-only, never write to other systems." **Refined:**

- **Network team's systems** (Splunk, ServiceNow, NSO, vManage): **read-only.** Unchanged.
- **EP team's own systems** (catalog, future Salesforce / CRM): **write allowed in principle.** EP team owns these; we're not asking another team to absorb our writes.

v2 v3 scope:
- v2: writes to sim's EP catalog stub only (PDF artifacts, future order payloads).
- v3 Salesforce / CRM write integration: future scope per #2 decision.

Architecture doc §2.1 principle to be updated.

---

### 0.5 Historical data synthesis (counter histories, downtime) (3 days, extended)

Solver needs trend data, not just instantaneous snapshots. Vincent's "based on current load, not empty network" ask.

#### What to synthesize
- **Per-device counter history**: **180 days** (6 months) of bps, packet rate, error rate, queue depth, CPU, memory at **5-min granularity**. Larger window = better trend detection, better Planning Agent forecasts, better reliability projection.
- **Per-link downtime accumulator**: rolling 30-day + 90-day + 180-day downtime in seconds (matches industry-standard 3 reporting windows).
- **Per-link latency history**: 180-day p50/p95/p99 latency at hourly granularity.
- **Load patterns** (realistic enterprise traffic shaping):
  - **Weekly cycle**: weekday peaks, weekend drop to ~30% baseline.
  - **Daily cycle**: business-hours peak 08:00–19:00 local time per region, overnight dips.
  - **Holiday flat zones**: Christmas/New Year (Dec 22–Jan 5), August EMEA holiday (~50% drop), regional public holidays.
  - **Industry-specific spikes**:
    - Retail: Black Friday + Boxing Day + back-to-school
    - Banking: month-end + quarter-end batch processing
    - Manufacturing: shift transitions (06:00, 14:00, 22:00)
    - Media: prime-time evenings + sports events
    - Pharma: clinical-trial reporting cycles
  - **Random network events**: flap patterns on ~5% of links, periodic CPU spikes during NetFlow export, BGP convergence events.
- **Reliability variation per link**: ~5% flaky links (multiple flaps/30d), ~10% borderline (1–2 flaps), 85% stable.

#### Storage estimate
- 3000 devices × 5 counters × (180d × 24h × 12samples/h) = ~78M rows for counter history. Postgres + pgvector partitioned by day handles easily.
- ~5500 links × hourly latency × 180d = ~24M rows.

#### Files touched
- `src/sim/telemetry/counter_drift.py` — overhaul: realistic per-class load profiles + business-hour shaping + industry-specific spike injection
- `src/sim/telemetry/historian_seed.py` — new — pre-populate 180 days of history at sim boot (one-time, ~10 minutes)
- `src/twin/store/historian.py` — extend read endpoints with 30/90/180-day window selectors

#### Exit criteria
- `GET /twin/historian/device/{name}/counter/utilization?window=180d` returns 6-month data.
- Load curves show realistic weekly + daily + holiday shape (smoke test plots).
- Industry-specific spike patterns visible on customer-segment dashboards.
- Downtime accumulator on flaky links shows non-zero, stable links show near-zero.

#### Files touched
- `src/sim/telemetry/counter_drift.py` — overhaul: realistic per-class load profiles + business hour shaping
- `src/sim/telemetry/historian_seed.py` — new — pre-populate 90 days of history at sim boot
- `src/twin/store/historian.py` — read endpoint for solver consumption

#### Exit criteria
- `GET /twin/historian/device/{name}/counter/utilization?window=30d` returns 90-day data.
- Load curves show realistic weekly + daily shape (smoke test plots).
- Downtime accumulator on flaky links shows non-zero, stable links show near-zero.

---

### 0.6 Splunk event seed templates (2 days, expanded)

Sim plays Splunk in v2. Splunk Adapter needs to consume realistic event shapes from sim before any real Splunk integration.

#### What real Splunk events look like in telecom Splunk deployments

Splunk events are tagged with `sourcetype` (which kind of system emitted them) and `source` (the device or origin). Telecom deployments typically have these sourcetypes:

| Sourcetype | What it carries | Examples |
|---|---|---|
| `cisco:ios:syslog` | Cisco router syslog | `%BGP-5-ADJCHANGE`, `%LINK-3-UPDOWN` |
| `cisco:iosxr:syslog` | Cisco backbone router syslog | `%ROUTING-BGP-5-ADJCHANGE_DETAIL`, `%ISIS-4-ADJCHANGE` |
| `juniper:junos:syslog` | Juniper router syslog | `RPD_BGP_NEIGHBOR_STATE_CHANGED` |
| `nokia:sros:syslog` | Nokia router syslog | `bgp peer state change` |
| `snmp:trap` | SNMP traps from any device | linkDown, linkUp, bgpBackwardTransition |
| `cisco:nxos:eem` | Embedded Event Manager scripts firing | preset health checks |
| `vendor:vmanage:event` | Cisco SD-WAN controller events | BFD session state, tunnel up/down |
| `splunk:itsi:notable` | Splunk ITSI correlation notable events | composite multi-event alerts |
| `synthetic_monitoring` | Splunk SE / Catchpoint / ThousandEyes | TWAMP latency breach, packet loss breach |
| `change_management:notable` | Linked to ServiceNow CRs | maintenance windows fired |
| `ticket:servicenow` | Tickets ingested into Splunk | incident lifecycle events |

#### ~40 named templates to build

**Routing protocol events**
1. `BGP_NEIGHBOR_DOWN` (cisco:iosxr:syslog) — `%ROUTING-BGP-5-ADJCHANGE_DETAIL: neighbor x.x.x.x Down — Connection collision`
2. `BGP_NEIGHBOR_UP`
3. `ISIS_ADJACENCY_DOWN` (cisco:iosxr:syslog)
4. `ISIS_ADJACENCY_UP`
5. `OSPF_NEIGHBOR_DOWN`
6. `OSPF_NEIGHBOR_UP`
7. `LDP_NEIGHBOR_LOST`
8. `BGP_ROUTE_LIMIT_REACHED`

**Interface events**
9. `INTERFACE_DOWN` (cisco:ios:syslog) — `%LINK-3-UPDOWN: Interface … changed state to down`
10. `INTERFACE_UP`
11. `INTERFACE_FLAPPING` — flap-rate exceeds threshold
12. `LINEPROTO_DOWN`
13. `LACP_BUNDLE_DEGRADED` — LAG member down
14. `LACP_BUNDLE_DOWN`

**Optical / transport events**
15. `OPTICAL_LOW_RX_POWER` (snmp:trap)
16. `OPTICAL_HIGH_TEMPERATURE`
17. `OPTICAL_LASER_FAULT`
18. `MPLS_LSP_DOWN`
19. `MPLS_FRR_ACTIVATED`
20. `BFD_SESSION_DOWN`

**SR / FlexAlgo events** (low priority — only if SR data lands)
21. `SR_POLICY_DOWN`
22. `TI_LFA_BACKUP_INVALID`

**Hardware / system events**
23. `DEVICE_REBOOT_UNPLANNED` (snmp:trap)
24. `CPU_THRESHOLD_EXCEEDED`
25. `MEMORY_THRESHOLD_EXCEEDED`
26. `TEMPERATURE_HIGH`
27. `POWER_SUPPLY_FAIL`
28. `FAN_FAIL`
29. `LICENSE_EXPIRY_WARNING`

**SD-WAN events (vendor:vmanage:event)**
30. `VMANAGE_TUNNEL_DOWN`
31. `VMANAGE_BFD_DOWN`
32. `VMANAGE_DEVICE_UNREACHABLE`
33. `VMANAGE_APP_PERFORMANCE_DEGRADED`

**Synthetic monitoring / SLA breaches (synthetic_monitoring)**
34. `LATENCY_SLO_BREACH` — TWAMP/ICMP probe > contracted threshold
35. `PACKET_LOSS_SLO_BREACH`
36. `JITTER_SLO_BREACH`
37. `AVAILABILITY_SLO_AT_RISK` — uptime ticker approaching breach

**Correlation / ITSI (splunk:itsi:notable)**
38. `MULTI_SITE_DEGRADATION` — correlated impact across 3+ sites
39. `CARRIER_PATH_DEGRADATION` — sub-carrier issues affecting multiple links

**Service / customer-impact** (synthetic)
40. `CUSTOMER_SERVICE_DEGRADED` — our health prober's "this customer's service is hurting" event

#### Event JSON shape (Splunk HTTP Event Collector / HEC)

```json
{
  "time": 1717842180,
  "host": "PAR-CORE-01",
  "source": "PAR-CORE-01",
  "sourcetype": "cisco:iosxr:syslog",
  "index": "network",
  "event": {
    "severity": "warning",
    "facility": "ROUTING-BGP",
    "code": "ADJCHANGE_DETAIL",
    "message": "neighbor 10.20.30.40 Down — Connection collision",
    "neighbor_ip": "10.20.30.40",
    "vrf": "default",
    "previous_state": "Established",
    "new_state": "Idle",
    "duration_established_seconds": 86412
  }
}
```

#### Files touched
- `data/splunk_event_templates.yaml` — new — 40 templates with parameter slots
- `src/sim/splunk_emitter.py` — new — picks templates + parameters + sends via HEC-shape POSTs to Splunk Adapter
- `src/splunk_adapter/main.py` — scaffold receiver (Phase 1 fleshes out normalisation)

#### Exit criteria
- Sim emits 5–10 events/min under no-fault baseline (drift events).
- Spike to 50–100 events/min during simulated faults (when injection added for dev/test).
- Every event validates against Splunk HEC JSON schema.
- Sourcetype distribution matches the table above.
- Splunk Adapter receives + acks at `POST /splunk/alert`.

---

### 0.7 Maintenance window seed data (1 day)

Maintenance-aware everywhere requires realistic maintenance windows in the system from day 1.

#### What to build
- Seed file: ~20 future maintenance windows across the topology.
  - Mix of carrier-driven (single link, 4-hour window, off-hours).
  - Mix of vendor-driven (single device firmware upgrade).
  - Mix of POP-wide (planned datacenter work, longer windows).
- Maintenance store reader endpoints already designed in architecture doc §6.5.

#### Files touched
- `data/maintenance_seed_v2.yaml` — new
- `src/twin/store/maintenance.py` — reader
- `src/sim/routes/maintenance.py` — sim stub for v2

#### Exit criteria
- `GET /twin/maintenance/active` returns currently-active windows.
- `GET /twin/maintenance/upcoming` returns next 7 days.
- Fault check during a maintenance window correctly returns MAINTENANCE state (not real fault).

---

### 0.8 Phase 0 wrap

End of Phase 0:
- Twin contains realistic topology, named customers, real services with paths, 90 days of history, splunk event firehose, maintenance windows.
- No agents touched. No solver written. No UI changes.
- Every downstream phase can now build on **real-looking data**, not random.

**Phase 0 effort:** 12–16 dev-days = ~3 calendar weeks single-dev.

---

## Round-5 design fold-ins (2026-06-09) — cross-cutting invariants

The Round-5 OBS critique flagged several cross-cutting concerns that block production deployment regardless of phase. They are recorded here so every phase below inherits them as invariants, not afterthoughts.

**CC-1 — LLM hosting / data residency.** Customer contract data (anchor MRC, SLA breaches, etc.) must never reach a default-Anthropic/default-OpenAI US endpoint — Schrems II violation. Acceptable hosts: Orange Bot, EU-region cloud LLM (e.g. Azure OpenAI EU), on-prem inference. The LiteLLM swap layer must enforce this — config-driven, never the default. Applies to Phases 3, 4, 5.

**CC-2 — OBS identity / SSO.** Microsoft Entra ID federation for the EP Team Console. Token claims drive group-based authz (Pre-Sales / Post-Sales / Planning roles distinct from approval authority). No generic-auth fallback. Applies to Phase 4.

**CC-3 — Network-team handover.** Any NAPI-Write change touching P or RR routers needs Network team pre-approval, not just notification. The "EP triggers, NOC observes" model from earlier rounds is incomplete — Network team is a third pre-approval gate alongside HITL and SNOW. Applies to Phase 4.

**CC-4 — Regulatory reporting (ARCEP / OFCOM / BNetzA).** Telco-grade services have quarterly availability reporting obligations. Any NAPI-Write affecting availability must feed the regulator report. Applies to Phase 4 + 5.

**CC-5 — Multi-domain control plane.** NAPI-Write must orchestrate across IP (NSO), transport/optical, security (FW), SD-WAN controllers — NSO alone does not span them. Cross-domain mitigation (e.g. optical wavelength reassignment to relieve IP-layer pressure) needs a multi-controller execution graph. Applies to Phase 4.

**CC-6 — Degraded-mode operation.** Per-subsystem failure mode + fallback must be defined explicitly:
- Splunk down → Twin uses cached state, marks events as stale, alerts EP team
- NSO unreachable → NAPI-Write refuses managed-Cisco pushes, allows direct-NETCONF
- LLM endpoint timeout → agent abstains, surface partial solver-only output
- Postgres down → read from in-memory cache, refuse writes
- Health Prober down → service status stays at last-known until cleared

Applies to all phases.

**CC-7 — Customer-data-egress controls.** Conversation history, LLM logs, fine-tuning data path — explicit data-handling matrix. No customer contract data in LLM training corpora. Applies to Phases 3, 5.

**CC-8 — Tenancy from day 1.** All Twin schema carries `tenant_id` column even though v2 is single-tenant Orange. Avoids re-architecture if v3+ ships co-branded variants. Already-shipped Phase-0 schemas to be back-filled with `tenant_id = 'orange'` default in Phase 1. Applies to all phases.

## Phase 1 — Adapters (3–4 days)

Build the read pipes from the data sources synthesized in Phase 0. Every adapter is a thin layer between sim (v2) or real systems (v3) and Twin.

### Round-5 design acceptance criteria — Phase 1

These must be satisfied when implementing 1.1, 1.2, 1.3. Each row is a real OBS-operational gap the v3 swap will hit otherwise.

**1.1 Splunk Adapter must satisfy:**
- **Distinct ITSI notable handling** — separate normaliser path for `splunk:itsi:notable` sourcetype; do not treat as raw event. Episodes collapse thousands of underlying events into one composite; ingesting as raw doubles correlation work.
- **SOAR / Phantom sourcetype recognised** — distinct sourcetype tag, even if pipeline shape is shared.
- **Tiered dedup window** — replace single 30s window with: 5min same-port, 1hr same-device, until-clear at site-level. Matches NOC flap-suppression pattern.
- **Bounded async queue between receiver and processor** — back-pressure visible via overflow telemetry. (Kafka/Pulsar deferred — see deferrals section.)
- **HMAC validation on inbound webhook** — shared secret + replay-window enforcement. Webhook URL is not a sufficient secret on its own.

**1.2 NAPI-Read must satisfy:**
- **BGP-LS as primary backbone topology source** (RFC 7752, single collector listener). Per-device polling as fallback only.
- **gNMI dial-out / gRPC streaming path** for real-time counters — driver abstraction must allow it even if v2 starts with poll.
- **Per-query-type latency budgets**, not a single `<100ms` target. Sub-second for `show interfaces`, 5–30s for full BGP table dump, area-dependent for ISIS LSDB.
- **Cisco RESTCONF-via-NSO for managed fleet** — NSO is view-of-truth. Direct-from-device only for unmanaged / non-NSO inventory.
- **Snapshot service references NSO commit-id**, not internal store. Real configs version in Git via NSO commit-history.
- **mgmt-VRF / firewall access documented as integration prerequisite** — operational gate, not a coding task.

**1.3 Service Health Prober must satisfy:**
- **DSCP-marked probes per service class** — RT-class service probed on EF DSCP, Standard on DF, etc. Probe on mgmt-plane DSCP measures wrong thing.
- **Realistic detection window** — 3-strike × 60s cadence = 180s minimum. Sub-second needs BFD on device, not probes. Drop the "90s" claim in earlier doc.
- **Multi-vantage probing + correlation** — multiple PoP origins per service; correlate before declaring red. Single-origin = SPOF.
- **15–30 min per-class post-incident hold-down**, not 5min. Match NOC flap-suppression.
- **Cloud Connect probing via DX/ExpressRoute visibility**, not TWAMP/ICMP. Distinct probe type for cloud peering.
- **Per-device probe-rate limit + stagger** — concurrent probes on a single PE = control-plane DDoS risk.

### 1.1 Splunk Adapter (1.5 days)

#### What it does
Receives fault and event signals — from sim's Splunk emitter in v2, from real Splunk in v3.

#### Sub-tasks
- **Webhook receiver** — `POST /splunk/alert` accepting HEC-shaped JSON. Validates schema, normalises to Twin's internal event shape, publishes to Twin event bus.
- **Saved-search poller** — every N seconds query `services/search/jobs` (sim or real Splunk) for any new results, normalise to Twin events. Safety net under the webhook.
- **Dedup window** — same `(device, alarm_type, interface)` within 30 seconds collapses to one logical event.
- **Sourcetype router** — different normaliser per sourcetype (`cisco:iosxr:syslog`, `juniper:junos:syslog`, etc.) mapping vendor-specific fields to the canonical Twin event shape.

#### Files
- `src/splunk_adapter/main.py`
- `src/splunk_adapter/normalisers/` (one per sourcetype)
- `src/splunk_adapter/poller.py`
- `src/splunk_adapter/dedup.py`

#### Exit criteria
- Sim emits 5–10 events/min → adapter receives + normalises + publishes to Twin.
- Spike to 50–100 events/min during simulated fault → adapter keeps up, no event loss.
- All 40 Splunk templates handled.
- Dedup verified: 5 identical events in 30s collapse to one.

---

### 1.2 NAPI-Read (1.5 days)

#### What it does
Pulls live device data Splunk doesn't carry — BGP / SR / OSPF state, SNMP counters, config diffs, vendor-portal device-state — via multi-protocol drivers.

#### Sub-tasks
- **Driver registry** — one driver per vendor (`cisco_iosxr_reader.py`, `juniper_junos_reader.py`, `nokia_sros_reader.py`). Each implements a small interface: `get_config()`, `get_bgp_table()`, `get_isis_state()`, `get_interface_counters()`.
- **Sim driver** — v2 implementation that synthesises responses from current sim state. Same interface as real drivers.
- **Caching layer** — short-TTL cache (30 s) per device per query type to avoid hammering devices (and sim).
- **Snapshot service** — pre-write config pull used by NAPI-Write's snapshot step (called in Phase 4).

#### Files
- `src/napi/read/main.py`
- `src/napi/read/drivers/` (per-vendor implementations)
- `src/napi/read/cache.py`
- `src/napi/read/snapshot.py`

#### Exit criteria
- Twin can request "current config of PAR-CORE-01" → NAPI-Read returns canned config in <100 ms.
- BGP table query returns a consistent shape across vendors.
- Cache prevents duplicate fetches within 30 s window.

---

### 1.3 Service Health Prober (1 day)

#### What it does
Sends synthetic probes through each customer service path. The ground truth for "is the service actually working?" — beats Splunk's device-up signal because services can hurt even when all devices are nominally up.

#### Sub-tasks
- **Probe scheduler** — every service gets probed every 60 s.
- **Probe types per service-class** — ICMP for any, TWAMP for Real Time + Critical Data, TCP connect for Cloud Connect endpoints.
- **Result normalisation** — green / yellow / red verdict based on probe round-trip + loss + jitter vs service-class thresholds.
- **3-consecutive-green rule** — service marked HEALTHY only after 3 green probes in a row.
- **Flap protection** — 5-minute hold-down before declaring RESOLVED post-incident.

#### Files
- `src/napi/read/health_prober.py`
- `src/napi/read/probe_scheduler.py`
- `src/twin/store/service_health.py` (writer)

#### Exit criteria
- All ~5000–8000 services probed every minute.
- Per-service health visible at `GET /twin/services/{id}/health`.
- Synthetic fault test (drop a link in sim) → affected services flip to RED within 90 s.
- Link recovery → services flip GREEN after 3 min stable.

---

## Phase 2 — Solver (5–7 days)

Build the math layer — six small deterministic engines, composed differently per question. The LLM never enters this phase.

### Round-5 design acceptance criteria — Phase 2

The single biggest gap in the original plan was treating "edge-disjoint" as "diverse." Real OBS infrastructure shares risk at the physical layer; the solver must reason about that, or it will recommend "diverse" paths that one backhoe-strike kills.

**2.1 Graph kernel must satisfy:**
- **SRLG (Shared-Risk Link Group) awareness** — uses `cable_system_id` already stamped on Phase-0 links. SRLG-disjoint path pair output, not just edge-disjoint. *Critical*.
- **k-shortest-feasible**, not raw Yen's k-shortest — paths whose minimum-bottleneck is ≥ requested demand.
- **Latency-bounded k-shortest** — k cheapest paths under a latency ceiling, not k shortest then post-filtered.

**2.2 CP-SAT wrapper must satisfy:**
- **Per-class capacity budgets in constraint model** — RT ≤20% of link, Critical-Data ≤30%, Standard rest. Encoding only total Gbps breaches SLA for everyone the moment RT exceeds budget. *Critical*.
- **`carrier_diverse` + `srlg_diverse` constraints exposed** as first-class constraint types alongside `bandwidth`, `latency`, `jurisdiction`.
- **Redistribute-existing delta solver** as separate mode — "if I move customers X, Y, Z, can I then fit demand D?" Different MILP from "can I add D as-is."

**2.3 Protocol simulator must satisfy:**
- **ECMP modelling for ISIS** — distribute load across equal-cost siblings. Single shortest path on a meshed corridor returns wrong answer.
- **BGP best-path simulator** alongside ISIS — local-pref → AS-path → MED → IGP-cost → router-id. Internet-facing PE traffic follows BGP, not ISIS.
- **TI-LFA fast-reroute pre-computation** for SR paths. (Flex-Algo, color-based steering deferred — see deferrals.)
- **Convergence-window / microloop modelling** — sub-second window after ISIS reconverge. Impact analysis that ignores this under-states customer pain.

**2.4 Rule engine must satisfy:**
- **SLA-budget-burn awareness** — monthly cumulative outage budget (e.g. 43 min/month for 99.99%). Firing HIGH on every breach event = noise; firing at "38/43 minutes burned" = signal. *Critical*.
- **Customer-specific SLA rider extension** — anchors with 2× credit multipliers, tighter latency riders. Rider as overlay on class table, not the class table itself.

**2.5 Reliability + MILP upgrade ranker must satisfy:**
- **Explicit MTBF/MTTR hazard function per asset class** — Weibull for aging cables, exponential for electronics, not a single accumulator.
- **Per-cable-type failure-rate priors** — aerial fibre 3–5× buried; subsea rare-but-weeks-long-outage. Add priors to `cable_systems_v2.yaml` schema in Phase 0.5 amendment.
- **Cascade-failure probability** — one cable cut redistributes onto neighbours; if neighbours at 70% they hard-fail. Model the redistribution.
- **Capex lead-time bands** — cable-station 18–24mo, optical card 3–6mo, IP LC swap 4–8wk. Without bands, the "optimal roadmap" is unimplementable.
- **Revenue-protected vs spent ratio** — MRC-by-link × churn-risk weighting. Auralis churning costs more than ContentFlux churning.

### 2.1 Graph kernel (2 days)

#### What it does
Topology graph operations — the foundation for path, capacity, and reliability questions.

#### Functions
- `k_shortest_paths(src, dst, k=5, constraints)` — Yen's algorithm with per-segment metric rollup (capacity, latency, downtime, bottleneck flag).
- `max_flow(src, dst)` — Ford-Fulkerson over capacity weights.
- `min_cut(src, dst)` — cuts ranked by total capacity removed.
- `edge_disjoint_pairs(src, dst)` — finds path pairs with no shared edges (redundancy math).
- `subgraph_filter(constraints)` — returns the filtered graph for downstream solvers (vendor lock, EU-only, max-latency).

#### Files
- `src/solver/graph.py`
- `src/solver/kshortest.py`
- `src/solver/disjoint.py`

#### Exit criteria
- Yen's k=5 returns ranked paths in <100 ms on the full 3000-device topology.
- Edge-disjoint pair finder reproduces the NetoAI demo's "two paths share leg X" detection.

### 2.2 CP-SAT wrapper (2 days)

#### What it does
Combinatorial constraint solving via Google OR-Tools CP-SAT. Used when many constraints interact.

#### Functions
- `solve_feasibility(constraints)` — returns Feasible (with binding constraints) or Infeasible (with reasons + suggested relaxations).
- `solve_sellable_bw(pop_id, redundancy_level, constraints)` — max sellable Gbps with explanation of the limiting leg.

#### Files
- `src/solver/cpsat.py`
- `src/solver/constraints/` (constraint templates: vendor_lock, eu_only, max_latency, diverse_paths, bandwidth_floor, bundle_eligibility)

#### Exit criteria
- Feasibility on 200G PAR↔FRA with 5 constraints returns in <500 ms.
- Sellable-BW with redundancy reproduces NetoAI's "10 Gbps because legs share bottleneck" verdict.

### 2.3 Protocol simulator (1 day)

#### What it does
Deterministically replays routing protocol decisions on hypothetical state. Vincent's "what if I don't impose a path — what would ISIS do naturally?" ask.

#### Functions
- `simulate_isis(topology, link_failure?)` — recomputes shortest paths per ISIS metric, returns affected services.
- `simulate_sr_override(topology, sr_policy)` — applies an SR policy override and returns the result.
- `simulate_flex_algo(topology, flex_algo_id)` — same for FlexAlgo planes.

#### Files
- `src/solver/protocol_sim.py`

#### Exit criteria
- ISIS sim correctly reroutes traffic when a link is marked metric=1000 (preferred → de-preferred).
- SR override forces traffic onto an explicit hop list.

### 2.4 Rule engine — service-class impact (1 day)

#### What it does
Per-service-class threshold rules that turn raw network state into customer-impact verdicts.

#### Behaviour
- Rules table in `data/service_class_rules.yaml` defines per-class warnings + breach thresholds (Real Time: latency warn 15ms, breach 20ms; Critical Data: 30ms / 40ms; etc.).
- Engine receives current link state + service-path mapping → emits per-service impact severity (HIGH / MEDIUM / LOW).
- Vincent's demo example: CDN service tolerates 30ms latency (still MEDIUM), 5G backhaul service hits HIGH at 15ms.

#### Files
- `src/solver/impact_rules.py`
- `data/service_class_rules.yaml`

#### Exit criteria
- Rule application matches NetoAI demo's per-service impact differentiation (CDN moderate, 5G high).

### 2.5 Reliability projection + MILP upgrade ranker (1 day)

#### What it does
- **Reliability projection** — combines 30/90/180-day downtime accumulators + utilization slope to project failure probability over horizon.
- **MILP upgrade ranker** — optimal subset of upgrades under a capex budget cap, maximizing revenue protected.

#### Functions
- `project_reliability(link, horizon_days)` — returns failure probability + projected annual downtime.
- `solve_upgrade_roadmap(region, capex_budget)` — MILP returning ranked upgrade list.

#### Files
- `src/solver/reliability.py`
- `src/solver/upgrade.py`

#### Exit criteria
- Roadmap on a fixture topology reproduces sensible ranking (high-revenue + low-reliability + low-capex wins).
- Budget cap respected.

### Phase 2 exit
- All seven solver functions answer hand-built test cases: `solve_feasibility`, `solve_sellable_bw`, `solve_paths`, `solve_impact`, `solve_upgrade_roadmap`, `solve_mitigation`, `solve_degradation`.
- Each function emits a structured proof object alongside the numeric result.
- p95 latency per function < 500 ms on the full topology.
- No LLM, no UI, no agents touched. Solver is callable from `curl` or Python.

---

## Phase 3 — Agents (8–10 days)

Build the tool-loop reasoning layer. The agents read the data Phase 0 synthesized, call the solver from Phase 2, and produce Markdown with attached proof.

### Round-5 design acceptance criteria — Phase 3

**3.1 BaseAgent must satisfy:**
- **Tiered numeric validator** — hard-reject synthesized-from-nowhere numbers; soft-warn-and-allow paraphrased numbers (with source number logged). Avoids retry loop on "67%" vs "around two-thirds."
- **Per-agent tool-call cap**, not global constant. Path Agent ~3, Feasibility ~15+.
- **Streaming intermediate state** — SSE per-tool-call updates to UI ("checking capacity on path 3…"), not just token-streamed final response.
- **Human-correction loop** — operator can say "no that's wrong because X"; agent re-iterates with the correction folded into context.
- **Abstain requires minimum-effort floor** — `INSUFFICIENT_DATA` only allowed after audit trail shows N tools were consulted. Prevents lazy LLM punts.

**3.3 Orchestrator must satisfy:**
- **Clarification turn pattern** — ambiguous prompts like "what about Frankfurt?" trigger "POP capacity, specific customer, or recent alarms?" before routing.
- **Multi-intent fan-out + stitch** — "tell me about path 1 and what happens if it goes down" routes to Path Agent + Impact Agent, stitches one response.
- **Workspace scope inheritance** — DealWorkspace(customer=Auralis) means every prompt implicitly carries `customer=Auralis` into routing, not re-stated.

**3.4 Feasibility Agent must satisfy:**
- **Schrems II as mandatory first-step check**, not an optional tool call. EU customer + non-EU cloud zone → auto-block before any other reasoning. Already wired in Phase-0 BSS — just promote in agent flow.
- **Customer-credit-history tool** — past credits on PAR↔FRA → recommend SRLG-disjoint routing this time.
- **Price-vs-budget tool** — "feasible AND within budget" vs "feasible BUT requires bundle to fit budget" is the real pre-sales answer, not feasibility alone.

**3.5 Sellable-BW Agent must satisfy:**
- **Per-class sellable inventory output** — three numbers (RT / Critical-Data / Standard sellable at PAR), driven by per-class capacity budgets from 2.2.

**3.6 Impact-Analysis Agent must satisfy:**
- **ECMP-aware path output** (via 2.3 ECMP simulator).
- **Per-customer SLA-bounded output** — rank which customer crosses contractual MTTR threshold first, not generic "affected customers."

**3.8 Planning Agent must satisfy:**
- **12 / 18 / 36-month horizon parameter** — distinct outputs per horizon. 90-day is tactical-fix, not planning.
- **Multi-budget-tier comparator tool** — "€5M / €10M / €20M what changes?" is the actual planning conversation.

**3.9 Mitigation Agent must satisfy:**
- **ServiceNow incident-state correlation** — check for open INC + NOC field-engineer dispatch before proposing. *Critical*.
- **Carrier-tickets check** — if Telia opened a maintenance ticket on the link, wait, don't re-route around. Data schema for carrier-tickets to be added to maintenance store in Phase 0.5 amendment.
- **Tier × MRC × SLA-tightness weighted blast_radius** — touching 1 Auralis VPN > touching 50 background services. Replace raw count.
- **Mitigation-interferes-with-mitigation lock manager** — two parallel mitigations on overlapping links deadlock; reject one with lock-conflict explanation.

### 3.1 BaseAgent runtime (2 days)

#### What it does
The tool-loop reasoner that every agent inherits. The hard work behind the principle "LLM reasons about strategy, solver owns math."

#### Behaviour
- Receives prompt + context (scope, conversation history, workspace state).
- Registered tools available (twin queries, solver functions, NAPI-Read calls).
- Iteration loop: LLM picks tool → executes → examines result → decides next action.
- Hard caps: max 10 tool calls or 30 seconds per query.
- Response number validator: parses final Markdown, rejects any numeric not present in a tool result.
- Proof object attached to every response.
- Abstain rule: if confidence threshold not met, returns INSUFFICIENT_DATA + what was tried.

#### Files
- `src/agents/_base/agent.py`
- `src/agents/_base/tool_loop.py`
- `src/agents/_base/response_validator.py`
- `src/agents/_base/proof.py`

#### Exit criteria
- Test: a deliberately-leading prompt that would tempt LLM to hallucinate a number → validator rejects, agent retries.
- Iteration cap test: solver intentionally slow → agent aborts at budget.

### 3.2 Agent registry + auto-discovery (1 day)

Engineer-facing pattern: drop a directory + YAML, the agent registers itself at startup.

#### Files
- `src/agents/registry.py` — scans `src/agents/*/` for `agent.py` + `config.yaml`, instantiates, registers.

#### Exit criteria
- Adding a stub test agent (directory + yaml) → appears in `GET /agents/list` after sim restart, no other code changes.

### 3.3 Orchestrator + NL intent router (1.5 days)

#### What it does
Receives user prompts. Classifies intent (feasibility vs sellable-BW vs impact vs path vs planning vs mitigation). Dispatches to the right specialist agent.

#### Behaviour
- LLM-based classifier with regex fallback.
- Considers conversation history + scope + workspace state.
- Emits `IntentEvent` to internal bus.

#### Files
- `src/agents/orchestrator/main.py`
- `src/agents/orchestrator/nl_router.py`

#### Exit criteria
- Six demo prompts (each typical of one agent) route correctly.
- Multi-turn: "now consider 10% degradation" routes to Impact-Analysis with prior context.

### 3.4 Feasibility Agent (1 day)

#### Behaviour
"Can I sell this?" Tool-loop reads catalog, jurisdictions, topology, capacity, maintenance, contract context. Returns Feasible / Infeasible (with reasons + relaxation suggestions) + price (per Phase 0.4 placeholder formula) + PDF artifact reference.

#### Tools used
- `twin.catalog`, `twin.jurisdictions`, `twin.customer_contract`
- `twin.k_shortest_paths`, `twin.capacity_check`
- `twin.maintenance.upcoming`
- `solver.solve_feasibility`
- `wiki.search` (customer history)

#### Files
- `src/agents/feasibility/agent.py`
- `src/agents/feasibility/prompts/v1.md`
- `src/agents/feasibility/config.yaml`

#### Exit criteria
- End-to-end: "Can I sell 200G PAR↔FRA for Auralis Bank?" returns feasible verdict with proof + suggested follow-up about concentration risk.

### 3.5 Sellable-BW Agent (0.5 day)

#### Behaviour
"Max sellable at POP X with redundancy?" Walks paths, finds edge-disjoint pairs, returns max with bottleneck-leg explanation.

#### Files
- `src/agents/sellable_bw/`

#### Exit criteria
- Reproduces NetoAI demo's "10 Gbps because legs share bottleneck" verdict on the new topology.

### 3.6 Impact-Analysis Agent (1 day)

#### Behaviour
"If I add X / if Y degrades — what happens?" Per-link utilization, per-customer impact differentiated by service class.

#### Tools used
- `twin.services_on_corridor`, `twin.customer_metadata`
- `solver.solve_impact`, `solver.solve_degradation`
- `solver.protocol_sim` (for IGP-only routing question)

#### Files
- `src/agents/impact/`

#### Exit criteria
- "If I add 50G PAR→FRA Path 1, what happens to existing customers?" returns per-customer impact table differentiated by class.

### 3.7 Path Agent (0.5 day)

#### Behaviour
"Top-N paths between A and B" with metrics rollup.

#### Files
- `src/agents/path/`

#### Exit criteria
- "Top 5 paths PAR↔LON" returns table in NetoAI's "Top 5 Paths Summary" shape.

### 3.8 Planning Agent (1 day)

#### Behaviour
"What should I upgrade and when?" Reads reliability + utilization + revenue + capex. Returns ranked roadmap.

#### Tools used
- `solver.solve_upgrade_roadmap`
- `twin.reliability.projection`
- `twin.revenue_per_link` (computed from services × MRC)

#### Files
- `src/agents/planning/`

#### Exit criteria
- 90-day roadmap on the full topology returns ranked list with reasons + capex per item.

### 3.9 Mitigation Agent (1.5 days)

#### Behaviour
Splunk fires → identifies affected services → solver proposes reroute options → emits intent JSON + rollback intent + human runbook.

#### Tools used
- `twin.affected_services`
- `solver.solve_mitigation`
- `napi_read.config_diff` (to see current state before proposing change)
- `twin.customer_metadata` (to weight by tier + revenue)

#### Output shape
- `intent_json` (for NAPI-Write in Phase 4)
- `rollback_intent_json`
- `human_runbook` (Markdown)
- `expected_recovery_seconds`
- `blast_radius` (other services touched)

#### Files
- `src/agents/mitigation/`

#### Exit criteria
- Simulated link-degradation → Mitigation Agent emits intent JSON within 5 seconds of event.

### Phase 3 exit
- Six agents reasoning via tool-loops.
- DealWorkspace persistence working (multi-turn across sessions).
- Concise vs SOP-grade model picker functioning.
- All callable from `curl` / Python. No UI yet.

---

## Phase 4 — NAPI-Write + UI (6–8 days)

Build execution path + what the EP team sees.

### Round-5 design acceptance criteria — Phase 4

**4.1 NAPI-Write must satisfy** (all 7 are must-have gates, not opt-in):
- **Maintenance-window-active check at push** — refuse unless explicit `override` flag with reason.
- **ServiceNow change ticket integration** — pre-create CR via SNOW API OR refuse push if no `change_id` supplied. *Critical*.
- **Two-person rule default for P / RR / backbone changes** — opt-in is wrong direction. Single-person allowed only for PE-level customer-facing changes.
- **NSO sync-state coordination** — refuse direct push if NSO is mid-sync with target device (avoids split-brain). Routes through NSO if managed.
- **Network-team pre-approval gate for backbone (CC-3 cross-cutting)** — distinct gate from HITL and SNOW.
- **Health-Prober verification window: 5–10 min**, not 3min. 3 probes is statistically too weak.
- **Explicit regression-detection ruleset**, not binary. Define what counts as regression (e.g. ≥2 services degraded for ≥120s post-push).
- **Rollback-of-rollback safety** — known-good freeze point captured pre-mitigation; abort to freeze if auto-rollback itself regresses.

**4.2 HITL approval must satisfy:**
- **Token expiry: 30–60min standard + 10min emergency-mode** — single 10min is wrong for non-incident flows.
- **Role binding on token** — Pre-Sales operator's token cannot approve Mitigation push; Post-Sales cannot approve catalog write. Binding tied to Entra ID group claims (CC-2).

**4.3–4.6 UI must satisfy:**
- **WebGL rendering stack** (Sigma.js / Ogma / ReGraph) for topology canvas. Cytoscape/D3 hit performance wall at ~1000 nodes; we ship 3000+ devices + 10k+ edges.
- **Topology version store** in Phase 0.5 amendment so the time scrubber has historical snapshots to scrub through. Counter histories alone are insufficient.
- **Per-user locale (region / timezone / language)** — multi-region team (Lannion / Paris / London / Mumbai / Singapore) needs per-user state.
- **WCAG-AA accessibility** — public-sector / regulated customers' OBS staff require it.
- **Chat-streaming transport explicit: SSE for token + tool-loop state**. Distinct from REST endpoints.
- **Global-snapshot dashboard tile** = top-of-home "your 5 most urgent things this morning." *This is exactly Vincent's concern from the demo — give it a tile, not a chat prompt.*
- **Responsive desktop layout** — mobile-native deferred to v3.

### 4.1 NAPI-Write — intent executor (2 days)

#### What it does
Accepts Mitigation Agent intent JSON → renders to vendor-specific commands → snapshots config → pushes via sim driver (v2) or NSO/vManage/NETCONF (v3) → watches Health Prober → auto-rollback on regression.

#### Sub-tasks
- **Intent JSON schema validator** — rejects malformed intents before they touch a device.
- **Vendor renderer** — `cisco_iosxr_render(intent) → cli_commands`, same for Juniper / Nokia. Templates per intent × vendor (60-ish total).
- **Multi-vendor push ordering** — egress first, ingress last; rollback in reverse.
- **Health-Prober watcher** — 3-minute window post-push; auto-rollback if regression.
- **SHACL safety gate** — runs before render, rejects intents violating policy.

#### Files
- `src/napi/write/main.py`
- `src/napi/write/renderer/` (per-vendor)
- `src/napi/write/intent_executor.py`
- `src/napi/write/rollback.py`
- `src/napi/write/safety_gate.py`

#### Exit criteria
- Mitigation Agent intent → CLI commands rendered correctly per vendor.
- Snapshot + push + verify + auto-rollback cycle completes end-to-end on sim.

### 4.2 HITL approval token flow (0.5 day)

Reuse existing approval pattern from current Netgraph (`src/agents/approval/`).

- Single-use bcrypt token issued at click-Approve.
- 10-minute expiry.
- Two-person approval optional per intent severity (configurable).
- Token tied to EP operator user-ID.

#### Exit criteria
- Approve → token issued → NAPI-Write executes within token validity.
- Expired token → rejected with clear error.

### 4.3 EP Team Console — three-tab shell (1 day)

Re-skin existing operator console UI. Three top-level tabs: Pre-Sales / What-If + Planning / Post-Sales. Side-nav for sub-tabs and admin.

#### Files
- `ui/src/App.tsx` — tab routing
- `ui/src/routes/PreSales.tsx`
- `ui/src/routes/WhatIfPlanning.tsx`
- `ui/src/routes/PostSales.tsx`
- `ui/src/routes/Health.tsx` (already exists, light retouch)

#### Exit criteria
- Navigation between three tabs working.
- Each tab loads its dashboard skeleton.

### 4.4 Dashboard-first home per tab (2 days)

Live agent-fed tiles per tab.

**Pre-Sales:** open quotes, top blockers, recent quotes, pipeline value, quote turnaround p95.

**What-If + Planning:** top-10 bottlenecks heatmap, sellable BW per POP, upgrade roadmap, reliability hotspots, upcoming maintenance, recent what-if queries.

**Post-Sales:** active incidents with SLA timers + mitigation proposals, last-24h stats, carrier tickets, regional health heatmap, SLA exposure.

#### Behaviour
- Each tile fetches from a dedicated background-agent endpoint (cadences per §21.5 of architecture doc).
- Tiles are drillable: click → opens chat thread pre-scoped to that tile.

#### Files
- `ui/src/components/dashboard/` (per-tile components)
- `ui/src/hooks/useDashboardTile.ts` (polling hook)

#### Exit criteria
- All 14 tiles render with live data on every tab.
- Click-to-drill works on each tile.

### 4.5 Topology canvas v2 (2 days)

The Google-Maps-for-the-network surface. Replaces hierarchy tree.

#### Sub-tasks
- **Layer toggle** — cables / routers-and-roads / customer-services / health.
- **Color overlay** — busy / reliable / alarms / maintenance.
- **Drill by zoom** — world → city → building → rack → device → interface.
- **Search bar** — type customer / service / device, spotlight footprint.
- **Lasso selector** — draw a circle → adds devices to current chat scope.
- **Path picker** — click two devices → show ranked paths between them.
- **Side-by-side what-if** — pin current, apply hypothetical, see diff.
- **Time scrubber** — historical state slider.

#### Files
- `ui/src/components/topology/` (extensive refactor of existing TopologyCanvas)
- `src/twin/routes/topology.py` (extend with `?layer=`, `?overlay=`, `?focus=`, `?time=`)

#### Exit criteria
- All 9 canvas features functional.
- Smooth zoom + filter on 3000-device topology.

### 4.6 Markdown chat panel renderer (1 day)

Renders agent responses with NetoAI-style structured sections — Path-by-path, Key Findings, Recommendations, Final Verdict.

Plus per-turn thumbs / share / copy footer for CSAT capture.

#### Files
- `ui/src/components/chat/MarkdownBubble.tsx`
- `ui/src/components/chat/ResponseFooter.tsx`
- `ui/src/components/chat/StreamingIndicator.tsx`

#### Exit criteria
- Agent Markdown response with tables + Final Verdict renders correctly.
- Token-streaming visible during agent execution.

### Phase 4 exit
- EP operator opens `/`, lands on a tab, sees live dashboards.
- Click a tile → drill into chat → ask question → get Markdown answer with solver proof.
- Mitigation: click Approve in Post-Sales → NAPI-Write pushes → Health Prober verifies → success or auto-rollback.
- PDF quotes downloadable from Pre-Sales.
- DealWorkspaces persist across sessions.

---

## Phase 5 — Polish + EP integration + acceptance (3 days)

Final wiring + demo prep.

### Round-5 design acceptance criteria — Phase 5

**5.1 Outbound webhooks must satisfy:**
- **5 events, not 2**: `service.degraded`, `service.restored`, `service.sla_at_risk` (budget-burn pre-warning), `service.maintenance_starting` (advance customer notification), `service.mitigation_proposed_pending_approval` (so EP can prep customer comms before action).
- **HMAC key-rotation contract** — single key forever is a security smell. Rotation cadence + dual-key window during rotation.

**5.2 EP catalog adapter must satisfy:**
- Read-only is fine for v2. Catalog write-back deferred to v3 — see deferrals section.

**5.3 Audit chain must satisfy:**
- **Outbound SIEM feed** (Splunk Enterprise Security) — corporate audit retention + cross-system correlation. Without this, our audit trail is invisible to the rest of corp security.
- **GDPR right-to-erasure** — EP team members are EU employees; their audit-trail actions are EU PII. Append-only hash chain ↔ erasure tension resolved via designed pseudonymisation (operator-id is hashed handle, lookup map separately erasable).
- **Retention policy: 12mo hot / 7yr archive for change records; 30d hot / 12mo archive for read records.**

**5.4 Trust Panel must satisfy:**
- **Model-data-lineage display** — which LLM, version, training-corpus refresh date, Orange-internal vs public source ratio. Real Vincent-class question: "is the LLM looking at our 2026 traffic or its 2024 pre-training data?"
- **Solver-vs-reality drift display** — track predicted-vs-actual recovery time after every mitigation push. Surface the running delta as the agreement ratio with provenance, not as a bare number.
- **Fail-explanation accumulator** — when an agent returns `INSUFFICIENT_DATA`, log *why*: missing tool, solver timeout, abstain-too-eager. Tracking why-we-couldn't-answer matters as much as when-we-did.

### 5.1 Outbound webhooks (0.5 day)

Two events fire to sim EP webhook sink (v2) or real EP endpoint (v3):
- `service.degraded` — health prober drops below GREEN (excluding maintenance).
- `service.restored` — health stable GREEN 3 minutes + alarm cleared + maintenance check.

#### Files
- `src/twin/outbound/ep_webhooks.py`
- HMAC signing key in config

#### Exit criteria
- Both events fire correctly on simulated incident.
- Sim sink logs receipt with payload.

### 5.2 EP catalog adapter (1 day)

Sim stub from Phase 0 fleshed out into a proper adapter with the v3-swap interface.

- `GET /ep/catalog/products` returns product list
- `GET /ep/catalog/pops/{id}` returns POP detail
- `GET /ep/catalog/carriers` returns carrier list

#### Exit criteria
- Feasibility Agent answers catalog questions via the adapter, not direct file reads.

### 5.3 Audit chain end-to-end (0.5 day)

Wire audit-chain writes across every component:
- Solver invocations
- Agent run start/finish
- HITL approvals
- NAPI-Write pushes + verifications + rollbacks
- PDF generations
- Workspace state changes

#### Exit criteria
- `GET /audit/verify` returns chain integrity OK.
- Full incident lifecycle replayable from audit log.

### 5.4 Trust Panel UI (0.5 day)

EP operator-visible page showing:
- Model card (which LLM, version, training data summary).
- Audit-chain verifier status + last-30-days verification count.
- Solver agreement-with-reality ratio (where applicable: did mitigation work as proposed?).
- Override count last 30 days (operators rejecting agent proposals — signal of distrust).
- "We don't ask the LLM to do math; the solver computes, LLM narrates" narrative.

#### Files
- `ui/src/routes/Trust.tsx`

#### Exit criteria
- Panel loads with real (not stub) data.
- All five widgets render.

### 5.5 Demo run-through scripts (0.5 day)

Hand-written scripts that walk through Marie's five scenarios end-to-end:
1. Pre-Sales win — Auralis 200G feasibility with concentration-risk flag.
2. Pre-Sales loss-with-insight — infeasibility with upgrade-roadmap suggestion.
3. What-If sanity check — discount impact analysis.
4. Post-Sales SLA-trajectory — 0.01% from breach, proactive intervention.
5. Cross-team coordination — EP + NOC share dashboard during incident (with operator-role-unified caveat).

Each script: setup state, click-by-click, expected output, screenshot capture points.

#### Files
- `docs_netgraph/demo_scripts/marie_scenarios.md`

#### Exit criteria
- All five scenarios runnable in under 8 minutes total demo time.
- Demo screenshots captured for slide deck.

### Phase 5 exit
- Definition-of-done from architecture doc §18 all green.
- Trust Panel UI visible.
- Demo deck ready for Vincent + Vincent's boss.

---

---

## Total effort

| Phase | Days | Calendar |
|---|---|---|
| 0 — Foundation (topology + customers + data + SLA + bundles + jurisdictions + multi-currency display + 5% tax + PDF + workspaces, hybrid harvest from Ng-v1) | 17–22 | ~3.5–4.5 weeks |
| 1 — Adapters | 3–4 | 1 week |
| 2 — Solver | 5–7 | ~1.5 weeks |
| 3 — Agents | 8–10 | 2 weeks |
| 4 — NAPI-Write + UI | 6–8 | ~1.5 weeks |
| 5 — Polish + acceptance | 3 | 1 week |
| **Total** | **42–54 dev-days** | **9.5–12 weeks single-dev** |

With two devs working in parallel where possible: **~7.5–9 calendar weeks**.

---

## What's testable / demoable after each phase

Each phase leaves the system in a functional state — landed work doesn't break what came before. The capability ratchets up linearly.

| After phase | What's testable / demoable | Useful for |
|---|---|---|
| **Phase 0 — Foundation** | Twin holds realistic topology + 50 anchor customers + ~1750 background + 5000–8000 services with SLA + 180-day counter history + 40 Splunk templates + 20 maintenance windows + catalog + bundles + jurisdictions. Queryable by hand via REST. No reasoning, no UI. | Validating data fidelity. Sanity-checking that the synthesized world feels Orange-real. Catalog + bundle + jurisdiction lookups. |
| **Phase 1 — Adapters** | Splunk events flow into Twin in real time. NAPI-Read fills device-state gaps. Health Prober produces per-service green/yellow/red verdicts. Maintenance windows actively suppress alarms. No solver, no agents yet. | Demonstrating the adapter-only intake principle. Showing fault-resolved logic works (probe + alarm-clear + ticket-closed). |
| **Phase 2 — Solver** | All six solver functions answer questions against the realistic data: feasibility, sellable-BW, impact-analysis, paths, mitigation, planning, degradation. Raw output (proof object only), no narrative. Callable from `curl` or Python. | Unit-testing math correctness. Reproducing NetoAI demo verdicts ("10 Gbps because legs share bottleneck"). Performance / scale benchmarking. |
| **Phase 3 — Agents** | Six agents reason via tool-loops over the solver. Markdown output with attached proof. Multi-turn conversations persist in DealWorkspaces. Concise vs SOP-grade model picker works. Callable from `curl` or Python. | Validating LLM reasoning depth. Demoing tool-loop trace through chat API. Testing each agent end-to-end before UI wraps it. |
| **Phase 4 — NAPI-Write + UI** | EP operator opens browser, lands on three-tab Console with live agent-fed dashboards. Topology canvas v2 with layers + lasso + zoom. Mitigation flow: click Approve → NAPI-Write pushes → Health Prober verifies → auto-rollback if needed. PDF quotes downloadable. Workspaces persist across sessions. | First end-to-end browser-based demo. EP analyst can actually use the tool. Internal review with the EP team. |
| **Phase 5 — Polish + acceptance** | Both webhooks (`service.degraded` / `service.restored`) fire to mock EP. Trust Panel shows model card + audit verifier + solver agreement-with-reality ratio. Demo scripts run end-to-end for Marie's five scenarios. All §18 definition-of-done items green. | Demo to Vincent + Vincent's boss. Sign-off for v3 work. Onboarding the first 5–10 EP team users. |

## Independence guarantee

Each phase **doesn't depend on the next** for its own success:

- Phase 0 stands alone — even without solver, the synthesized data has value (it can power a static catalog browser, customer-lookup tool, manual feasibility analysis).
- Phase 2 can be benchmarked + accepted without Phase 3 — solver correctness doesn't need agents.
- Phase 3 can be exercised without Phase 4 UI — analysts can use `curl` or a Python notebook.
- Phase 4 UI ships without Phase 5 polish — demo-ready earlier, just rougher edges.

**Practical implication:** if scope or timeline pressure forces a freeze partway through, the team has a functional checkpoint at every phase boundary, not just at the end.

## v2 milestones in calendar terms (assuming Phase 0 starts Monday 2026-06-15)

| Phase | Calendar window | Demo-able milestone |
|---|---|---|
| Phase 0 | Weeks 1–5 (Jun 15 – Jul 18) | Data fidelity review at Jul 18 |
| Phase 1 | Week 6 (Jul 21 – Jul 25) | Splunk-fed health-probe demo at Jul 25 |
| Phase 2 | Weeks 7–8 (Jul 28 – Aug 8) | Solver reproducing NetoAI demo verdicts at Aug 8 |
| Phase 3 | Weeks 9–10 (Aug 11 – Aug 22) | Tool-loop reasoning trace via chat API at Aug 22 |
| Phase 4 | Weeks 11–12 (Aug 25 – Sep 5) | First browser-based EP Console walkthrough at Sep 5 |
| Phase 5 | Week 13 (Sep 8 – Sep 12) | Full Marie-scenarios end-to-end at Sep 12 |

(Single-dev. Slip risk: tariff research delays Phase 0.4 → cascades. With two devs parallel: ~3 weeks earlier finish, ~Aug 22 demo-ready.)

---

## Open questions before Phase 0 starts

Lock these before topology work. Each blocks specific Phase-0 sub-tasks.

| # | Question | Blocks | Confirmed |
|---|---|---|---|
| 1 | Topology footprint — EMEA-heavy + meaningful NA + APAC | 0.1 | **Yes** |
| 2 | Device count | 0.1 | **3000 (unchanged)** |
| 3 | Site count | 0.1 | **~50 sites (unchanged)** |
| 4 | Vendor mix — Cisco 60 / Juniper 18 / Nokia 15 / Huawei 5 / Ciena optical + Fortinet+PA firewall | 0.1 | **Confirmed Orange-real** |
| 5 | Carrier list — Orange + Telia + Lumen + Cogent + NTT + Tata + Telxius + Sparkle | 0.2 | **Confirmed (8 real upstreams)** |
| 6 | Product catalog — Flexible SD-WAN + Business VPN + Cloud Connect + Managed Firewall + Transport + Business Talk | 0.2 | **Confirmed (Orange portfolio)** |
| 7 | Customer count — 50 anchor + ~1750 background = ~1800 total | 0.3 | **Confirmed (full scale)** |
| 8 | Service class taxonomy — Orange's 4-class model (Real Time / Critical Data / Standard / Best Effort) + 4 overlays | 0.4 | **Confirmed** |
| 9 | SLA tiers — Premium / Business / Standard / Best Effort with Orange-published thresholds | 0.4 | **Confirmed** |
| 10 | Historical data window | 0.5 | **180 days (6 months) at 5-min granularity** |
| 11 | Splunk event templates | 0.6 | **~40 named templates with real Splunk sourcetypes** |
| 12 | Maintenance window seed count | 0.7 | ~20 future windows across 7 days |

All 12 locked. Phase 0.1 can start.

---

## What we are not doing in Phase 0

Out of scope deliberately:
- Real device polling (still sim).
- Real Splunk / ServiceNow / EP catalog (still sim stubs).
- SR Policy + FlexAlgo data (A10 + A11 from parity) — defer to Phase 2 if catalog requires.
- 5G core simulation — gone entirely.
- Multi-tenant isolation **at the runtime layer** (schema column `tenant_id` lands in Phase 1 per CC-8, but isolation logic itself is v3).
- Orange SSO (Phase 4 per CC-2).

## Round-5 explicit deferrals — what we are NOT building, with reasoning

Round-5 critique surfaced 50+ items. Most landed above. These are the items deliberately not in v2 — captured here so the decision is durable and the v3 swap inherits a clear backlog rather than rediscovering them.

**D-1 — Kafka / Pulsar back-pressure between Splunk receiver and processor.**
*What the critique asked for*: a real cable cut produces 5–50k events/min; POST going straight into Twin's event bus drops or blocks.
*Why deferred*: Netgraph is a *secondary* consumer of Splunk events, not the primary alarm bus. FastAPI + bounded asyncio queue + overflow telemetry handles the worst-case sim load. Kafka in front is the right answer for production-scale deployment, but it's enterprise-infra work, not Netgraph-engineering work. **Landed substitute**: bounded async queue with overflow logging in Phase 1 acceptance criteria.
*Trigger for unblocking*: first prod incident where queue overflow correlates with missed events.

**D-2 — Flex-Algo + color-based SR steering in protocol simulator.**
*What the critique asked for*: model OBS's gold/silver/bronze planes, color-based traffic-class steering.
*Why deferred*: TI-LFA fast-reroute (which we *are* implementing in 2.3) covers the high-frequency case. Flex-Algo modelling requires a whole topology-slicing engine — too much for v2. **Landed substitute**: TI-LFA + ECMP + BGP best-path in 2.3 acceptance criteria.
*Trigger for unblocking*: solver gives demonstrably wrong path for a real flex-algo'd customer in prod.

**D-3 — Bundle-of-services as a hard CP-SAT constraint.**
*What the critique asked for*: "this customer is on Business Booster bundle, certain service combinations are co-eligible" baked into the constraint model.
*Why deferred*: Bundle eligibility is mostly an accounting/pricing concern, not a topology constraint. A separate bundle-eligibility check before solver invocation is simpler. **Landed substitute**: pre-solver eligibility filter in Feasibility Agent's flow (Phase 3.4).

**D-4 — Dedicated mobile / tablet UI.**
*What the critique asked for*: EP analysts triage from phone during off-hours.
*Why deferred*: WebGL + 3000-device canvas is desktop-class workload; a responsive desktop layout (Phase 4 acceptance) covers tablet at a stretch. Mobile-native is its own product. **Landed substitute**: responsive desktop in 4.3.
*Trigger for unblocking*: Vincent or analyst-team explicitly asks for it.

**D-5 — EP catalog write-back path.**
*What the critique asked for*: Pre-Sales pushes proposed customer-specific custom catalog entries back to EP.
*Why deferred*: We don't yet know if the real EP catalog supports writes via the API contract — that's a Phase-5 discovery question with EP team. v2 is read-only, which is enough to drive Pre-Sales flow.

**D-6 — Real BFD integration on devices for sub-second link detection.**
*What the critique asked for*: probes can't deliver sub-second; BFD on PE/CE can.
*Why deferred*: BFD requires real device configuration via NAPI-Write — not a Netgraph-layer fix. **Landed substitute**: 3.1.3 accepts 180s detection floor honestly; documented as BFD-integration backlog.

**D-7 — Full topology-version store with branching/merging.**
*What the critique asked for*: scrub topology back in time.
*Why deferred for full implementation*: Phase 0.5 amendment adds linear topology snapshots (timestamp → topology JSON) which is enough for a scrubber. Branching for "what if we'd taken Decision X 6 months ago" is v3.

**D-8 — Real OBS / Network team approval workflow integration.**
*What the critique asked for*: Network team pre-approval gate wired to Network team's actual ticketing.
*Why deferred for v2*: pre-approval gate exists in the design (CC-3, 4.1) but routes to a stub queue in v2, not the real Network team queue. Real integration is Phase-5-or-later discovery work.

**Not deferred — landed as Phase-0 amendments (this round)**:
- ITSI notable + SOAR sourcetypes in `splunk_event_templates_v2.yaml`
- Per-class capacity-budget table in `service_classes_v2.yaml`
- SLA monthly-minute budgets in `sla_tariffs_v2.yaml`
- Per-cable failure-rate priors in `cable_systems_v2.yaml`
- `tenant_id` schema column (Phase 1 first task)
- Carrier-ticket status field semantics in maintenance store
- Telia Americas-Americas weight removed (was 2% — no domestic-US transit-of-record)
- Service-path PE selection hash-distributed (per-service dual-homing diversity)
- `topology_link_id` cross-reference on PathSegment (closes parallel-representation gap)
- Historian production-mode switch documented in bootstrap
- topology_seed_v2.yaml scope/status documented inline

---

## Tracking

Every Phase 0 sub-task lands a row in `00-iteration_status.md` when complete. Use the existing convention.

Phase 0 success criteria:
- All Phase-0 endpoints return realistic data.
- Smoke test: pick any anchor customer → query their services → see real paths, real SLAs, real industry, real footprint — nothing random-looking.
- Demo: drop a single service into a chat thread → solver can answer impact-analysis using the new data → result is provable from the audit log.

Pass = Phase 1 can start.
