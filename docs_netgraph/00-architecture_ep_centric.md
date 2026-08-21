# Netgraph v2 — Evolution Platform Centric Architecture

**Status:** Proposed direction as of 2026-06-08. Supersedes `00-architecture_overview.md` once approved.

---

## 0. Why this exists (context)

Original Netgraph mirrored NetoAI's full surface: agents that execute config, fault injection sim, zero-cheat boundary, HITL CLI push. After a manager review on 2026-06-08, scope changed.

**New target:** internal tool for Orange Business **Evolution Platform (EP) team**. Not customer-facing. Not a config executor. Not a fault simulator for its own sake.

**EP team's two real jobs the tool must support:**
1. **Pre-sales** — turn ambiguous customer asks into feasible quotes.
2. **Post-sales** — when something breaks, mitigate before SLA breach, tell EP what's hurt.

**What-if + planning** sit alongside these to answer "if I do X, what happens?" and "what should I upgrade next?"

**Operating constraint (locked):** Netgraph **adapts to existing systems**. Read-only consumer. Never asks another team to change anything. Splunk is the only assumed input for fault signals in v2.

---

## 1. Three sides

```
┌────────────────────────────────────────────────────────┐
│                    EP team                               │
├──────────────┬──────────────────────┬──────────────────┤
│ Pre-Sales    │ What-If + Planning   │ Post-Sales       │
│              │                      │                  │
│ "Can I sell  │ "If I add X, what    │ "What's broken?  │
│  this deal?" │  breaks?"            │  Fix it before   │
│              │ "What to upgrade?"   │  SLA breach."    │
└──────────────┴──────────────────────┴──────────────────┘
```

Same brain serves all three. Different question templates.

---

## 2. Operating principles

1. **Adapter-only.** Every external input is a read-only adapter consuming existing artifacts. No new processes for any other team.
2. **EP-centric.** Outputs target EP team's two questions. No customer-facing UI.
3. **LLM reasons about strategy; solver owns math.** Agents are tool-loop reasoners, not pipelines. The LLM decides which tools to call, in what order, examines intermediate results, iterates, and synthesizes a final answer. The solver remains the source of truth for every number. Markdown response validator rejects any number not traceable to a tool result. See §22 for the reasoning model.
4. **Sim today, real later.** Sim plays the role of "the live world Splunk would see." Same adapter contract.
5. **Execution via HITL (Level-2 lock).** Mitigation Agent outputs both a human runbook AND a structured intent JSON. Operator clicks Approve → NAPI-Write renders to vendor commands → snapshots config → pushes → Health Prober verifies recovery → rolls back on failure. No auto-execute. No free-form CLI in the proposal — solver-produced intents only.
6. **Maintenance-aware everywhere.** Every alarm, every solver query, every fault-resolve check consults the maintenance store.
7. **Trust data over paperwork.** Service health probe beats ticket status. Always.

---

## 3. What we keep, drop, add

### Keep (from current Netgraph)
- Neo4j topology graph
- TMF-638/639/629 service/resource/customer model
- Wiki + RAG corpus
- LLM client + tool-loop pattern
- Operator Console UI shell (re-skinned)
- Audit log (scoped to decisions, not CLI pushes)
- Sim process (re-purposed as Splunk + ServiceNow + load source)

### Drop (archive, not delete — move to `archive/v1_*_2026-06-08/`)
- Fault injection control plane and `_active_fault` mechanism
- Fault catalogue scenarios as injectable demo content
- Zero-cheat boundary (no fault truth to protect — we consume signals)
- Troubleshooting Agent that proposes free-form CLI (replaced by Mitigation Agent producing structured intents)
- Config Management Agent (out of scope)
- Customer Ops writer (notification was customer-facing; EP owns comms)
- Sim Console UI (port 3001)

**NAPI:** **both read and write sides stay** per Level-2 lock (see §6 + new §7). Write side is re-scoped to consume Mitigation Agent's structured intent JSON, not free-form CLI. HITL approval gate stays. Plan store + executor + snapshot + rollback all stay.

### Add
- **Splunk Adapter** (HEC poller, alert webhook receiver) — fault and event intake
- **NAPI-Read** (re-scoped from old NAPI) — multi-protocol read-only data puller for what Splunk doesn't carry: SNMP counter rates, BGP/SR state via NetConf, vendor REST device-state, config diffs
- **NAPI-Write** (kept per Level-2 lock) — consumes Mitigation Agent's structured intent JSON, renders to vendor commands, pushes after HITL approval, snapshots before, rolls back on failure
- **Constraint Solver** (Google OR-Tools CP-SAT)
- **Catalog Model** (SD-WAN, Cloud Connect, Firewall, transport BW)
- **Maintenance Store** (read from sim now, ServiceNow Change later)
- **Service Health Prober** (synthetic ICMP/TWAMP probes per service path — the source of truth for "resolved")
- **Pre-Sales Feasibility Agent**
- **Sellable-Bandwidth Agent**
- **Impact-Analysis Agent**
- **Planning Agent**
- **Path Agent**
- **Mitigation Agent** — outputs both human runbook + machine-readable intent (future NAPI-Write hook)
- **Three EP-team UI tabs:** Pre-Sales, What-If + Planning, Post-Sales

---

## 4. Architecture diagram

```
┌───────────────────────────────────────────────────────────────────┐
│                       EP Team Console (port 3030)                   │
│                                                                     │
│  ┌──────────────┐   ┌────────────────────┐   ┌─────────────────┐  │
│  │ Pre-Sales     │   │ What-If + Planning  │   │ Post-Sales       │  │
│  │ Feasibility   │   │ (chat + dashboard)  │   │ Service Health   │  │
│  │ Console       │   │                     │   │ + SLA Board      │  │
│  └──────┬───────┘   └──────────┬──────────┘   └────────┬────────┘  │
└─────────┼──────────────────────┼─────────────────────────┼──────────┘
          │                      │                         │
          │            HTTP + WebSocket                    │
          │                      │                         │
┌─────────▼──────────────────────▼─────────────────────────▼──────────┐
│                       Agents (port 8105)                              │
│                                                                       │
│  ┌─────────────────────────────────────────────────────────────┐    │
│  │              Orchestrator (intent router)                     │    │
│  └─────┬─────────┬────────────┬──────────┬──────────┬────────┘    │
│        │         │            │          │          │              │
│   ┌────▼───┐ ┌──▼────┐ ┌────▼────┐ ┌───▼────┐ ┌──▼──────┐        │
│   │Feasi-  │ │Sell-  │ │Impact-  │ │Plan-   │ │Mitiga-  │        │
│   │bility  │ │able-  │ │Analysis │ │ning    │ │tion     │        │
│   │        │ │BW     │ │         │ │        │ │         │        │
│   └────┬───┘ └──┬────┘ └────┬────┘ └───┬────┘ └──┬──────┘        │
│        │        │            │          │         │                │
│        └────────┴──────┬─────┴──────────┴─────────┘                │
│                        │                                            │
│                  ┌─────▼─────┐                                     │
│                  │ Solver:    │                                     │
│                  │ OR-Tools   │                                     │
│                  │ CP-SAT +   │                                     │
│                  │ graph math │                                     │
│                  └─────┬─────┘                                     │
└────────────────────────┼───────────────────────────────────────────┘
                         │
              ┌──────────▼───────────┐
              │   Twin (port 8003)    │
              │                       │
              │  - Topology (Neo4j)   │
              │  - Inventory          │
              │  - Catalog model      │
              │  - Live load          │
              │  - Service↔customer   │
              │    map                │
              │  - Maintenance store  │
              │  - Service health     │
              └──────────┬───────────┘
                         │
        ┌────────────────┼────────────────┐
        │                │                │
   ┌────▼─────┐   ┌──────▼──────┐   ┌────▼────────┐
   │ Splunk    │   │ Service      │   │ Health       │
   │ Adapter   │   │ Health       │   │ Prober       │
   │ (port 8002)│   │ Sync         │   │ (synthetic   │
   │           │   │              │   │ ICMP/TWAMP)  │
   └────┬─────┘   └──────┬──────┘   └────┬────────┘
        │                │                │
        └────────────────┼────────────────┘
                         │
                  ┌──────▼──────┐
                  │   Sim         │
                  │ (port 8001)   │
                  │               │
                  │ Plays the     │
                  │ role of the   │
                  │ live world:   │
                  │ - Splunk feed │
                  │ - device      │
                  │   counters    │
                  │ - alarms      │
                  │ - maintenance │
                  │ - tickets     │
                  └───────────────┘
```

---

## 5. Process inventory

| # | Process | Port | Job |
|---|---------|------|-----|
| 1 | Sim | 8001 | Synthesize Splunk events, device state, alarms, tickets, maintenance, load, vendor-portal responses. Stand-in for the real world. |
| 2 | Splunk Adapter (was Ingest) | 8002 | Poll Splunk REST API / receive Splunk alert webhooks. Normalise into Twin alarm events. |
| 3 | Twin | 8003 | Topology + inventory + catalog + maintenance + live load + service health. Reads from Sim / Splunk Adapter / NAPI-Read, exposes REST + WS. |
| 4 | NAPI (Read + Write) | 8004 | **Read:** SNMP polls, NetConf gets, vendor REST, syslog tail + Service Health Prober (synthetic probes). Feeds Twin. **Write:** consumes Mitigation Agent intent JSON → renders vendor commands → snapshots → pushes after HITL approval → rolls back on failure. |
| 5 | Agents | 8105 | Orchestrator + 6 specialised agents. Calls Solver + Twin + LLM. |
| 6 | Solver | (in-process under Agents) | OR-Tools CP-SAT engine. Deterministic. Stateless. |
| 7 | EP Team Console | 3030 | Three-tab React UI + HITL approval panel for mitigation executes. |

Six processes total (Solver runs in-process under Agents). Down from seven. NAPI consolidated to one process (Read + Write); Sim Console removed.

---

## 6. Adapters in v2 (Splunk + NAPI-Read)

### 6.1 Splunk Adapter — fault and event intake

**What it does (plain):** Listens for alarms from Splunk, the log database that Network team already runs. When something breaks, Splunk shouts. We listen.

**Two intake modes, both Splunk-native:**

**Mode A: Saved search polling.**
- Splunk has Saved Searches that NOC already uses.
- We hit `services/search/jobs` via REST every N seconds.
- Read results, normalise into our event shape.
- Zero change to Splunk config.
- Slow but always works. Safety net.

**Mode B: HEC alert webhook receiver.**
- Splunk fires alert actions on triggers Network team already has.
- We expose `POST /splunk/alert` and register as one alert action.
- Network team adds our endpoint to the action list once (read-only addition, no workflow change).
- Fast path.

We use both. A catches anything B misses.

### 6.2 NAPI-Read — what Splunk doesn't carry

**What it does (plain):** Pulls live device data that Splunk doesn't have. Splunk is great at events ("BGP went down at 03:14"). It's poor at state ("what's the current SR Policy table on PAR-CORE-01?").

**Protocols:**
- **SNMP** poll for interface counters, error rates, queue depth.
- **NetConf / RESTConf** get for routing state (BGP/ISIS/SR), config diff vs golden.
- **Vendor REST** for vManage / Versa Director / Panorama device-state endpoints.
- **Syslog tail** for events Splunk isn't indexing.

**Read-only, always.** No write path. Credentials are read-only roles.

**Adapter shape:** one driver per vendor (`cisco_iosxe_reader.py`, `nokia_sros_reader.py`, etc.). Sim provides a stub driver that fabricates responses.

### 6.3 Service Health Prober (lives inside NAPI-Read) — our own ground truth

**What it does (plain):** Splunk tells us a router is sick. EP cares whether the customer's **service** works. We send fake test traffic through the actual service path. If it comes back fast and clean, the service is fine. If not, the service is broken — no matter what Splunk or vendor portals say.

**Probes:**
- Synthetic ICMP / TWAMP probes per service tunnel.
- TCP connect tests for cloud endpoints.
- bps / loss / jitter / latency sampled per service.

**Rule:** 3 consecutive green polls in 3 minutes = healthy. Below that = degraded.

**Why under NAPI-Read:** probes go out over the network, share the same connection/credential infrastructure as SNMP/NetConf reads.

In v2, Sim emits probe responses. In v3, real probes from a deployed agent.

### 6.4 NAPI-Write — Level-2 execution

**What it does (plain):** Takes the Mitigation Agent's structured intent ("shift tunnel preference from path 1 to path 3 on policy EU-WEST-BACKUP"), renders it into the vendor's actual command syntax (Cisco IOS-XE CLI, Versa REST call, Panorama API), snapshots the current device config so we can undo, pushes the change, then watches the Health Prober to confirm recovery.

**Pipeline:**
```
Mitigation Agent intent JSON
        ↓
NAPI safety pre-check (SHACL gate)
        ↓
Renderer → vendor-specific commands
        ↓
EP Console shows command preview to operator
        ↓
Operator clicks Approve (HITL, single-use token, bcrypt)
        ↓
Config snapshot taken via NAPI-Read
        ↓
Driver pushes (vendor REST / NetConf / SSH)
        ↓
Health Prober watches for 3-min stable green
        ↓
  ✅ Success → audit COMMITTED, mark incident MITIGATED
  ❌ Failure → driver runs rollback from snapshot, audit ROLLED_BACK
```

**Hard rules:**
- Only structured intents from solver-backed agents. No LLM-generated CLI.
- Every push has a snapshot taken first.
- Every push has a pre-declared rollback intent.
- HITL approval token is single-use, expires in 10 min.
- Two-person approval optional per intent severity.
- Audit chain records every step.

**Drivers (kept from old NAPI):** Cisco IOS-XE, Cisco IOS-XR, Nokia SR-OS, Juniper Junos, Huawei VRP, Ericsson. Sim grader continues to validate command grammar in dev.

### 6.4.1 NAPI-Write — how a path actually changes (worked example)

**Scenario:** BGP session dies between PAR-CORE-01 and LON-CORE-01. Direct Paris↔London path broken. Mitigation: send traffic via Frankfurt (PAR → FRA → LON).

#### Step 1 — receive intent JSON from Mitigation Agent

```json
{
  "intent": "shift_isis_metric",
  "target_link": {
    "device_a": "PAR-CORE-01",
    "interface_a": "TenGigE0/0/0/1",
    "device_b": "LON-CORE-01",
    "interface_b": "TenGigE0/0/0/2"
  },
  "from_metric": 10,
  "to_metric": 1000,
  "rollback": {
    "intent": "shift_isis_metric",
    "from_metric": 1000,
    "to_metric": 10
  }
}
```

Plain: "raise routing cost on broken link so ISIS picks Frankfurt automatically."

#### Step 2 — look up vendor per device

Twin says: PAR-CORE-01 = Cisco IOS-XR. LON-CORE-01 = Cisco IOS-XR.
→ Pick `cisco_iosxr` driver + template.

#### Step 3 — render commands

Template `shift_isis_metric` for IOS-XR:
```
router isis CORE
 interface {{ interface }}
  address-family ipv4 unicast
   metric {{ new_metric }}
```

Filled in:
```
router isis CORE
 interface TenGigE0/0/0/1
  address-family ipv4 unicast
   metric 1000
```

#### Step 4 — snapshot via NAPI-Read

Pull current config via NetConf `<get-config>`. Save as `snap_2026-06-08T14-23-01_PAR-CORE-01.cfg`. Used for rollback.

#### Step 5 — push via NetConf (or SSH+CLI if NetConf unavailable)

```xml
<edit-config>
  <target><candidate/></target>
  <config>
    <isis xmlns="...">
      <interface>
        <name>TenGigE0/0/0/1</name>
        <metric>1000</metric>
      </interface>
    </isis>
  </config>
</edit-config>
<commit/>
```

#### Step 6 — verify

NAPI-Read polls back: ISIS metric on TenGigE0/0/0/1 → `1000`. Match.
Health Prober watches affected services for 3 min: latency, loss, throughput per service tunnel.

#### Step 7 — outcome

- All green → mitigation MITIGATED. Audit COMMITTED.
- Services still red OR new alarms → auto-rollback: NAPI pushes snapshot back, audit ROLLED_BACK, operator notified.

---

### 6.4.2 NAPI intent catalogue (v2)

| Intent | Plain meaning | Where it works |
|---|---|---|
| `shift_isis_metric` | Make a link less preferred so ISIS reroutes | ISIS networks |
| `shift_ospf_metric` | Same for OSPF | OSPF networks |
| `apply_sr_policy` | Force specific path via Segment Routing | MPLS backbone |
| `change_flex_algo` | Move service to path optimised for different metric (latency vs cost) | Modern SR networks |
| `shift_bgp_localpref` | Prefer different upstream | BGP edge |
| `activate_standby_tunnel` | Wake pre-configured backup SD-WAN tunnel | SD-WAN |
| `vmanage_policy_shift` | Change SD-WAN tunnel preference via vManage REST | Cisco Viptela |
| `versa_director_failover` | Trigger failover in Versa Director | Versa SD-WAN |
| `bgp_session_reset` | Kick hung session | All BGP vendors |
| `interface_shut_noshut` | Hard reset interface | All |

~10 intents × 6 vendors = ~60 templates. Built once, reused per push.

---

### 6.4.3 Multi-vendor push ordering

When a single mitigation touches devices from multiple vendors, NAPI orders pushes so traffic never lands on a not-yet-ready hop.

- Egress side first, ingress side last.
- Health-check gate between each push.
- Rollback runs in reverse order.

---

### 6.4.4 What NAPI does NOT do

- ❌ No LLM-generated CLI. Templates are engineer-vetted. LLM never types device syntax.
- ❌ No exotic changes. Only catalogued intents. Off-catalogue → operator goes to vendor portal manually.
- ❌ No silent retries. First push fails → log + alert. Operator decides.
- ❌ No cross-customer pushes. Customer Acme intent never touches Customer Beta device.
- ❌ No auto-execute. Every push waits for HITL approval token.

---

### 6.4.5 Execution flow diagram

```
Mitigation Agent
        │
        │  intent JSON + rollback JSON
        ▼
┌───────────────────────┐
│   NAPI-Write           │
│                        │
│   1. SHACL safety gate │  ← reject if violates policy
│   2. Wait for HITL     │  ← operator clicks Approve
│   3. Snapshot          │  ← NAPI-Read pulls current config
│   4. Render per vendor │  ← template + values → CLI / NetConf
│   5. Push (ordered)    │  ← NetConf / SSH / vendor REST
│   6. Verify each step  │  ← NAPI-Read confirms change applied
│   7. Watch Health 3min │  ← Health Prober watches all services
│   8. ✅ MITIGATED OR   │
│      ❌ auto-rollback   │  ← restore snapshot in reverse order
│                        │
│   Audit chain logs all │
└───────────────────────┘
```

---

### 6.5 Maintenance — sim now

In v2: Sim has a Maintenance API (`/sim/maintenance/windows`) we poll. NOC manually inserts via dev tools for demos.

In v3: swap to ServiceNow Change Module poller + carrier inbox LLM parser. Same Twin shape. No agent code changes.

---

## 7. Data model — additions to Twin

### 7.1 Catalog model (new)

```
Product
  id, kind (sdwan | cloud_connect | firewall | transport_bw)
  vendor_options [list]
  pop_eligibility [list of POPs]
  capacity_grid (Mbps tiers + price)
  lead_time_days
  carrier_dependencies [list of upstream carriers]

CarrierOption
  id, name, regions [list]
  capacity_classes, latency_class

POP
  id, city, country, region
  available_products [Product ids]
  current_load_per_link

Constraint (for parsing customer ask)
  type: vendor_lock | pop_lock | latency | bandwidth | redundancy | budget | qos_class
  value
  required: true | false
```

### 7.2 Maintenance store (new)

```
MaintenanceWindow
  id
  source: sim | servicenow | carrier_email | vendor_portal
  reference_id
  affected_devices [list]
  affected_links [list]
  affected_services [computed]
  starts_at, ends_at
  status: scheduled | active | completed | cancelled
```

### 7.3 Service Health (new)

```
ServiceHealthSample
  service_id
  timestamp
  state: GREEN | YELLOW | RED
  latency_ms, loss_pct, throughput_mbps
  contributing_signals [list of {source, value}]

ServiceIncident
  service_id
  customer_id
  started_at
  detected_via: splunk_alert | health_probe | both
  splunk_alert_id (nullable)
  servicenow_ticket_id (nullable)
  current_state: ACTIVE | MITIGATED | RESOLVED | MAINTENANCE
  sla_breach_at (computed)
  mitigation_proposals [list]
  applied_mitigation (nullable)
  resolved_at (nullable)
```

### 7.4 What we keep unchanged

TMF-638 / 639 / 629 shapes, Device, Link, Customer, Service, Wiki. No change.

---

## 8. Agent inventory

| Agent | Side | Inputs | Outputs |
|-------|------|--------|---------|
| Orchestrator | all | NL user message | Routed sub-agent invocation |
| Feasibility | pre-sales | Customer ask | Quote-ready answer: feasible / not / with relaxations |
| Sellable-BW | pre-sales + planning | POP id | Max sellable Gbps with current load + redundancy |
| Impact-Analysis | what-if | Hypothetical service insertion | Per-link, per-customer, per-SLA impact |
| Path | all | Endpoint pair + constraints | Top-N ranked paths with bottleneck/over-prov tags |
| Planning | planning | POP or region scope | Upgrade roadmap ranked by impact + capex |
| Mitigation | post-sales | ServiceIncident | Ranked reroute / failover proposals |

Each agent = LLM intent parse → Solver call → LLM explanation. Same pattern.

**Removed agents:** Troubleshooting (CLI push), Config Management, Customer Ops (notification was customer-facing), Wiki Maintainer (still scheduled, but utility role only).

---

## 9. Solver — what it does

Google OR-Tools CP-SAT, wrapped in a thin Python service.

**Inputs from Twin:**
- Topology graph
- Live load per link
- Catalog constraints (vendor, POP, carrier eligibility)
- Maintenance windows (affected resources excluded)
- Existing services + their reservations

**Question templates:**

```python
solve_feasibility(constraints) -> Feasible | Infeasible(reasons)
solve_sellable_bw(pop_id, redundancy_level) -> max_mbps
solve_path(src, dst, constraints, top_n) -> ranked_paths
solve_impact(hypothetical_service) -> affected_links, affected_services
solve_upgrade_roadmap(scope) -> ranked_upgrades
solve_mitigation(incident) -> ranked_reroutes
solve_degradation(scenario_pct) -> revised_paths
```

**Anti-hallucination guarantees:**
- LLM never computes numbers. Only parses input + writes output.
- Solver returns structured proof of feasibility or infeasibility.
- Explainer LLM gets the proof, writes the human story.

---

## 10. Workflows

### 10.1 Pre-sales feasibility (tool-loop reasoning model)

```
1. Sales engineer types into Pre-Sales Console:
   "Customer Acme wants 200 Gbps SD-WAN Paris↔Frankfurt,
    Cisco Viptela only, firewall must be Palo Alto,
    diverse paths, latency under 8ms, by July."

2. Orchestrator NL classifier routes to Feasibility Agent.

3. Feasibility Agent enters its reasoning loop. The LLM has
   tools registered: wiki.search, twin.catalog, twin.topology,
   twin.k_shortest_paths, twin.maintenance, solver.solve_feasibility,
   solver.solve_capacity_check.

   Iteration 1
     LLM thinks: "Acme is a regulated customer — check contract context first."
     Tool: wiki.search("Acme contract constraints")
     Result: "Acme requires GDPR data residency in EU; existing 200G corridor."

   Iteration 2
     LLM thinks: "EU-only is now a hard constraint. Also Acme already has
                  200G on this corridor — need to check concentration risk."
     Tool: twin.services_on_corridor(PAR, FRA, customer="Acme")
     Result: existing 200G Acme service confirmed.

   Iteration 3
     LLM thinks: "Find paths with all constraints applied."
     Tool: twin.k_shortest_paths(src=PAR, dst=FRA, k=5,
              constraints={vendor=cisco_viptela, eu_only=true,
                           max_latency_ms=8, diverse=true})
     Result: 5 paths, 3 EU-only with required diversity.

   Iteration 4
     LLM thinks: "Confirm capacity headroom on the chosen pair."
     Tool: solver.solve_feasibility(bw=200, paths=top_pair,
              service_class="sd_wan_enterprise")
     Result: feasible, both paths show ≥220 Gbps headroom.

   Iteration 5
     LLM thinks: "Maintenance check covering July delivery window."
     Tool: twin.maintenance(devices=path_devices, window="2026-07-*")
     Result: one carrier maintenance 2026-07-15, doesn't block.

   Iteration 6
     LLM thinks: "Adding 200G concentrates 400G of Acme on this corridor.
                  Worth surfacing as a proactive risk, not blocking."

   LLM synthesizes final Markdown response, attaches solver proof object.

4. EP Console renders:
   "✅ Feasible. Two EU-only diverse path pairs. €X price tier,
    5-week delivery, 6.8ms p95 latency.

    ⚠ Note: this concentrates 400 Gbps of Acme on PAR↔FRA.
    Worth offering a secondary corridor for redundancy diversity —
    happy to explore on request.

    [Solver proof: paths a-b, capacity 220/200, constraints binding: latency]"

5. Sales engineer approves → quote goes back to EP team for fulfillment.
```

Notice the LLM **chose** to check contract context, **noticed** the concentration risk, and **proposed** a follow-up. None of that was in the user's prompt. That is the reasoning.

Every number in the final Markdown traces back to a tool call. The response validator enforces this.

### 10.2 What-if + planning

```
1. EP analyst types: "If I provision 50 Gbps Paris→Frankfurt on Path 1,
   what happens to existing customers?"

2. Orchestrator → Impact-Analysis Agent.

3. Solver: insert hypothetical service. Recompute utilization.
   Cross-reference existing services + their QoS classes.
   Apply degradation rules per class.

4. Output table:
   - Link X: 30 Gbps → 80 Gbps (80% utilization)
   - O2 5G backhaul on Link X: HIGH risk, dropped-call probability
   - ContentFlex CDN on Link X: MODERATE risk, latency spike at peak

5. LLM explains, suggests mitigation:
   - Route during off-peak.
   - Or use Path 3 as overflow.
   - Or upgrade Link X to 200 Gbps before activation.
```

### 10.3 Post-sales mitigation (Level-2 with HITL execute)

```
1. Splunk fires alert: "BGP session down between PAR-CORE-01 and LON-CORE-01."

2. Splunk Adapter receives webhook (or polls saved search).

3. Twin updates oper_status. Computes affected services.

4. Maintenance check: is this device under maintenance now?
   - YES → mark MAINTENANCE, no SLA timer, no EP notify, log only.
   - NO → continue.

5. Service Health Prober (NAPI-Read) confirms degradation on affected services.

6. ServiceIncident created. SLA breach time computed.

7. Orchestrator → Mitigation Agent.

8. Mitigation Agent:
   - Read affected services from Twin.
   - Solver: solve_mitigation(incident).
   - Returns ranked reroute proposals, each with:
       human_runbook   (operator-readable steps)
       machine_intent  (structured action for NAPI-Write)
       rollback_intent (pre-declared undo)
       expected_recovery_seconds
       blast_radius (other services touched)

9. Post-Sales Board shows:
   - Incident summary
   - Customer + SLA exposure (timer ticking)
   - Top 3 mitigation options ranked by recovery time + blast radius
   - Per option: command preview (rendered from NAPI), affected services,
     rollback intent
   - Splunk alert + ServiceNow ticket links
   - Carrier ticket status (if raised)

10. EP team picks a proposal → clicks Approve.
    - HITL: single-use bcrypt token, 10-min expiry.
    - Optional second approver for high-blast-radius intents.

11. NAPI-Write pipeline executes:
    a. SHACL safety gate re-checks against current Twin state.
    b. Config snapshot via NAPI-Read.
    c. Driver pushes commands.
    d. Health Prober watches affected services.

12. Verification:
    - 3-min stable green on Health Prober → mark MITIGATED.
    - Any service still red after 3 min → auto-rollback from snapshot.

13. EP team triggers customer comms + SLA credit workflow on their end.

14. Resolved detection (continuous, separate from mitigation success):
    a. Health prober green for 3 min on all affected services? → tentative RESOLVED.
    b. Splunk alarm cleared? → supporting signal.
    c. ServiceNow ticket closed? → supporting signal.
    d. Hold-down 5 min for flap protection.
    e. All conditions stable → RESOLVED, notify EP service.restored.
```

---

## 11. EP-facing outputs (webhooks)

Only two events go out:

| Event | When | Payload |
|-------|------|---------|
| `service.degraded` | Health prober drops below GREEN, not in maintenance | service_id, customer_id, severity, expected_sla_breach_at |
| `service.restored` | Health stable GREEN for 3 min + alarm cleared | service_id, customer_id, duration_min, was_maintenance |

EP team handles customer comms, SLA credits, status page. Not our problem.

---

## 12. UI surfaces

### 12.1 Pre-Sales Feasibility Console

- Chat input top.
- Constraint chips (parsed) below input, editable.
- Result card: Feasible / Infeasible.
- Path map mini-view.
- Quote summary: price tier, lead time, primary + backup path.
- "Send to EP" button.

### 12.2 What-If + Planning Console

- Tabs: Ask VING | Topology | Sellable-BW Board | Upgrade Roadmap.
- Chat surface (NetoAI-style structured output).
- Drill: country → city → POP → device.
- Drag devices into scope.
- Suggested-prompt tiles.
- Dashboard mode (Vincent's ask): auto-running headless agents push tiles every 5 min — Top-10 bottlenecks, Sellable BW per POP, Upcoming maintenance.

### 12.3 Post-Sales Service Health Board

- Live ServiceIncident list.
- Per-incident card: customer, SLA timer, mitigation proposals, status.
- Maintenance overlay on topology.
- Carrier ticket tracker pane.
- Filter: customer / region / severity.

### 12.4 Health (`/health`)

Per-process readiness, last Splunk poll time, last health probe round.

---

## 13. Sim — what it must do in v2

Sim is no longer "fault injection demo runner." Sim is "the live world stand-in."

**Must emit:**
- Splunk-shaped events (so Splunk Adapter sees real-looking input)
- Device counter streams (so Health Prober can sample)
- ServiceNow-shaped tickets (for ticket lifecycle)
- Maintenance windows (so we can demo maintenance logic)
- Catalog data (so Feasibility has products to query)
- Carrier lead times + price tiers
- Realistic load patterns (peak hours, weekly cycles)

**Must NOT do anymore:**
- Fault-injection control plane visible to UI
- `_active_fault` field on devices (truth is now external — we never have it)
- CLI grader for NAPI

Sim is invisible to EP team. Only used for development + demo. Behind the scenes, it speaks the Splunk protocol.

---

## 14. Audit + safety (Level-2 model)

Because Level-2 means we DO execute mitigations through NAPI-Write, audit + safety are first-class.

**Audit chain records:**
- Every Solver invocation (inputs hash + output hash + timestamp).
- Every Mitigation proposal generated.
- Every HITL approval (operator id, token id, timestamp).
- Every NAPI-Write push (device, intent, rendered commands, snapshot id).
- Every rollback.
- Every quote sent from Feasibility Console.

**HITL gate (kept):**
- Single-use bcrypt token per approval.
- 10-min expiry.
- Two-person rule optional, configurable per intent severity.
- Approval payload signed; tamper detection at execution time.

**Safety gates:**
- **SHACL pre-check** on every intent before render. Catches policy violations.
- **Solver-only intents.** No LLM-generated CLI ever reaches NAPI-Write.
- **Snapshot before push.** Always.
- **Rollback intent pre-declared.** Mitigation Agent must emit it.
- **Health Prober re-check.** Mitigation declared MITIGATED only after 3-min stable green.
- **Auto-rollback** on Health Prober regression within 3-min window.

---

## 15. Removed concepts and why

| Concept | Why removed |
|---------|-------------|
| Zero-cheat boundary | We never have fault truth. Splunk + health probe are our world. Nothing to leak. |
| Fault catalogue scenarios | Faults come from Splunk. We don't author them. Sim still emits synthetic faults but as a development stand-in, not a curated demo catalogue. |
| Free-form CLI agent proposals | Mitigation Agent emits structured intent JSON; NAPI-Write renders the CLI. LLM never authors vendor commands directly. |
| Config Management Agent | Out of scope. |
| Troubleshooting Agent (CLI proposer) | Replaced by Mitigation Agent (intent-based, solver-backed). |
| Customer Ops Agent (notification writer) | EP team owns customer comms. Impact-mapping reader logic stays. |
| Sim Console | No more fault inject UI for demos. Sim runs headless. |
| TMF-640 Service Activation | We don't activate orders. EP does, in its own catalog system. |

---

## 16. Migration plan from current Netgraph

### Phase 1 — Archive (1-2 days)
**Move, do not delete.** Follow repo pattern (`archive/ui/`, `archive/ui-v2/`).

- `git mv src/agents/troubleshooting archive/v1_2026-06-08/agents_troubleshooting/`
- `git mv src/agents/customer_ops/writer/* archive/v1_2026-06-08/customer_ops_writer/` (keep reader parts under `src/agents/customer_ops/` for impact mapping)
- `git mv src/sim/scenarios archive/v1_2026-06-08/sim_scenarios/` (fault-injection engine + routes)
- `git mv ui/sim archive/v1_2026-06-08/ui_sim/`
- Drop fault-injection route registrations from `src/sim/main.py` (leave file).
- Drop `_active_fault` field on Device (`src/sim/internal_truth.py`); keep file for telemetry plumbing.
- Keep `src/napi/` in place — write side stays per Level-2 lock. Only rename `executor.py` → `intent_executor.py` later in Phase 3 to signal new intent-only contract.
- Each archived directory gets a top-level `ARCHIVED.md` stating reason + date + which doc supersedes it.

### Phase 2 — Reshape (3-5 days)
- Rename `src/ingest/` → `src/splunk_adapter/`. Adapt routes for Splunk REST poll + alert webhook receiver.
- Split `src/napi/` into `src/napi/read/` (multi-protocol pullers + Health Prober) and `src/napi/write/` (intent executor, snapshot, rollback, drivers). Old `executor.py` → `write/intent_executor.py` with new contract: accepts solver-produced intent JSON only.
- Add `src/twin/store/catalog.py`, `src/twin/store/maintenance.py`, `src/twin/store/service_health.py`.
- Add `src/solver/` package with OR-Tools wrapper.
- Add solver routes under `src/agents/solver/`.

### Phase 3 — Rebuild agents (5-7 days)
- New: Feasibility, Sellable-BW, Impact-Analysis, Path, Planning, Mitigation.
- Each agent: thin LLM intent parse → Solver call → LLM explain.
- Remove Orchestrator's old routing table; add new one.

### Phase 4 — Sim re-purpose (2-3 days)
- Sim now emits Splunk-shaped events into Splunk Adapter (HTTP POST to `/splunk/alert`).
- Sim emits catalog + maintenance windows.
- Sim drops fault-injection UI; runs headless on start.

### Phase 5 — UI rebuild (5-7 days)
- Three-tab EP Team Console.
- Reuse existing topology canvas component.
- New chat-with-structured-output renderer for What-If.

### Phase 6 — Wire-up + demos (3 days)
- End-to-end: NL ask → Solver → LLM → result, for each of the three sides.
- Smoke tests per agent.
- Demo scripts for pre-sales, what-if, post-sales.

**Rough total: 3-4 weeks engineering.**

---

## 17. Open questions to lock before build

1. **Catalog scope for v2:** SD-WAN + Cloud Connect + Firewall + transport BW only? Confirm before solver work.
2. **Mitigation execution:** Level-2 locked — Netgraph proposes intent JSON, operator approves, NAPI-Write pushes with snapshot + rollback. Confirm.
3. **Splunk integration mode:** poll only, webhook only, or both? Recommended both.
4. **Real Splunk schema sample:** need one event to design adapter normalisation. Mock from sim until provided.
5. **EP catalog source:** real API to read, or mock for v2?
6. **Maintenance UX:** read-only from Network team's change system. Confirm.

**Out of scope for v2 (locked):**
- Orange SSO. Authentication mechanism deferred. v2 ships with placeholder auth.
- Multi-tenant isolation.
- Customer-facing UI.
- Real device drivers (sim_driver only).
- HA / DR.
- Cost / commercial model.
- Extra agents beyond the six listed in §22.7.
- No-code agent builder (Phase B / v3).

---

## 18. Definition of done for v2

- [ ] Sales engineer types a 200-word customer ask → receives feasible/infeasible verdict with reasoning in under 30 seconds.
- [ ] EP analyst asks "what can I sell at Paris today" → gets number with breakdown.
- [ ] EP analyst asks "if I add 50 Gbps Paris→Frankfurt on Path 1, what happens to existing customers" → gets per-customer impact table.
- [ ] Splunk fires a fault (sim today) → within 60 seconds, ServiceIncident created, mitigation proposals visible on Post-Sales Board.
- [ ] Maintenance window covering the affected device suppresses the SLA timer.
- [ ] Health prober green for 3 min auto-marks ServiceIncident RESOLVED.
- [ ] `service.degraded` and `service.restored` webhooks fire to a mock EP endpoint.
- [ ] No solver output relies on LLM arithmetic. Audit log proves it.

---

## 20. NetoAI feature incorporation (mapped to EP-centric model)

Source: 52 parity items from `docs_netgraph/Neto Ai_Demo/netoai_parity_gaps.md` cross-referenced with the May demo transcript and Vincent's asks. Reframed for EP-centric scope. Numbering preserved (A1, B2, D1, etc.) so existing parity docs remain navigable.

### 20.1 Layer A — Data model (all 11 KEEP)

Without these fields the solver cannot answer the demo's questions. Every item lives in Twin under new stores added in §3 (Add list).

| ID | Field | Why EP needs it | Where it lives |
|---|---|---|---|
| A1 | Per-link `latency_ms` on `:CONNECTED_TO` | Latency-bounded path search (Vincent Q on 10ms constraint). Feasibility + Path agents. | `src/twin/store/neo4j_client.py` |
| A2 | Per-port rolling downtime (`_30d`, `_180d`) | "Total Downtime" column in path table. Planning + Sellable-BW reliability inputs. | `src/twin/store/historian.py` |
| A3 | `provisioning_class ∈ {bottleneck, healthy, over_provisioned}` on links | Sellable-BW reasoning. Planning ROI rank. | Derived on link read |
| A4 | `reliability_3m_pct` per link | Path ranking. Mitigation choice. | Derived from A2 + capacity warnings |
| A5 | `service_class` enum + sensitivity profile on services | Impact-Analysis differentiation (CDN vs 5G — Vincent praised this). | `src/twin/store/postgres_client.py` |
| A6 | `service_path` ordered interface list | Impact-Analysis "which services share Path 1". | Refreshed on topology change |
| A7 | Pre vs post utilization snapshot per hop | Impact-Analysis output table. | Engine already emits; UI consumes |
| A8 | `expected_failover_seconds` per backup path | Mitigation Agent output ("5–10 min interruption"). | Per-vendor lookup table |
| A9 | `impact_severity ∈ {high, medium, low}` | Post-Sales board severity column. | Impact-Analysis output schema |
| A10 | `sr_policy_id` on links | If EP sells SR-based services. Default nullable; activate when first SR-product onboards. | Neo4j edge attr |
| A11 | `flex_algo_id` on links | Same. Optional. | Neo4j edge attr |

### 20.2 Layer B — Algorithms (all 10 KEEP, now CP-SAT-backed where applicable)

Major change from old parity plan: deterministic CP-SAT solver replaces ad-hoc graph walks for B2, B7, B10. LLM never does the math.

| ID | Function | Solver type | Used by |
|---|---|---|---|
| B1 | k-shortest paths with metrics rollup | Yen's algorithm + metric merge | Path Agent |
| B2 | Sellable-BW with redundancy + overlap detection | **CP-SAT** (path-pair enumeration + min-cut) | Sellable-BW Agent |
| B3 | Edge-overlap map across k paths | Graph traversal | Sellable-BW Agent |
| B4 | Passive IGP routing simulator (`routing_mode: isis | sr_policy | flex_algo`) | Dijkstra + SR override | Impact-Analysis |
| B5 | Latency-bounded path constraint | Constraint solver | Feasibility + Path |
| B6 | Per-service-class impact rules | Rule table (CDN: latency_warn=20ms, 5G: 10ms; etc.) | Impact-Analysis |
| B7 | Reroute feasibility under link failure | Graph re-solve + vendor failover table | Mitigation Agent |
| B8 | Reliability worst-case projection | Statistical model from A2 + utilization slope | Planning Agent |
| B9 | SLA-breach risk at provisioning time | Threshold check vs service contract | Feasibility + Impact |
| B10 | Global upgrade roadmap | **CP-SAT** (rank by severity × revenue × capex) | Planning Agent |

### 20.3 Layer C — APIs (all 10 KEEP)

All routes land under Twin (port 8003). No public webhooks beyond the two EP-facing ones (§11).

| ID | Endpoint | Consumed by |
|---|---|---|
| C1 | `GET /twin/paths?src=&dst=&k=5&include=metrics,bottlenecks,downtime` | Path Agent |
| C2 | `POST /twin/sellable-bandwidth` | Sellable-BW Agent |
| C3 | `POST /twin/what-if/service` | Impact-Analysis |
| C4 | `POST /twin/what-if/degradation` | Impact-Analysis |
| C5 | `POST /twin/what-if/customer-impact` | Impact-Analysis |
| C6 | `GET /twin/upgrade-roadmap` | Planning Agent |
| C7 | `GET /twin/reliability/{link}` | Planning Agent |
| C8 | `GET /twin/services/{id}/path` | Multiple |
| C9 | `GET /twin/customer-impact/{service_id}` | Post-Sales board |
| C10 | `POST /twin/what-if/narrate` | EP Console rendering |

### 20.4 Layer D — Agents (10 KEEP, 1 reframed)

| ID | Mechanism | Status | Notes |
|---|---|---|---|
| D1 | NL intent router (prompt → agent classifier) | KEEP | Orchestrator's core. Routes to Feasibility / Sellable-BW / Impact / Path / Planning / Mitigation. |
| D2 | Path Agent ("top 5 paths") | KEEP | Wraps C1. |
| D3 | Sellable-BW Agent | KEEP | Wraps C2. |
| D4 | Conversation session state (multi-turn) | KEEP | Postgres-backed. Threads scope + history across turns. |
| D5 | Drag-drop scope-to-context | KEEP | Selected devices = locked context. |
| D6 | Typo / device-name fuzzy match | KEEP | Levenshtein ≤2 + neighbour suggestion. |
| D7 | Long-form Markdown response template | KEEP | NetoAI shape: Path-by-path → Key Findings → Recommendations → Final Verdict. |
| D8 | Model-tier picker (concise vs SOP-grade) | KEEP | Pre-Sales prefers SOP-grade for quote justification; Post-Sales prefers concise. |
| D9 | Continuous background mode (auto-dashboard) | KEEP | Vincent's explicit ask. Powers What-If + Planning tab tiles + Post-Sales board. |
| D10 | Service-class-aware reasoning | KEEP | Inject `service.class + sensitivity_profile` into prompts. |
| D11 | **SLA-renegotiation → SLA-risk flag (REFRAMED)** | RESHAPE | EP team owns renegotiation decisions. Our output: `sla_risk: {service_id, current_target, projected_breach_minute, severity}`. EP decides whether to renegotiate. |

### 20.5 Layer E — UI (14 KEEP, 1 reshaped — E1)

| ID | Mechanism | Reframe for EP-centric |
|---|---|---|
| E1 | Chat-first home | **RESHAPE.** Not chat-first. Three explicit tabs (Pre-Sales / What-If+Planning / Post-Sales). Each tab has a chat surface inside, but the tab structure is fixed. |
| E2 | Hierarchical device tree (country → city → building → rack → device) | KEEP — lives in What-If + Planning tab. |
| E3 | Drag-drop scope chips | KEEP — same tab. |
| E4 | Suggested-prompt tiles on empty chat | KEEP — per-tab tiles tailored to that side. Pre-Sales tiles: "Can I sell 200G Paris→Frankfurt?"; What-If tiles: "Max sellable at Paris today?"; Post-Sales tiles: "Active SLA risks?" |
| E5 | Multi-tab chat workspaces | KEEP — inside What-If tab. |
| E6 | Long-form Markdown response renderer | KEEP — all three tabs use it. |
| E7 | Per-turn thumbs / share / copy (CSAT) | KEEP — telemetry for tuning. |
| E8 | Model-tier dropdown in chat input | KEEP — per D8. |
| E9 | "Analyzing…" streaming indicator | KEEP — token-by-token render. |
| E10 | Backbone Health + Upgrade Roadmap dashboard | KEEP — centrepiece of Planning side. |
| E11 | Trust panel (model card, audit-chain integrity, override count) | KEEP — EP team needs to trust answers. Source = audit chain + solver coverage stats. |
| E12 | What-if narration renderer | KEEP — drives What-If tab response display. |
| E13 | Sellable-BW verdict view | KEEP — explicit panel inside Pre-Sales + What-If. |
| E14 | Right-side scope panel | KEEP — companion to chat in What-If tab. |
| E15 | Customer-impact table renderer | KEEP — Post-Sales board + Impact-Analysis output. |

### 20.6 Layer F — Admin (all 5 DROP except F5 lightweight)

| ID | Mechanism | Decision |
|---|---|---|
| F1 | App registry / tile library | DROP — single-tenant, no multi-app marketplace. |
| F2 | App-Disco wizard (Swagger → callable APIs in 15 min) | DROP — no third-party app onboarding. |
| F3 | Per-app API explorer | DROP. |
| F4 | No-code agent builder | **DEFER to Phase B (v3).** v2 ships engineer-facing agent registry (drop a directory + YAML); Phase B adds a no-code UI that writes to the same registry contract. Real value when 5+ Orange teams want bespoke agents (Maintenance, Compliance, Cost Optimization, etc.). Same YAML contract = no re-architecture. See §22.4. |
| F5 | Metrics tile (queries, latency, CSAT, KG size) | KEEP **lightweight** — single tile inside admin sub-page. Already speced in `iter14_f5_ui_brief.md`. |

### 20.7 Layer G — Cross-cutting (all 4 KEEP)

| ID | Mechanism | Why |
|---|---|---|
| G1 | Graph-DB scale benchmark (10K nodes, p95 < 200 ms) | Vincent's 500-node question. Must hold under EP's real fleet size. |
| G2 | Scope-filter enforcement on every twin tool | Keeps queries fast at scale. |
| G3 | LLM math reliability narrative | **Stronger now.** Architecturally enforced: solver does numbers, LLM only narrates. Surface in Trust Panel (E11). |
| G4 | Per-agent p95 latency SLO | Demo responses arrived in 30–60s. EP team needs the same. |

### 20.8 Mapping Vincent's 14 demo asks to EP-centric features

Each "ask" in the meeting maps to a concrete feature in the EP-centric build. Confirms no demo-quality regression.

| # | Vincent's ask (demo timestamp) | EP-centric tab | Feature(s) |
|---|---|---|---|
| 1 | Smart cost management (00:00) | Planning | B10 + C6 + E10 |
| 2 | Sellable bandwidth per POP (09:00) | Pre-Sales + What-If | D3 + B2 + C2 + E13 |
| 3 | Upgrade roadmap (00:00) | Planning | B10 + C6 + E10 |
| 4 | Non-disruptive integration (01:00) | All | §2.1 adapter-only principle |
| 5 | Live network state (05:00) | All | §6.1 Splunk + §6.2 NAPI-Read |
| 6 | Path analysis Paris↔London (07:00) | What-If | D2 + B1 + C1 |
| 7 | Worst-case impact with current load (23:00) | What-If | B4 + B6 + C3 + E12 |
| 8 | 10% degradation what-if (24:00) | What-If | B4 + C4 |
| 9 | ISIS-metric shortest path (26:00) | What-If | B4 + A10 + A11 |
| 10 | Per-customer impact differentiation (31:00) | What-If + Post-Sales | A5 + B6 + E15 |
| 11 | SLA renegotiation suggestions (35:00) | Post-Sales | D11 reframed: `sla_risk` flag, EP decides |
| 12 | Global snapshot (less verbose, dashboard) (36:00) | Planning + Post-Sales | D9 + D8 + E10 |
| 13 | Scale to 500+ nodes (40:00) | All | G1 + G2 |
| 14 | Hallucination control (20:00, 53:00) | All | G3 — solver math + Trust Panel E11 |

All 14 covered. No regression vs the demo.

### 20.9 Feature-incorporation summary

| Layer | Demo items | Keep v2 | Reshape | Defer to v3 | Drop |
|---|---|---|---|---|---|
| A — Data model | 11 | 11 | 0 | 0 | 0 |
| B — Algorithms | 10 | 10 (CP-SAT-backed) | 0 | 0 | 0 |
| C — APIs | 10 | 10 | 0 | 0 | 0 |
| D — Agents | 11 | 10 | 1 (D11 → SLA risk flag) | 0 | 0 |
| E — UI | 15 | 14 | 1 (E1 → dashboard-first three tabs) | 0 | 0 |
| F — Admin | 5 | 1 (F5 light) | 0 | 1 (F4 no-code) | 3 |
| G — Cross-cutting | 4 | 4 | 0 | 0 | 0 |
| **Total** | **66** | **60** | **2** | **1** | **3** |

**Effort estimate** under old parity plan was ~99 dev-days (1 dev) for 52 items. New scope adds ~10 days for the EP-glue layer (Splunk Adapter changes, two outbound webhooks, three-tab UI, EP catalog adapter) and removes ~15 days of admin-platform work. Net: **~94 dev-days, 11–13 calendar weeks for one dev** (less with parallel work).

---

## 21. Dashboard-first UI (reframe of E1)

Original parity plan had a chat-first home (NetoAI demo style). Vincent's 36:00 ask explicitly demanded a global snapshot dashboard. Reframe: **each of the three tabs opens with a live dashboard. Chat is a panel that drills in from tiles.**

### 21.1 Pre-Sales tab dashboard

Tiles:
- **Open quotes** (47), **Feasible** (38), **Blocked** (9), **Pipeline value** (€12.4M).
- **Top blockers this week** — ranked list (e.g. "Paris→London 200G+: 14 quotes blocked").
- **Recent quotes** — last 10 with feasible/infeasible verdict + age.
- **Quote turnaround p95** — SLO tile.

Click any blocker → opens chat thread pre-scoped to that constraint.

### 21.2 What-If + Planning tab dashboard

Tiles:
- **Top-10 bottlenecks heatmap** — link names, utilization %, fix cost.
- **Sellable BW per POP** — POP × max × used table, breach flagged.
- **Upgrade Roadmap (next 90 days)** — ranked by ROI.
- **Reliability hotspots** — links with > 2 flaps in 30 days.
- **Upcoming maintenance** — windows in next 7 days.
- **Recent what-if queries** — for re-running.

Drill: click a bottleneck → chat thread pre-scoped to that link with the right prompt template.

### 21.3 Post-Sales tab dashboard

Tiles:
- **Active Incidents** — each with SLA timer, mitigation proposal, Approve/Defer actions.
- **Last 24h** — incidents detected / mitigated / rolled back, mean recovery.
- **Carrier tickets** — count by carrier, escalated count.
- **Service health heatmap by region** — EMEA / NA / APAC strip with availability %.
- **SLA exposure** — running total of credit risk.

Drill: click an incident → chat thread pre-scoped to that ServiceIncident.

### 21.4 Chat surface — panel, not page

- Collapsible bottom panel of every tab.
- Click-to-expand to half-screen.
- Chat history persists per-tab.
- Dashboard tiles are **drillable** — click drops a pre-scoped prompt into chat.
- Drag-drop device chips from §E2 tree into chat scope.

### 21.5 Tiles are agent-fed (D9 from parity plan)

Each tile = output of a continuously-running agent in background mode.

| Tile | Fed by | Cadence |
|---|---|---|
| Top-10 bottlenecks | Planning Agent | 5 min |
| Sellable BW per POP | Sellable-BW Agent | 15 min |
| Upgrade Roadmap | Planning Agent | 1 hour |
| Active Incidents | Mitigation Agent | event-driven (Splunk) |
| Service health heatmap | Health Prober | continuous |
| Quote pipeline | Feasibility Agent | event-driven (new quote) |

Agents work invisibly. User sees results, asks follow-ups via chat when curious.

---

## 22. Agent reasoning model — tool-loop, not pipeline

### 22.1 Why this matters

A naive pipeline (LLM-parse → solver → LLM-explain) makes the LLM a translator. The reasoning lives in the solver alone. That under-uses the LLM and produces shallow answers.

Real agents reason: they pick which tools to call, in what order, examine intermediate results, iterate, and synthesize. The LLM owns **strategy + tactics + synthesis**. The solver owns **math + action templates**.

### 22.2 The loop

```
prompt
   │
   ▼
LLM with registered tools:
  - twin.* (catalog, topology, services, maintenance, health)
  - napi_read.* (interface state, config diffs, BGP table)
  - solver.* (feasibility, sellable_bw, impact, paths, roadmap, mitigation)
  - wiki.* (RAG retrieval)
  - splunk.* (event history)
   │
   ▼
LLM thinks → picks next tool call → executes
   ▲                                       │
   └──────── examines result ──────────────┘
   │
   (repeat until LLM has enough)
   │
   ▼
LLM synthesizes final Markdown
   │
   ▼
Response validator: every number must trace to a tool result
   │
   ▼
Output: Markdown + solver proof object + tool call audit trail
```

### 22.3 Safety nets

| Guarantee | Mechanism |
|---|---|
| LLM never computes a number | Response validator parses Markdown, rejects numerics not present in any tool result hash. Per-response, hard gate. |
| LLM never writes vendor CLI | Mitigation Agent emits structured intent JSON only. NAPI-Write renders. Same gate as §6.4. |
| LLM cannot loop forever | Hard cap per agent class: max 10 tool calls, max 30 seconds. Configurable per agent. |
| LLM can abstain | If confidence threshold not met after N iterations, agent returns `INSUFFICIENT_DATA` with what it tried. |
| Proactive suggestions are flagged | LLM's unprompted advice rendered as "Suggested follow-up:" — distinct from the direct answer. |
| Every tool call audited | Input hash + output hash + tool name + timestamp logged. Full replay possible. |
| Proof object attached | Every response carries the solver's binding-constraint set + chosen artefacts. Engineers can verify the math chain. |

### 22.4 Agent registry pattern (engineer-facing — Phase A)

Adding a new agent = drop a directory + YAML:

```
src/agents/
├── _base/
│   └── agent.py                    ← BaseAgent + tool-loop runtime
├── feasibility/
│   ├── agent.py
│   ├── prompts/v1.md
│   └── config.yaml
├── mitigation/
│   └── ...
├── maintenance/                    ← NEW agent example
│   ├── agent.py
│   ├── prompts/v1.md
│   └── config.yaml
└── registry.py                     ← auto-discovers subdirs at startup
```

`config.yaml`:
```yaml
name: maintenance
intent_keywords: [maintenance, planned, downtime, change-window]
tools:
  - twin.maintenance_store
  - twin.services
  - solver.reroute_feasibility
  - napi_read.config_diff
triggers:
  - schedule: every 5min
  - event: maintenance.window.starting_in_24h
model_tier: explainable
output_schema: prompts/maintenance/v1_schema.json
max_iterations: 8
budget_seconds: 20
```

Orchestrator auto-discovers. No code changes anywhere else.

Future-phase agents are explicitly **out of scope for v2.** The registry pattern simply leaves the door open. v2 ships six agents only (see §22.7).

### 22.5 No-code agent builder (Phase B — v3)

Phase B builds a UI that writes the same YAML + a templated Python skeleton to the same registry. No runtime re-architecture.

Required components:

| Component | What it does |
|---|---|
| Agent CRUD UI | name, description, prompts, scope, triggers |
| Tool picker | multi-select from registered twin / solver / napi_read tools |
| Document upload | drop PDFs/Markdown for RAG context |
| Prompt editor | placeholder helpers, variable autocomplete |
| Test runner | replay against historical data before deploy |
| Approval workflow | admin role gates new agent deployment |
| Sandbox runner | read-only scope, can't escalate, time-budgeted |
| Audit hook | every run logged to the existing chain |

Phase B effort: ~2–3 weeks engineering on top of Phase A. Not in v2 scope.

### 22.6 Worked example showing reasoning depth

Compare pipeline vs tool-loop for `"Can I sell 200G PAR↔FRA to Acme?"`

**Old pipeline path:**
1. Parse: `{src: PAR, dst: FRA, bw: 200, customer: Acme}`
2. Solver: `solve_feasibility(...)` → feasible
3. Explainer writes Markdown.

LLM never thought.

**Tool-loop path (what the agent actually does):**

| Iter | LLM thinks | Tool called | Result |
|---|---|---|---|
| 1 | "Acme is regulated — check contract." | `wiki.search("Acme contract")` | "GDPR EU-only; existing 200G corridor" |
| 2 | "EU-only is binding. Check existing corridor load." | `twin.services_on_corridor(PAR, FRA, "Acme")` | existing 200G confirmed |
| 3 | "Find paths under all constraints." | `twin.k_shortest_paths(..., constraints={vendor: cisco_viptela, eu_only, max_latency: 8, diverse})` | 5 paths, 3 EU-only with diversity |
| 4 | "Confirm capacity." | `solver.solve_feasibility(bw=200, paths=top_pair)` | feasible, 220 Gbps headroom |
| 5 | "Maintenance in July window?" | `twin.maintenance(devices, "2026-07-*")` | one window, doesn't block |
| 6 | "Adding 200G concentrates 400G of Acme here — proactive risk to surface." | (no tool, internal note) | flagged |

Final Markdown includes the verdict, the proof, AND the unprompted risk note about concentration.

That is the difference between **answering a question** and **doing the engineer's thinking with them**.

### 22.7 Agent class taxonomy in v2

Six agents land in v2 reasoning-loop mode. All share the same `BaseAgent` runtime.

| Agent | Trigger | Primary tools |
|---|---|---|
| Feasibility | NL prompt via Pre-Sales | twin.catalog, twin.topology, solver.solve_feasibility, wiki.search |
| Sellable-BW | NL prompt or scheduled tick | twin.k_shortest_paths, solver.solve_sellable_bw, twin.maintenance |
| Impact-Analysis | NL prompt via What-If | twin.services_on_corridor, solver.solve_impact, solver.solve_degradation |
| Path | NL prompt | twin.k_shortest_paths, solver.solve_paths |
| Planning | Scheduled tick or NL prompt | solver.solve_roadmap, twin.reliability, twin.upgrade_costs |
| Mitigation | Splunk event | twin.affected_services, solver.solve_mitigation, napi_read.config_diff |

Each picks its tool composition per question.

---

## 23. LLM swap-ability

The architecture is decoupled from the LLM. The split between solver (math) and LLM (language + strategy) means models swap with minimal effort.

### 23.1 What stays the same regardless of LLM
- Solver math
- Twin data model
- Adapters (Splunk, NAPI-Read, ServiceNow)
- Three-tab UI
- Tool-loop runtime
- Safety gates
- Audit chain

### 23.2 What changes with a better LLM (e.g. T-SLAM)
- NL parsing accuracy improves → fewer re-asks.
- Carrier email extraction improves → fewer missed maintenance windows.
- Multi-step reasoning more reliable → better tool sequencing.
- Reasoning-mode Markdown gets closer to true SOP/MOP quality.
- Could unlock new agents (e.g. Anomaly Storyteller) where current model accuracy is borderline.

### 23.3 What does NOT change
- Solver remains source of truth for numbers (T-SLAM still hallucinates, just less).
- HITL on NAPI-Write stays.
- Audit chain stays.
- Markdown response validator stays (any model can still drift on numbers).

### 23.4 Integration effort for an LLM swap
~3 dev-days: add model to LiteLLM config, register per-agent model preference, update Trust Panel copy. No code changes in solver, twin, adapters, or UI.

### 23.5 Hybrid model routing (future option)
- T-SLAM for telecom-heavy parsing + narrative.
- Generic LLM for vanilla queries (cheaper).
- Per-query model selection driven by Orchestrator NL classifier confidence.

This is the **architectural moat** Vincent kept circling around. NetoAI's defensibility is their T-SLAM model. Ours is the architecture itself: numbers are provable regardless of model.

---

## 25. Real-world tools we plug alongside (not replace)

**Mental model:** the network is like a country-wide road system. Routers are intersections. Links are roads. Services are delivery routes. Path changes are detours.

In real life, big telcos use **many controllers** — software dashboards that engineers log into to manage parts of the network. Each brand has its own controller.

### 25.1 Office-edge controllers (smart software-defined network for offices)

Manages the box Orange installs at each customer location.

| Controller (product) | Brand | What it does (plain) |
|---|---|---|
| **vManage / SD-WAN Manager** | Cisco | Dashboard for Cisco's office-edge boxes. Engineer picks "send traffic via path 3 instead of path 1," clicks Apply. |
| **Versa Director** | Versa Networks | Same idea, different brand. |
| **FortiManager** | Fortinet | Same, Fortinet brand. |
| **Aruba Orchestrator** | HPE (Silver Peak) | Same, HPE brand. |

### 25.2 Backbone controllers (the big highways between cities)

Manage the powerful routers between major cities.

| Controller | Brand | What it does (plain) |
|---|---|---|
| **SR-PCE** (Segment Routing Path Computation Element) | Cisco | Computes a specific path through the highway network and tells every intersection to expect that traffic. Like a GPS that pre-arranges all the traffic lights. |
| **Crosswork** | Cisco | The umbrella dashboard above SR-PCE. |
| **NorthStar / Paragon Automation** | Juniper | Juniper's equivalent. |
| **Nokia NSP** (Network Services Platform) | Nokia | Nokia's equivalent. |

### 25.3 Optical controllers (the actual glass fibre cables underground)

| Controller | Brand |
|---|---|
| **Crosswork Optical Network Controller** | Cisco |
| **MCP** (Manage, Control, Plan) | Ciena |
| **WaveSuite** | Nokia |

### 25.4 The "translator" above all the above

A real backbone has Cisco AND Juniper AND Nokia mixed together. Engineers don't want to learn three different dashboards. So big telcos run a **service orchestrator** — a master dashboard that speaks all the vendor languages.

| Translator | Brand | What it does |
|---|---|---|
| **Cisco NSO** (Network Services Orchestrator) | Cisco (manages multi-vendor) | Engineer writes "give customer Acme 200 Gbps from Paris to Frankfurt." NSO figures out which Cisco + Juniper + Nokia commands are needed and pushes them all. |
| **Blue Planet** | Ciena | Same idea, different stack. |

Most big European telcos run something like Cisco NSO at the top.

### 25.5 Standards-based "automatic detour" features (no controller needed)

Built into the router itself. Pre-computes a backup route. When the main road breaks, switches in milliseconds — no human, no controller.

| Feature | Plain meaning |
|---|---|
| **BFD** (Bidirectional Forwarding Detection) | Router pings the next-hop every 50 ms. If 3 pings miss, declares the road broken — much faster than waiting for a routing protocol to notice. |
| **MPLS Fast Reroute (FRR)** | Pre-computed backup route. When main breaks, switches in 50 ms. |
| **LFA / TI-LFA** (Loop-Free Alternate / Topology-Independent LFA) | Pre-computed alternate next-hop, modern variant works in Segment Routing networks. |
| **ECMP** (Equal-Cost Multi-Path) | When two equally good paths exist, traffic spreads across both. If one breaks, the other absorbs. |

These run 24/7 without anyone touching them.

### 25.6 What Orange Business likely runs (educated guess)

- **Cisco vManage** for office-edge SD-WAN.
- **Cisco NSO** as the master translator.
- **Cisco SR-PCE + Crosswork** for the backbone.
- **Ciena MCP** for the underground fibre.
- **ServiceNow** for tickets and approvals.
- **Splunk** for logs.

---

## 26. How Netgraph talks to the network (parallel-mode integration)

### 26.1 What "parallel" means

Netgraph **sits next to** these controllers, not above or below. It uses **the same doors a human engineer uses**.

**Delivery-company analogy:**
- **Vans + drivers** = routers and devices.
- **Dispatch office** = the controller (Cisco NSO, vManage, etc.). Where humans go to give orders.
- **Engineer** = a dispatcher who logs into the office and types orders.
- **Netgraph** = **another dispatcher account**. Same login, same screen, same buttons. The office can't tell whether a human or Netgraph is sending the order.

So Netgraph is an extra dispatcher with its own badge. Not the boss, not a driver. A peer.

### 26.2 The three push paths

When NAPI-Write needs to change something, three options exist:

**Path A — through the central translator (Cisco NSO).** Recommended for production.
1. Netgraph has a service account with API credentials for NSO.
2. Netgraph calls NSO's REST API: "change link metric on PAR-CORE-01 to 1000."
3. NSO checks: is this account authorized? Yes.
4. NSO figures out which vendor commands are needed.
5. NSO pushes to the device.
6. NSO's internal database stays accurate.
7. NSO's audit log shows the change.

A human would have done the same thing through NSO's web UI. Same buttons, same audit entry.

**Path B — through the office-edge controller (Cisco vManage).** Used for SD-WAN-specific changes.

**Path C — directly to the device (NETCONF protocol).** Used in lab / sim / emergency. Not recommended for production because the controller's database goes out of sync.

### 26.3 What "parallel" rules out

Two things Netgraph deliberately does **not** do:

- **Not "above"** — Netgraph doesn't orchestrate NSO at the strategy level. NSO is the boss of the network; Netgraph is one of its consumers. Replacing NSO would violate the adapter-only principle.
- **Not "below"** — Netgraph doesn't bypass controllers and go straight to devices in production. That makes NSO's view of the network inaccurate, which breaks every other tool that depends on NSO.

"Parallel" = same level as a human engineer, same APIs, same authorization, same audit trail.

### 26.4 The full chain — end to end

When EP team wants something done:

1. Question lands in Post-Sales board.
2. Mitigation Agent decides: "shift the ISIS metric on link X."
3. Agent emits intent JSON.
4. EP operator approves.
5. NAPI-Write picks a path (NSO / vManage / direct, based on what's available).
6. NAPI-Write calls the API with the command translated for that controller.
7. Controller pushes to the device.
8. Device routes traffic differently.
9. Health Prober watches for 3 minutes.
10. Audit chain records every step.
11. `service.restored` webhook fires to EP.

The "telling what to do" happens at step 6. Netgraph tells the **controller**, the controller tells the **device**. Two hops.

---

## 27. Requirements from Network team (the asks)

For Netgraph v3 (real network deployment). v2 simulates these — see §28.

### 27.1 Read access (intake adapters)

| What we need | From which system | Why | Auth method |
|---|---|---|---|
| Splunk REST API access (HTTP Event Collector + saved-search query) | Splunk Enterprise / ITSI | Fault and event intake | Token + read-only role |
| Splunk alert webhook target | Splunk Alert Actions config | Fast-path fault delivery | One-time addition to alert action list |
| ServiceNow Change Management REST API | ServiceNow | Maintenance window intake | Service account + read-only role on Change table |
| ServiceNow Incident table read | ServiceNow | Ticket lifecycle tracking | Same service account |
| Shared maintenance inbox (IMAP / Microsoft Graph) | Mail server | Parse carrier maintenance emails | Read-only mailbox subscription |
| EP catalog API | EP team's catalog system | Product, POP eligibility, carrier mappings | Read-only API key |
| Vendor controller read APIs (NSO, vManage, optical) | Each controller | Live device state, BGP/SR state, config diffs | Service account per controller, read role |
| SNMP read community / SNMPv3 user | Devices direct | Counter polls (when controller doesn't carry the data) | Read-only community/user, restricted MIB views |
| NetConf read sessions | Devices direct | Pull config diffs, routing tables | SSH key + read-only NETCONF role |

### 27.2 Write access (intent execution)

| What we need | From which system | Why | Auth method |
|---|---|---|---|
| NSO REST API write | Cisco NSO | Push intent JSON-translated commands | Service account + change-management role limited to managed device groups |
| vManage REST API write | Cisco SD-WAN | SD-WAN policy/tunnel changes | Service account, scoped role |
| Direct NETCONF write (fallback only) | Devices direct | Lab / sim / emergency | SSH key + edit-config role |

### 27.3 Outbound (where we tell EP)

| Endpoint | Owner | Purpose |
|---|---|---|
| `POST /ep/webhooks/service-degraded` | EP team's system | Service hurt, SLA at risk |
| `POST /ep/webhooks/service-restored` | EP team's system | Recovery confirmed |

EP team provides the endpoint URLs and a signing key (HMAC over payload).

### 27.4 Network access (firewall holes)

Netgraph deployment server needs outbound HTTPS / NETCONF reach to:
- Splunk
- ServiceNow
- Shared mailbox
- Each vendor controller
- Each managed device (for direct NETCONF / SNMP, where used)

Inbound: Splunk needs to reach Netgraph's `POST /splunk/alert` endpoint. One firewall hole.

### 27.5 Audit visibility

Read access to:
- NSO audit log
- vManage audit log
- ServiceNow audit log

Used to cross-check that Netgraph's pushes actually landed where expected.

### 27.6 What we don't ask for

- New API endpoints
- New ticket fields
- Changes to Splunk searches
- Carriers to format emails differently
- New process / role / SOP for anyone

---

## 28. What v2 simulates (and what each sim component stands in for)

v2 runs entirely on a single laptop with no real network. Sim plays the role of every external system. When v3 swaps to real, only the adapter implementations change — agents, twin, solver, UI stay the same.

| v2 sim component | Real-world thing it stands in for | Adapter that connects to it |
|---|---|---|
| `sim/main.py` event emitter | Splunk REST + webhook | `src/splunk_adapter/` |
| `sim/routes/tickets.py` | ServiceNow Change + Incident | `src/snow_adapter/` (v2 stub) |
| `sim/routes/maintenance.py` | ServiceNow Change Module + carrier emails | `src/maintenance_adapter/` (v2 stub) |
| `sim/routes/catalog.py` | EP catalog API | `src/ep_catalog_adapter/` (v2 stub) |
| `sim/topology_builder.py` | Real network inventory (CMDB) | `src/napi_read/topology.py` (talks to sim now, NSO/vendor controllers in v3) |
| `sim/telemetry/` (counter drift) | SNMP / vendor REST / live counters | `src/napi_read/counters.py` |
| `sim/routes/config.py` | Device NETCONF sessions | `src/napi_read/config_diff.py` |
| `sim/grader.py` (validates pushed commands) | NSO / vManage REST | `src/napi_write/drivers/` (sim_driver in v2) |
| `sim/health_responses.py` | Real synthetic probes (ICMP / TWAMP) | `src/napi_read/health_prober.py` |
| `sim/routes/ep_webhook_sink.py` | EP team's `service.degraded` / `service.restored` receiver | EP team owns the real one |

### 28.1 What changes between v2 and v3

| Layer | v2 (sim) | v3 (real) |
|---|---|---|
| Splunk intake | Adapter polls sim's REST emitter | Same adapter, real Splunk URL + token |
| ServiceNow intake | Adapter reads sim's stub | Real ServiceNow REST |
| Maintenance intake | Sim emits windows | ServiceNow Change + LLM-parsed carrier emails |
| NAPI-Read | Sim grader returns canned device state | Real NSO / vManage / SNMP / NETCONF reads |
| NAPI-Write | Sim grader validates command grammar, applies state | Real NSO / vManage REST writes |
| Health Prober | Sim emits probe responses | Real ICMP/TWAMP probes from deployed agent |
| EP catalog | Sim's `catalog.yaml` | Real EP catalog API |
| EP outbound webhooks | Posted to sim sink + logged | Posted to real EP endpoint |

### 28.2 Why this works

Every adapter is a thin layer with a stable contract. Twin doesn't know whether data came from sim or real. Solver doesn't know. Agents don't know. Only the adapter layer changes when we swap.

This is the same decoupling that lets us swap LLMs (§23). The architecture is designed so the boundary between "real" and "fake" is small and well-defined.

### 28.3 What stays simulated even in v3 (probably)

| Component | Why we may keep simulating |
|---|---|
| Lab/dev environment for new agents | Test new agents safely without touching production |
| What-if scenarios | The whole point — hypothetical states, never real |
| Training data for future agent tuning | Generate edge cases on demand |
| Demo environment | Show new features without real customer data |

Sim doesn't go away in v3. It just stops being the **only** source.

---

## 29. Actions that protect a service promise (SLA)

**SLA** = Service Level Agreement = the promise Orange makes a customer. Example: "Your link will work 99.9% of the time, with latency under 20 milliseconds." If Orange breaks the promise, the customer gets money back.

So "protect the SLA" = stop the promise from being broken, or limit the damage.

Mitigation Agent picks one or more of these actions per situation.

### 29.1 Detect early (before anything breaks)

| Action | Plain explanation |
|---|---|
| Predictive alarm | Watch the trend. If a counter is climbing toward a danger line, warn before it crosses. Like a fuel gauge that says "low" before the car stops. |
| Maintenance pre-empt | If a road will close Sunday at 02:00 (planned work), move traffic away Saturday night instead of letting it crash. |
| Reliability watch | A road that has been opening and closing repeatedly — mark it risky before it fully fails. |
| Capacity headroom alert | When a road is 85% full, warn that the next big customer order might saturate it. |

### 29.2 Reroute (move traffic to a different road)

| Action | Plain | Recovery speed |
|---|---|---|
| Make the broken road "more expensive" | Routers automatically prefer cheaper roads, so traffic shifts. | 1–2 seconds |
| Push a specific detour | Explicit hop list: Paris → Frankfurt → London. | seconds |
| Pre-built fast detour (FRR / TI-LFA) | Backup road pre-computed and waiting. Switch in 50 ms — customer barely notices. | 50 ms |
| Activate backup line | Customer has two lines, one was idle. Wake it up. | 30 seconds |

### 29.3 Redirect at the customer's end

| Action | Plain |
|---|---|
| Switch to a backup carrier | Customer pays multiple carriers — use the other one. |
| Activate redundant tunnel | Customer office has two ways out, one idle — wake it. |
| Failover to DR site | Customer has a backup data centre — point traffic there. |

### 29.4 Commercial actions (EP team does these, not us)

| Action | Owner |
|---|---|
| Issue SLA credit | EP team |
| Notify the customer | EP team |
| Renegotiate the promise | Sales + EP team |
| Stop selling on the broken road | EP team |

### 29.5 What our tool actually does

Mitigation Agent picks one or more of 29.1–29.3. Writes intent JSON. Operator approves. NAPI-Write pushes via NSO / vManage / direct. Health Prober confirms recovery. Webhook fires to EP. EP handles 29.4.

---

## 30. Topology map (visual graph — keep + improve)

Replaces the hierarchical device tree (E2 from parity plan). Engineers think spatially, not in folder trees. The map is the primary spatial surface across all three EP-team tabs.

### 30.1 Mental model

Google Maps for the network. See the country. See the roads. See traffic colors. Zoom, filter, search, plan.

### 30.2 Layers (like Google Maps' Traffic / Transit toggles)

Toggle which view is shown:

| Layer | What it shows |
|---|---|
| Underground cables | The actual glass fibre paths. Important during cable cuts. |
| Routers and roads | The logical network. Day-to-day view. |
| Customers' services | Overlay showing which customers use which roads. |
| Health | Colors based on whether things are working. |

### 30.3 Color overlays (same map, different paint)

| Overlay | Meaning |
|---|---|
| How busy | green = empty, amber = half-full, red = jammed |
| How reliable | green = rarely breaks, red = breaks often |
| Live alarms | flashing red where Splunk is firing right now |
| Maintenance | striped lines for roads about to be closed for planned work |

### 30.4 Drill by zooming (not by clicking through a folder tree)

- Far out: world map with cities as big dots.
- Zoom in: each city expands to show buildings.
- Zoom in more: each building shows racks.
- Zoom in further: racks show individual devices.
- Closest zoom: ports/interfaces on each device.

One map, multiple detail levels.

### 30.5 Search bar

- Type "Acme" → map fades everything except Acme's footprint.
- Type "Paris" → map flies to Paris.
- Type "edge-par-01" → map highlights that device.

### 30.6 Lasso to select

- Hold mouse, draw a circle around several devices → all added to chat scope at once.
- Replaces both the drag-from-tree and click-each-device patterns.

### 30.7 Path picker

- Click device A, then device B → map draws every road between them, ranked.
- Each road shows: spare capacity, latency, reliability, customers using it.
- Click a road → opens chat thread pre-scoped.

### 30.8 Side-by-side what-if

- Pin current state.
- Apply a hypothetical (drag a "broken" tag onto a road).
- Map splits in two: current vs hypothetical.
- Differences highlighted (rerouted traffic, new bottlenecks).

### 30.9 Time scrubber

- Drag a slider back in time.
- Map shows what the network looked like 2 hours ago, yesterday, last week.
- Useful when investigating "what changed before things broke?"

### 30.10 How the map fits each tab

| Tab | How map is used |
|---|---|
| Pre-Sales | Small map panel showing candidate customer's planned footprint. Helps sales engineer eyeball feasibility before asking the solver. |
| What-If + Planning | Map is the **centerpiece**. Dashboard tiles drill into specific links → map zooms + spotlights. Side-by-side what-if for testing ideas. |
| Post-Sales | Live health colors. Flashing red where Splunk is firing. Click red road → opens incident chat thread. |

### 30.11 What this replaces from the parity plan

| Old idea | Now becomes |
|---|---|
| E2 hierarchical device tree | Lasso + search on map |
| E3 drag-drop devices from tree | Lasso-from-map to chat |
| Separate Map tab | Map is a panel inside all three EP-team tabs |
| Map as static view | Map as the primary spatial surface |

### 30.12 Implementation

- **Cytoscape.js** — JavaScript library that draws node-and-edge diagrams. Already in the repo. Keep as the engine.
- Backend: extend Twin's `/topology` endpoints with `?layer=`, `?overlay=`, `?focus=`, `?time=` parameters.
- WebSocket subscription for live state updates so colors change without page refresh.

---

## 31. Bottom line

Old Netgraph: simulated network + agents that push CLI + zero-cheat sim.
New Netgraph: **EP-team brain** that reads existing systems via adapters, reasons through tool-loops, runs deterministic math on a solver, returns three answers (sell? what-if? mitigate?). Pushes changes through the same controllers (Cisco NSO, vManage) that human engineers use — sitting in parallel, not above or below.

Same skeleton (Twin, Agents, LLM, UI). New muscles (Solver, Catalog, Maintenance store, Health Prober, NAPI-Read). Reshaped muscles (NAPI-Write now intent-driven not CLI-driven, agents now tool-loop reasoners not pipelines, topology = Google-Maps-style canvas not folder tree).

EP-centric. Dashboard-first. Adapter-only intake. LLM reasons about strategy; solver owns math. Numbers are provable regardless of which model runs. No-code agent builder deferred to v3 on top of a Phase-A engineer registry. v2 simulates every external system; only adapter layer changes in v3.

Math over hallucination. Adapt, don't replace.
