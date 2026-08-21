# NetGraph — Interview Preparation Master Document

**Audience:** You (final-year CS student), preparing for an **Enterprise Data Hub / Data Engineering & AI interview at Orange Business**.
**Goal:** Understand NetGraph at the level required to defend every architectural decision in front of a **Senior Manager or Principal Architect**.
**Rule:** Concepts and architecture — never line-by-line code. Every idea is explained in plain language with analogies before jargon.

---

## How to use this document

Read section-by-section. Each section follows the same **6-lens framework**:

1. **WHY** does this exist?
2. **WHAT** problem does it solve?
3. **HOW** does it work conceptually?
4. **TRADEOFFS** — what did we give up?
5. **SCALE** — how does it survive at production size?
6. **ALTERNATIVES** — what else could we have picked and why we didn't?

For every major topic there is a **"What to say in an interview"** block. Read those out loud until they feel natural.

### Study priority legend

Each section is tagged. Spend your time accordingly:

- **MUST KNOW** — you will be asked. Own it cold.
- **HIGH PRIORITY** — likely asked, especially for an EDH role.
- **NICE TO KNOW** — occasional bonus points; don't over-invest.
- **OVERKILL FOR A FRESHER** — read for context; do not volunteer unless directly asked. Say "I've read about this but haven't done it" rather than pretending experience.

### PoC vs Production labels

Look for these badges throughout:

- **[PoC — what I actually built]** — features that exist in the code today. Defend these confidently.
- **[Production-scale — how it would evolve]** — how a real enterprise deployment would look. Present these as *"this is what I'd design if we scaled it — I haven't built it"*.

Never claim credit for the production-scale designs. Interviewers respect *"I'd design it this way; I didn't build that part"* far more than overselling.

### Document map

| Section | Topic | Priority |
|---|---|---|
| 1 | Project Overview | MUST KNOW |
| 2 | Digital Twin (Neo4j) | MUST KNOW |
| 3 | AI Agents | MUST KNOW |
| 4 | Networking Concepts | HIGH PRIORITY |
| 5 | Human-in-the-Loop | MUST KNOW |
| 6 | Data Engineering (pipeline tools) | MUST KNOW |
| **6A** | **NetGraph Data Architecture (data shapes + stores)** | **MUST KNOW** |
| **6B** | **Why AI should NOT be used** | **MUST KNOW** |
| 7 | Responsible AI | MUST KNOW |
| 8 | Hallucinations | MUST KNOW |
| 9 | LLM System Design | HIGH PRIORITY |
| **9A** | **Failure Scenarios** | **HIGH PRIORITY** |
| **9B** | **Technology Trade-offs** | **MUST KNOW** |
| 10 | Interview Preparation Q&A | MUST KNOW |

---

# SECTION 1 — PROJECT OVERVIEW

**Study Priority: MUST KNOW**

## 1.1 What exactly is NetGraph? (plain-language pitch)

Imagine you run a huge telecom company like Orange Business. You have **thousands of routers** spread across many countries. On top of those routers you sell services to enterprises — SD-WAN links, cloud connections, firewalls, private lines.

Two teams inside the company constantly ask hard questions:

- **Pre-sales:** "A customer wants a 200 Gbps SD-WAN from Paris to Frankfurt with Palo Alto firewalls, delivered by July. Can we sell it, and at what price?"
- **Post-sales:** "A router in Paris just failed. Which customers are hurt? What's the fastest fix that won't break more services?"

Today, answering either question involves **five engineers, three spreadsheets, and two hours** — mostly because the information lives in six different systems (Splunk logs, ServiceNow tickets, vendor portals, config files, capacity planning docs, contract terms).

**NetGraph is an internal AI tool for Orange Business's Evolution Platform (EP) team** that answers both kinds of question in **under 60 seconds**, by combining a **digital twin of the network** with a **team of AI agents**, backed by a **deterministic solver**.

**One-line pitch (memorize this):**
> "NetGraph is an EP-team internal decision-support tool that combines a Neo4j digital twin of Orange's backbone, a constraint solver, and a team of LangGraph AI agents to answer pre-sales feasibility, what-if planning, and post-sales mitigation questions in seconds instead of hours — with strict human-in-the-loop control before any device change."

## 1.2 What business problem does it solve?

Three concrete problems:

| Problem | Cost today | NetGraph fix |
|---|---|---|
| **Slow quoting** — engineers spend hours checking capacity, latency, vendor availability before quoting. | Deals lost to competitors who quote faster. | Feasibility Agent gives a grounded verdict in <30s. |
| **Blind capacity planning** — nobody knows exactly how much bandwidth is still sellable at Paris POP right now. | Overselling → SLA breaches. Underselling → lost revenue. | Sellable-BW Agent computes it live per POP. |
| **Slow incident mitigation** — when a link dies, choosing the right reroute takes 20-40 min while SLA credits pile up. | €10k-€100k per hour of SLA breach on big customers. | Mitigation Agent proposes ranked fixes in <60s; operator approves; NAPI-Write executes safely. |

## 1.3 Why would telecom companies specifically need it?

Telecom is a domain where three things collide:

1. **Enormous scale** — thousands of devices, tens of thousands of services.
2. **Real-time SLAs** — a 5-min outage on a Tier-1 customer costs real money.
3. **Vendor sprawl** — Cisco, Juniper, Nokia, Huawei, Ericsson all speak different config dialects.

A pure human process can't keep up. A pure automation script can't reason about vague customer asks. **You need AI that reasons + a solver that computes + humans that approve.** That's exactly what NetGraph is.

## 1.4 End-to-end architecture (the big picture)

Think of NetGraph as a **factory with 7 stations**, all built on the principle **"read-only from everyone else's systems, propose to humans, never touch devices without approval"** (this is the *EP-centric, adapter-only* rule).

```
                 ┌───────────────────────────────────────────────┐
                 │           EP TEAM CONSOLE (port 3030)          │
                 │  Pre-Sales | What-If+Planning | Post-Sales     │
                 └───────────────────┬───────────────────────────┘
                                     │ HTTP + WebSocket
                                     ▼
┌─────────────────────────────────────────────────────────────────┐
│                    AGENTS (port 8105)                             │
│   Orchestrator (routing)                                          │
│    ├─ Feasibility     ├─ Sellable-BW     ├─ Impact-Analysis      │
│    ├─ Path            ├─ Planning        └─ Mitigation           │
│                                                                   │
│   ┌──────────────────────┐        ┌───────────────────────────┐  │
│   │ Solver (OR-Tools     │        │  LLM (tool-loop reasoner) │  │
│   │ CP-SAT, in-process)  │◄──────►│  RAG grounding            │  │
│   └──────────────────────┘        └───────────────────────────┘  │
└─────────────────────────────────────────────────────────────────┘
                     ▲                             ▲
                     │                             │
      ┌──────────────┴────────┐    ┌───────────────┴────────────┐
      │      TWIN (8003)       │    │      NAPI-Write (8004)     │
      │  Neo4j topology        │    │  Intent JSON → vendor CLI  │
      │  Postgres inventory    │    │  Snapshot → Push → Verify  │
      │  Catalog + Maintenance │    │  Auto-rollback on failure  │
      │  Service Health        │    │  HITL approval gate        │
      └──────────────┬────────┘    └────────────────────────────┘
                     │
      ┌──────────────┼──────────────────┐
      │              │                  │
┌─────▼──────┐ ┌─────▼────────┐ ┌───────▼─────────────┐
│  Splunk    │ │ NAPI-Read     │ │  Service Health     │
│  Adapter   │ │ SNMP/NetConf  │ │  Prober             │
│  (8002)    │ │ Vendor REST   │ │  ICMP/TWAMP synths  │
└────────────┘ └───────────────┘ └─────────────────────┘
                     ▲
                     │  (dev mode)
                     │
                ┌────┴────┐
                │  SIM    │  stands in for the "live world"
                │ (8001)  │  emits Splunk-shaped events,
                └─────────┘  device counters, tickets
```

## 1.5 Data flow, end-to-end (post-sales example)

Follow one incident from device to fix:

1. **Splunk fires an alert** — "BGP session down PAR-CORE-01 ↔ LON-CORE-01".
2. **Splunk Adapter** normalizes it and pushes an event to the **Twin**.
3. **Twin** updates the link's operational status, recomputes which **services** run over it.
4. **Maintenance check** — is this a planned outage? If yes, suppress SLA timer.
5. **Service Health Prober** confirms real customer impact by sending fake test packets down the affected service path.
6. A **ServiceIncident** is created with an SLA breach timer.
7. **Orchestrator** routes to **Mitigation Agent**.
8. Mitigation Agent enters its **tool-loop**: reads topology, calls the **solver** for reroute options, ranks them by recovery time × blast radius.
9. Output = **human runbook + machine-readable intent JSON + rollback JSON + expected recovery time**.
10. Operator sees ranked proposals on Post-Sales Board, clicks **Approve** (bcrypt single-use token, 10-min expiry).
11. **NAPI-Write** pipeline: SHACL safety check → snapshot → render vendor commands → push → Health Prober watches for 3 min.
12. **All green** → ServiceIncident marked MITIGATED. **Any red** → auto-rollback from snapshot.
13. Audit chain records every step. `service.restored` webhook fires to EP.

## 1.6 Every major component and why it exists

| Component | Analogy | Why it exists |
|---|---|---|
| **Twin (Neo4j + Postgres)** | Google Maps for the network. | Single source of truth: topology + services + load + health. Without it, agents have nothing to reason over. |
| **Sim** | A flight simulator for the network. | Lets us develop and demo without touching real routers. In dev, plays the role of "the live world Splunk would see." |
| **Splunk Adapter** | A translator that listens to a radio. | Splunk is where NOC alarms live. Adapter is read-only — Orange NOC changes nothing. |
| **NAPI-Read** | The multilingual field engineer. | Speaks SNMP, NetConf, Vendor REST to pull live device state Splunk doesn't carry. |
| **Service Health Prober** | The mystery shopper. | Sends synthetic ICMP/TWAMP through the service path to confirm the *customer's* experience — not just device counters. |
| **Solver (OR-Tools CP-SAT)** | A calculator that never lies. | LLMs hallucinate numbers. The solver produces provably correct answers to constraint problems. |
| **Agents (LangGraph)** | A team of specialist analysts. | Each agent handles one class of question; the orchestrator routes. |
| **LLM (with RAG)** | A senior engineer who reads runbooks. | Turns fuzzy human asks into structured questions and turns solver output into human-readable narrative. |
| **NAPI-Write** | The apprentice who only does what the master says. | Renders structured intents into vendor CLI. Never invents commands. Always snapshot → push → verify → rollback. |
| **EP Console (React UI)** | The cockpit. | Three tabs for the three sides of EP work. HITL approval lives here. |
| **Audit chain** | The flight recorder. | Every decision, every push, every rollback is logged with input/output hashes. Non-negotiable for regulated telco. |

---

# SECTION 2 — DIGITAL TWIN

**Study Priority: MUST KNOW** (the Neo4j-vs-Postgres discussion is almost certain to come up)

## 2.1 What is a digital twin?

**Analogy:** A digital twin is a **live mirror of a real system**. If you tilt the real object, the mirror tilts too. Change happens in the real network → the twin reflects it within seconds.

For NetGraph, the twin is a **graph model** of every router, every link, every customer service, every maintenance window, and every recent health sample.

## 2.2 How is the twin constructed?

Three data sources feed it:

1. **Splunk Adapter** — event stream (alarms, state changes, syslog).
2. **NAPI-Read** — state polls (interface counters via SNMP, routing state via NetConf, config diffs vs golden).
3. **Service Health Prober** — synthetic probes (measured latency/loss/jitter per service).

Plus static/slow-changing inputs:

4. **Catalog Model** — product definitions (SD-WAN tiers, cloud-connect options, firewall SKUs) and POP eligibility.
5. **Service ↔ customer map** — from Orange's TMF-638/639/629 service inventory.
6. **Maintenance Store** — planned change windows from ServiceNow (mocked by Sim in v2).

## 2.3 How are logs, telemetry, APIs and configs represented?

The twin normalizes everything into a **graph + typed properties** model:

- **Nodes:** `Device`, `Interface`, `Link`, `Service`, `Customer`, `POP`, `Product`, `MaintenanceWindow`, `ServiceIncident`.
- **Edges:** `CONNECTED_TO` (link, with `latency_ms`, `capacity`, `reliability_3m_pct`), `HOSTED_AT` (Service → POP), `SERVES` (Device → Service), `BELONGS_TO` (Service → Customer).
- **Time-series** (link load, health samples): stored as append-only rows in **Postgres**, referenced from graph nodes by ID. Neo4j stores structure; Postgres stores measurements.

**Why split?** Neo4j is expensive per write. Time-series is high-volume, low-relationship — Postgres is cheaper and easier.

## 2.4 Why Neo4j? Why not PostgreSQL?

**The killer question in the interview.** Here is the honest answer:

**PostgreSQL is amazing for tabular data with foreign keys.** But network topology is **inherently a graph** — every question you ask starts with "give me a path" or "which services traverse this link" or "which customers are 2 hops from this device."

In SQL, "shortest path with 5 constraints" is a **recursive CTE nightmare** — hundreds of lines, hard to maintain, slow at scale. In Cypher (Neo4j's query language), it's one line: `MATCH p = shortestPath((a)-[*]-(b)) WHERE ...`

**Concrete comparison:**

| Query | PostgreSQL | Neo4j |
|---|---|---|
| "All services on link X" | JOIN 3 tables | 1-hop traversal |
| "K-shortest paths PAR→FRA with latency < 8ms" | Recursive CTE + rank + limit — messy, slow | Native `apoc.algo.dijkstra` — fast |
| "Which customers share Path 1?" | Many JOINs | Pattern match on edges |
| Impact of removing link X | Full recompute in app code | Graph algorithm |

**When would you pick PostgreSQL instead?** If your data is mostly rows with a few 1-to-many joins (billing records, orders, invoices). Networks are not that.

**"What to say in an interview":**
> "We use Neo4j because the questions we ask are graph-shaped — paths, neighborhoods, blast radius. Cypher lets us express those queries declaratively; Postgres would need multi-level recursive CTEs that don't optimize well. But we don't store everything in Neo4j — high-volume time-series (link load, health probes) lives in Postgres, referenced by ID. Neo4j is for **structure**; Postgres is for **measurements**. That's the split."

## 2.5 How are relationships modeled?

Standard **labeled property graph**:

- `(Device)-[:HAS_INTERFACE]->(Interface)`
- `(Interface)-[:CONNECTED_TO {latency_ms, capacity_gbps, provisioning_class, reliability_3m_pct}]->(Interface)`
- `(Service)-[:TRAVERSES]->(Interface)`
- `(Service)-[:BELONGS_TO]->(Customer)`
- `(MaintenanceWindow)-[:AFFECTS]->(Device|Interface)`

**Design choice:** properties like `latency_ms` live on the **edge**, not on the interface node. Why? Because latency is a property of the *connection*, not the port. This matters when you compute path latency (sum of edge weights) vs port state (node property).

## 2.6 How is the twin updated in real time?

Two update paths:

1. **Event-driven (Splunk Adapter, webhooks)** — Splunk fires an alert → adapter POSTs to twin → twin updates node/edge properties → publishes a change event over WebSocket to UI + agents.
2. **Poll-driven (NAPI-Read)** — periodic SNMP/NetConf polls (e.g., every 30s for critical devices, 5 min for edge). Refreshes counters and derived metrics (`provisioning_class`, `reliability_3m_pct`).

Consistency model: **eventual consistency**. Twin never blocks — it accepts writes as they arrive and readers see the most recent value. This is fine because we're a **decision-support** system, not a bank ledger.

## 2.7 Scaling from 3,000 to 100,000+ devices

**[Production-scale — how it would evolve]** — you have NOT built this. Say *"if I had to scale it, here's the shape I'd propose."*

Here's how you defend scaling in an interview:

**Bottleneck 1 — Neo4j query latency.** *(NICE TO KNOW at architect depth; MUST KNOW the "shard by region" one-liner.)*
- 3K devices: single Neo4j instance, <100ms p95 for k-shortest paths.
- 100K devices: shard by **region** (EMEA, APAC, NA cluster each), or move to a **Neo4j Fabric** setup, or evaluate a distributed graph DB (JanusGraph on Cassandra, or Amazon Neptune). Cross-region paths become expensive; solve by keeping a **region-aware routing index** in Redis. *(If asked to go deeper on this, say: "That's more of an architect-level design; I'd want to prototype and benchmark before committing.")*

**Bottleneck 2 — Ingest throughput.**
- 3K devices at 30s polling = 100 writes/sec — easy.
- 100K devices at 30s polling = 3,300 writes/sec. Not easy. Solution: **Kafka in front of the Twin**. Splunk Adapter and NAPI-Read publish to topics; a Twin-Writer consumer group batches writes (e.g., 500ms micro-batches). Neo4j likes batches, hates one-at-a-time.

**Bottleneck 3 — Time-series volume.**
- Health probes: 1 per service per minute × 100K services = 100K rows/min. Postgres will die.
- Solution: switch to a **time-series DB** (TimescaleDB extension on Postgres, or InfluxDB, or ClickHouse). All support billions of rows and time-window queries in ms.

**Bottleneck 4 — Solver cold-start.**
- Loading topology into the solver from Neo4j takes seconds for 3K nodes.
- 100K nodes: pre-load topology **snapshots** into the solver's memory, refresh incrementally on twin change events. Solver never queries Neo4j on the hot path.

**"What to say":**
> "3K to 100K is 30× scale, so you can't just make one component bigger — you have to change the shape. I'd put Kafka in front of every write path so the Twin is decoupled from ingest bursts, move time-series to TimescaleDB or ClickHouse, shard Neo4j by region, and cache pre-loaded topology snapshots in the Solver process. Every one of those is a well-trodden pattern; the hard part is the migration, not the design."

---

# SECTION 3 — AI AGENTS (deep dive)

**Study Priority: MUST KNOW** for the multi-agent + tool-loop concept. **HIGH PRIORITY** for individual agent details.

## 3.1 Why multi-agent, not one big agent?

**Analogy:** A hospital has cardiologists, radiologists, and surgeons — not one "medical AI." Each specialist has different tools, different vocabulary, different failure modes. Same principle here.

Six specialist agents, each with:
- A narrow **prompt** (system message)
- A limited **tool set** (only what it needs)
- A specific **output schema** (JSON, validated)
- A bounded **iteration budget** (max 10 tool calls, max 30 seconds)

Plus one **Orchestrator** that reads the user's NL question and routes it to the right specialist.

## 3.2 The reasoning model (critical concept)

Every specialist agent follows the **tool-loop pattern**, not a linear pipeline:

```
prompt → LLM → picks a tool → runs it → sees result
                    ↑                          │
                    └──── picks next tool ─────┘
                    (loop up to N times)
                                    │
                                    ▼
                            synthesize final Markdown
                                    │
                                    ▼
                    Response validator: every number
                    must trace back to a tool result
```

**Why not just "LLM → solver → LLM"?**
- A linear pipeline treats the LLM as a translator; the solver does all the thinking.
- Real questions need **strategy** — "before I check capacity, let me check contract constraints." The LLM makes those judgment calls.
- The tool loop lets the LLM **notice things** ("adding 200G concentrates 400G of this customer on one corridor — worth flagging as risk").

**Anti-hallucination guarantee** (repeat this in interviews):
> "The LLM chooses tools and writes narrative. The Solver produces every number. A response validator parses the final Markdown and rejects any numeric claim that isn't traceable to a tool result hash. Vendor CLI is rendered from structured intents by NAPI-Write — the LLM never types device syntax."

## 3.3 Feasibility Agent (Pre-sales)

**Input:** Natural-language customer ask.
Example: *"Customer Acme wants 200 Gbps SD-WAN Paris↔Frankfurt, Cisco Viptela only, Palo Alto firewall, diverse paths, latency < 8ms, by July."*

**Output:** Feasible / Infeasible verdict + reasoning + solver proof + price tier + lead time.

**Reasoning process (tool loop):**
1. `wiki.search("Acme contract")` — check for hidden constraints (GDPR, existing corridors).
2. `twin.services_on_corridor(PAR, FRA, customer="Acme")` — spot concentration risk.
3. `twin.k_shortest_paths(...)` with vendor + latency filters.
4. `solver.solve_feasibility(bw=200, paths=..., class=...)` — deterministic yes/no + binding constraints.
5. `twin.maintenance(...)` over the delivery window.
6. Synthesize final Markdown with a proactive risk callout.

**Data sources:** Wiki (RAG), Catalog, Topology, Maintenance store, Solver.

**Failure scenarios:**
- Ambiguous ask → agent asks a clarifying question or returns `INSUFFICIENT_DATA`.
- Infeasible → returns *which constraints are binding* so sales can propose relaxations.
- Solver timeout → escalate to a fallback with relaxed constraints and flag it.

**Production considerations:**
- Cache catalog lookups (they change slowly).
- Pre-compute k-shortest paths for hot corridors.
- Batch multiple pending quotes together to warm the solver.

## 3.4 Impact-Analysis Agent (What-if)

**Input:** Hypothetical change — "if I add a 50 Gbps service on Path 1, what happens?"

**Output:** Per-link utilization delta, per-customer risk, per-SLA breach probability.

**Reasoning process:**
1. Insert hypothetical service into a **cloned twin state**.
2. Recompute link loads.
3. For each affected service, look up its **service class** (5G backhaul is more sensitive than CDN traffic — Vincent's demo highlight).
4. Apply service-class thresholds ("CDN alerts at 20 ms; 5G alerts at 10 ms").
5. Rank affected services by risk.

**Data sources:** Twin (topology + services), Catalog (service class rules), Solver (routing sim).

**Failure scenarios:**
- Hypothetical is infeasible even without competition → return infeasibility reason.
- Impacts are inconclusive because live load is stale → refuse and ask NAPI-Read to poll first.

**Production considerations:** the "cloned twin state" is expensive at 100K nodes — use a copy-on-write in-memory topology snapshot rather than duplicating the whole graph.

## 3.5 Planning Agent

**Input:** Scope (POP, region, or global).

**Output:** Upgrade roadmap ranked by ROI (severity × affected-revenue × capex).

**Reasoning process:**
1. Read reliability & load stats over the last N days.
2. Identify bottlenecks (`provisioning_class = "bottleneck"`).
3. For each bottleneck, ask solver for "what upgrade options exist and what would they unblock?"
4. Rank by revenue unlocked ÷ capex.

**Data sources:** Twin (load + reliability), Catalog (upgrade options, prices), Solver (CP-SAT for the ROI rank).

**Failure scenarios:** Revenue data missing → fall back to service count as proxy.

## 3.6 Mitigation Agent (Post-sales — the most important one)

**Input:** A `ServiceIncident` (created after Splunk alert + Health Prober confirmation).

**Output:** Ranked list of mitigation proposals. Each proposal contains:
- `human_runbook` — plain-English steps for the operator.
- `machine_intent` — structured JSON for NAPI-Write.
- `rollback_intent` — pre-declared undo.
- `expected_recovery_seconds`.
- `blast_radius` — other services touched by this fix.

**Reasoning process:**
1. Read affected services & their SLAs.
2. Consult **runbook RAG** ("BGP session flap → known-good procedures").
3. `solver.solve_mitigation(incident)` — deterministic reroute options.
4. For each option, compute blast radius and expected recovery from vendor lookup tables.
5. Rank; return top 3.

**Failure scenarios:**
- No safe mitigation → return `NO_SAFE_MITIGATION` and escalate to human engineer.
- Multiple mitigations tied → surface all with tradeoffs, let human choose.

**Production considerations (critical for a telco):**
- **Never auto-execute.** Even if confidence is 100%. HITL is the safety net.
- **Snapshot before push.** Always. No exceptions.
- **Auto-rollback within 3 min** if Health Prober regresses.
- **Blast radius must be shown to operator** — no black-box "trust me."

## 3.7 Path Agent

**Input:** Endpoint pair + constraints (latency, vendor, avoid-region).

**Output:** Top-N ranked paths with metrics (latency, capacity headroom, downtime history, bottleneck flags).

**Reasoning process:** Solver runs a **k-shortest-paths** with constraint filtering. LLM narrates why each path ranked where it did.

**Data sources:** Twin (topology + link stats).

## 3.8 Sellable-Bandwidth Agent

**Input:** POP ID (e.g., "Paris") + optional redundancy level (single, dual, diverse).

**Output:** Max Gbps that can still be sold from this POP under the given redundancy.

**Why is this hard?** You can't just sum interface capacities. You need to enumerate **path pairs** (for diverse routing), detect **edge overlap** (a "diverse" path pair that shares one link isn't really diverse), and compute the **min-cut** capacity. This is a classical **CP-SAT constraint problem** — the solver enumerates path-pair combinations under diversity constraints.

**Failure scenarios:**
- Live load is stale → agent refuses with `STALE_LOAD_DATA`.
- POP has no external connectivity → returns 0 with reason.

---

# SECTION 4 — NETWORKING CONCEPTS (from first principles)

**Study Priority: HIGH PRIORITY** for latency/loss/SNMP/NetConf/ICMP basics. **NICE TO KNOW** for TWAMP and vendor CLI details.

You are not a networking specialist. Here is the minimum you need for the interview.

## 4.1 The three metrics that matter

- **Latency (ms)** — how long a packet takes to travel from A to B. Voice calls die above ~150 ms. 5G backhaul dies above ~10 ms.
  *Analogy:* delivery truck travel time.
- **Packet loss (%)** — fraction of packets that vanish. 1% loss on TCP tanks throughput.
  *Analogy:* letters lost in the post.
- **Jitter (ms variance)** — inconsistency of latency. Steady 50 ms is fine; oscillating 10-200 ms breaks real-time apps.
  *Analogy:* the truck sometimes takes 20 min, sometimes 4 hours — you can't plan.

## 4.2 Bandwidth utilization

Bandwidth is the **maximum capacity** of a pipe (e.g., 10 Gbps). Utilization is **how full it is right now**. Above ~70% average utilization, queues form and latency spikes. NetGraph tracks `current_load_per_link` continuously — this drives the `provisioning_class` (bottleneck / healthy / over-provisioned) tag.

## 4.3 SNMP (Simple Network Management Protocol)

- **What:** the oldest and dumbest way to poll device counters. You send "GET interface-in-octets on port GigE0/1"; the device replies with a number.
- **Why it exists:** every network device in the world implements it.
- **Weakness:** poll-based (not push), heavy on the network at scale, no security in v1/v2 (v3 has SNMPv3 with auth+encryption).
- **In NetGraph:** NAPI-Read uses SNMP to pull interface counters, error rates, queue depths.

## 4.4 NetConf

- **What:** modern XML-based config protocol. Runs over SSH. Supports **candidate config + commit**, meaning you can stage changes and validate before activating.
- **Why it matters:** for **safe writes** — you push a config, verify, then commit. If verify fails, discard candidate. This is the foundation of NAPI-Write's snapshot-and-rollback pattern.
- **In NetGraph:** NAPI-Read uses NetConf to get routing state (BGP/ISIS/SR); NAPI-Write uses NetConf `<edit-config>` + `<commit>` to push mitigation changes.

## 4.5 ICMP

- **What:** the protocol behind `ping`. Sends a tiny packet, waits for echo, measures round-trip time.
- **In NetGraph:** the Service Health Prober fires ICMP probes down customer service paths to measure real latency/loss.

## 4.6 TWAMP (Two-Way Active Measurement Protocol)

- **What:** ICMP's grown-up cousin. Standardized way to measure two-way latency, loss, and jitter between devices.
- **Why it matters:** ICMP is often rate-limited or blocked. TWAMP is designed for continuous performance measurement.
- **In NetGraph:** the preferred probe protocol for the Health Prober where routers support it.

## 4.7 Router configurations

A router config is essentially a large text file (or structured YANG document in modern devices) that says: "on interface X, use IP Y, participate in routing protocol Z with metric M, apply access-list A." Different vendors use different syntax — Cisco IOS-XE ≠ IOS-XR ≠ Nokia SR-OS ≠ Juniper Junos. This is why NAPI-Write has one **template per intent × per vendor**.

## 4.8 Network topology

Just a graph — nodes (devices) and edges (links). Physical topology = wires. Logical topology = protocols like IS-IS or OSPF pick routes over that. NetGraph's Twin stores both.

## 4.9 RCA (Root Cause Analysis)

When 30 services alert at once, RCA is the process of finding the **one broken thing** that caused all of them. NetGraph does RCA implicitly: when a link fails, the Twin knows exactly which services traverse it, so it can group all downstream alerts as symptoms of one incident.

## 4.10 Constraint solving

**Analogy:** Sudoku. You have variables (empty cells), constraints (each row/col/box has 1-9 exactly once). A solver finds an assignment satisfying all constraints.

In NetGraph, the variables are "which path serves each service", constraints are "capacity ≤ 10 Gbps, latency < 8 ms, vendor = Cisco Viptela." **OR-Tools CP-SAT** is Google's constraint solver — it's fast, well-supported, and open source. It returns:
- A satisfying assignment (feasible), OR
- Proof of infeasibility (which constraints conflict).

This is the antidote to LLM hallucination: **the solver is provably correct.**

## 4.11 Network remediation workflows

The industry-standard incident response is: **Detect → Triage → Diagnose → Mitigate → Verify → Restore → Post-mortem.** NetGraph automates Detect through Verify with humans holding the wheel at Mitigate.

---

# SECTION 5 — HUMAN IN THE LOOP (HITL)

**Study Priority: MUST KNOW** — HITL is the #1 Responsible AI story in this project.

## 5.1 Why HITL is non-negotiable

Two words: **blast radius**. A single bad push on a core router can black-hole traffic for millions of customers. If a self-driving car gets it wrong, one car crashes. If a network AI gets it wrong, an entire country loses connectivity.

**Interview line:**
> "The blast radius of a network mistake is not comparable to most software. HITL isn't a UX preference — it's a regulatory and reputational requirement. Even at 99.9% agent accuracy, the 0.1% would be catastrophic."

## 5.2 The approval workflow (Level-2 model)

```
Mitigation Agent produces: human runbook + intent JSON + rollback JSON
              ↓
Operator sees proposals ranked by recovery time × blast radius
              ↓
Operator clicks Approve (with reason)
              ↓
System issues single-use bcrypt token, 10-min expiry
              ↓
Optional: two-person approval for high-blast-radius intents
              ↓
NAPI-Write pipeline executes with the token
```

## 5.3 Structured JSON intents (why not free-form CLI?)

The single biggest safety design in NetGraph:

**The LLM never authors device commands.** It emits an **intent JSON** like:
```json
{
  "intent": "shift_isis_metric",
  "target_link": {"device_a": "PAR-CORE-01", "interface_a": "TenGigE0/0/0/1", ...},
  "from_metric": 10,
  "to_metric": 1000,
  "rollback": { "intent": "shift_isis_metric", "from_metric": 1000, "to_metric": 10 }
}
```

NAPI-Write has an **engineer-vetted template** for `shift_isis_metric` on Cisco IOS-XR. It renders the intent to CLI. That's it. Total intents: ~10. Total templates: ~60 (10 × 6 vendors). Bounded, testable, safe.

**Why this matters:** even if the LLM hallucinates, the worst it can do is pick a **wrong intent from a fixed list**. It can't invent a destructive command.

## 5.4 Snapshotting

Before every push, NAPI-Read pulls the **current device config** and saves it (`snap_2026-06-08T14-23-01_PAR-CORE-01.cfg`). Rollback is literally "push this snapshot back."

## 5.5 Rollback mechanism

- Every intent must include a **pre-declared rollback intent**. If the Mitigation Agent can't declare one, the proposal is rejected.
- On failure (health regresses within 3 min), NAPI-Write pushes the snapshot back and marks the incident `ROLLED_BACK`.
- On multi-device pushes: rollback runs in **reverse order** to preserve consistency.

## 5.6 Health verification

Push doesn't equal fix. Success = **3 consecutive minutes of green Health Prober** on all affected services. Only then is the incident marked `MITIGATED`.

## 5.7 Safety considerations

Layered defense:
1. **SHACL pre-check** — reject intents violating structural constraints (e.g., "never disable both routes from a single-homed customer").
2. **Solver-only intents** — no LLM-invented actions.
3. **Snapshot always taken.**
4. **HITL token single-use, 10-min expiry.**
5. **Two-person rule for high-severity.**
6. **Audit chain records everything.**
7. **Auto-rollback on regression.**
8. **No cross-customer pushes** in a single execution unit.

## 5.8 HITL in real production telco

In a real telco you would add:
- **Change Advisory Board (CAB)** approval for anything above severity threshold.
- **Change freeze windows** (no pushes during quarter-end).
- **Regulatory audit** exports (SOX-style trail for regulated markets).
- **Role-based approval** (a junior operator can approve `interface_shut_noshut`, not `apply_sr_policy`).

---

# SECTION 6 — DATA ENGINEERING (Production-grade Enterprise Data Hub design)

**Study Priority: MUST KNOW** — this is an EDH interview. Kafka, Spark, and data-lake concepts must be on your tongue.

**[Production-scale — how it would evolve]** — this whole section is a design proposal, not built code. Present as *"here's how NetGraph would sit inside a proper Enterprise Data Hub."*

This is the section your Orange Business interviewer will care most about. **Own it.**

## 6.1 What data does NetGraph generate/consume?

| Data class | Volume | Velocity | Where it comes from |
|---|---|---|---|
| Device counters (SNMP) | ~1 KB/interface/poll × 100K interfaces × 30s | ~100K events/min | NAPI-Read |
| Splunk alerts | KB per alert, bursty | 10s–1000s/min in incidents | Splunk Adapter |
| Service health samples | 100 bytes/sample × 100K services × 1/min | ~100K/min | Health Prober |
| Config diffs | 10-100 KB per change | rare (100s/day) | NAPI-Read |
| Solver inputs/outputs | 1-10 KB each | ~1 solver call/agent invocation | Solver logs |
| Agent tool-call traces | ~5 KB per turn | ~1000s/day | Agents |
| Audit records | ~1 KB per action | matches change rate | Audit chain |
| Twin snapshots | MBs to GBs | daily | Backup process |

## 6.2 The PoC pipeline (what NetGraph has today)

Simple, synchronous, single-node:

```
Splunk Adapter (HTTP) ──▶ Twin (Neo4j + Postgres)
NAPI-Read (polls) ──────▶ Twin
Health Prober ──────────▶ Twin
Agents read from Twin over REST/WS
Audit writes to Postgres
```

Fine for a PoC. Won't survive 100K devices.

## 6.3 The production Enterprise Data Hub design

Here is the architecture you should be able to draw on a whiteboard.

```
┌──────────────────────────────────────────────────────────────────┐
│                    SOURCES                                         │
│  Splunk | Devices (SNMP/NetConf) | Health Prober |                │
│  ServiceNow | Vendor Portals | Config repos                        │
└──────────────┬────────────────────┬───────────────────────────────┘
               │                    │
               ▼                    ▼
       ┌──────────────┐     ┌───────────────┐
       │  Adapters     │     │  Kafka Connect│  (managed connectors)
       │  (Splunk,     │────▶│               │
       │   NAPI-Read,  │     └───────┬───────┘
       │   Prober)     │             │
       └──────────────┘             │
                                     ▼
                    ┌───────────────────────────────┐
                    │      Kafka (event backbone)   │
                    │  Topics:                       │
                    │   splunk.alerts                │
                    │   device.counters              │
                    │   health.samples               │
                    │   incident.events              │
                    │   audit.records                │
                    └───┬─────────────┬──────────┬──┘
                        │             │          │
             ┌──────────┘             │          └─────────────┐
             ▼                        ▼                        ▼
    ┌─────────────────┐   ┌────────────────────┐   ┌──────────────────┐
    │ Spark Structured │   │ Flink (stateful    │   │ Twin-Writer      │
    │ Streaming        │   │ event processing:   │   │ (consumes low-   │
    │ (batch aggs,     │   │ incident sessioniz- │   │  latency events, │
    │  historical)     │   │ ation, RCA)        │   │  writes Neo4j)   │
    └────────┬────────┘   └──────────┬─────────┘   └─────────┬────────┘
             │                       │                       │
             ▼                       ▼                       ▼
    ┌──────────────────────────────────────────────────────────────┐
    │        DATA LAKE (S3 / ADLS / GCS) — bronze/silver/gold       │
    │   Bronze: raw events (Parquet)                                 │
    │   Silver: normalized + deduped                                 │
    │   Gold:   aggregates for ML/BI (per-link-per-hour, etc.)       │
    └──────────────────────────────────────────────────────────────┘
             │                       │                       │
             ▼                       ▼                       ▼
    ┌──────────────┐  ┌──────────────────┐  ┌──────────────────────┐
    │  Neo4j       │  │  TimescaleDB /   │  │  Feature Store        │
    │  (topology,  │  │  ClickHouse      │  │  (for anomaly + ML    │
    │   sharded)   │  │  (time-series)   │  │   models)             │
    └──────────────┘  └──────────────────┘  └──────────────────────┘
             │                       │
             ▼                       ▼
    ┌─────────────────────────────────────────────────┐
    │     Agents + Solver + Console                   │
    │     (reads only, never touches Kafka directly)  │
    └─────────────────────────────────────────────────┘
```

### 6.3.1 Where Kafka fits

- **Event backbone.** Every source writes to Kafka; every consumer reads from Kafka.
- **Decoupling.** Splunk Adapter can crash without losing events (Kafka retains them).
- **Fan-out.** One event feeds multiple consumers (Twin writer, Spark for BI, Flink for real-time RCA, cold storage to S3).
- **Ordering + replay.** Debug an incident by replaying the topic from a timestamp.

### 6.3.2 Where Spark fits

- **Batch analytics.** "Compute average utilization per link per hour over last 90 days." Runs nightly, writes to gold layer.
- **ML training data prep.** Aggregate telemetry into features for anomaly detection models.
- **Not real-time.** Spark Streaming has minute-level latency — fine for reports, wrong for incident response.

### 6.3.3 Where Flink fits

- **Real-time stateful processing.** Sessionize alerts into incidents. Correlate a BGP flap with a downstream latency spike within a 60-second window.
- **Complex event processing (CEP).** "If 3 links on the same PoP flap within 5 min, escalate to region-wide alert."
- **Sub-second latency.** Right tool for the Post-Sales side.

### 6.3.4 Where Data Lakes fit

- **Long-term storage of raw events.** Cheap, immutable, replay-able.
- **Medallion architecture** (bronze/silver/gold):
  - Bronze = raw Parquet, exactly as ingested.
  - Silver = deduped, joined with dimensions.
  - Gold = business-ready aggregates.
- **Compliance retention.** Regulatory audit trails live here for years.

### 6.3.5 How telemetry is processed end-to-end

1. NAPI-Read polls device → publishes to `device.counters` topic.
2. Flink consumes → maintains a rolling window per interface → emits derived `link.load.updated` events.
3. Twin-Writer consumes those → updates Neo4j edge properties.
4. Spark nightly job aggregates `device.counters` → writes `gold.per_link_per_hour` to Delta Lake.
5. Anomaly ML model reads gold → flags outliers → publishes to `alerts.anomaly`.
6. Splunk Adapter also publishes to `splunk.alerts` for classical rule-based alerting.
7. Mitigation Agent triggers on either channel.

### 6.3.6 How NetGraph scales for enterprise use

Beyond the tech, the **organizational** scaling matters:

- **Per-region deployment** — one stack per region, cross-region only for global roadmap views.
- **Feature flags** for agent rollout — new agents run in shadow mode, comparing to human decisions, before going live.
- **Rate limits per operator** — no operator can approve more than N pushes/hour.
- **Cost governance** — LLM usage metered per agent, per team.
- **Model registry** — every prompt and every model version tagged; rollback = swap the tag.

### 6.3.7 Big-data technologies that would improve the architecture

| Need | Tech | Why |
|---|---|---|
| Time-series at scale | **ClickHouse** or **TimescaleDB** | Billions of rows, sub-second aggregates |
| Feature store for ML | **Feast** or **Tecton** | Consistent features between training and inference |
| Data lake table format | **Delta Lake** or **Apache Iceberg** | ACID on S3, schema evolution, time-travel |
| Streaming SQL | **Materialize** | Real-time views over Kafka topics |
| Metadata / lineage | **DataHub** or **Amundsen** | Track which model used which feature from which source |
| Vector search for RAG | **Qdrant** or **Weaviate** | Runbook and doc retrieval at scale |
| Observability | **Prometheus + Grafana + OpenTelemetry** | Trace every agent decision |

---

# SECTION 6A — NETGRAPH DATA ARCHITECTURE

**Study Priority: MUST KNOW** — for an EDH interview, this is the section that most directly maps to the job.

This section is different from Section 6. Section 6 was about the *pipeline of tools* (Kafka, Spark, lake). This section is about **the data itself** — what NetGraph generates, its shape, and where each shape belongs.

## 6A.1 What data does NetGraph generate?

Six main flows. Understand each one's **shape**, **volume**, and **use case**:

| # | Data | Shape | Volume (PoC scale) | Freshness needed |
|---|---|---|---|---|
| 1 | Network topology | Graph (nodes + edges) | ~3K devices, ~10K links | Seconds when a link flaps |
| 2 | Device telemetry (SNMP counters) | Semi-structured time-series (JSON with timestamps) | ~KB per poll × interfaces × 30s | Minutes for planning, seconds for alerts |
| 3 | Splunk alerts | Semi-structured JSON | Bursty (10s–1000s/min in incidents) | Sub-second |
| 4 | Health probe results | Structured time-series | 1 sample/service/minute | Seconds |
| 5 | Agent tool-call traces & audit logs | Structured JSON | ~5 KB per agent turn | Not real-time — for audit |
| 6 | Runbooks, contracts, vendor docs | Unstructured text (Markdown/PDF) | Static, ~MBs | Only refreshed when docs change |

## 6A.2 Structured, semi-structured, unstructured — plain-language definitions

- **Structured** = fits neatly into rows and columns. Example: `service_id, latency_ms, timestamp`. Lives in Postgres or TimescaleDB.
- **Semi-structured** = has some shape but flexible fields. Example: Splunk alert JSON — timestamp is always there, but the payload varies per alert type. Lives in Kafka topics + object storage (S3/Parquet).
- **Unstructured** = free-form text. Example: runbook PDFs, contract terms. Lives in a vector database (Qdrant/Weaviate) after embedding, so RAG can retrieve chunks by meaning.

**Interview line:**
> "In NetGraph we have all three data classes. Topology is graph-shaped so it lives in Neo4j. Time-series telemetry is semi-structured so it lives in Kafka and Parquet. Runbooks are unstructured text so they're chunked, embedded, and stored in a vector DB for RAG retrieval. Picking the right store per shape is the first data-engineering decision."

## 6A.3 What belongs where

| Data | Store | Why |
|---|---|---|
| Topology (nodes, edges, service ↔ device links) | **Neo4j** | Graph queries are the primary access pattern |
| Live link load, health probes, SNMP counters | **TimescaleDB** or **ClickHouse** *(production)* / **Postgres** *(PoC)* | High-write time-series, aggregate queries |
| Raw Splunk alerts | **Kafka** (hot, days) + **S3/ADLS Parquet** (cold, years) | Replay + long-term retention |
| Service inventory, catalog, customer records | **Postgres** | Transactional, ACID, small volume |
| Runbooks, contracts, vendor docs | **Vector DB** (Qdrant/Weaviate) + object storage for originals | Semantic search for RAG |
| Agent audit logs | **Postgres** + append-only S3 archive | Queryable for compliance + immutable long-term |
| Snapshots (device configs pre-push) | **Object storage** (S3) | Blob data, referenced by ID |

## 6A.4 How data flows through the system — end to end

Follow one data point through the pipeline (production-scale view):

**[Production-scale — how it would evolve — the pipeline below is the design; PoC uses simpler HTTP calls]**

```
                      ┌───────────────────────────────┐
                      │       SOURCES (external)       │
                      │                                │
                      │  Splunk | Devices | Prober |   │
                      │  ServiceNow | Vendor portals   │
                      └────────────┬──────────────────┘
                                   │
                                   ▼
                      ┌───────────────────────────────┐
                      │       INGEST ADAPTERS          │
                      │  Splunk Adapter | NAPI-Read |  │
                      │  Health Prober                 │
                      │  (read-only, normalize schema) │
                      └────────────┬──────────────────┘
                                   │
                                   ▼
                      ┌───────────────────────────────┐
                      │         KAFKA (bus)            │
                      │                                │
                      │  splunk.alerts                 │
                      │  device.counters               │
                      │  health.samples                │
                      │  incident.events               │
                      │  audit.records                 │
                      └───┬──────────────┬──────────┬─┘
                          │              │          │
             ┌────────────┘              │          └───────────────┐
             ▼                           ▼                          ▼
    ┌──────────────────┐    ┌────────────────────┐   ┌───────────────────┐
    │   REAL-TIME       │    │  STREAM PROCESSING  │   │  BATCH ANALYTICS   │
    │   CONSUMERS       │    │  (Flink) — sessioni-│   │  (Spark) —         │
    │                   │    │  ze events into     │   │  historical aggs,  │
    │  Twin-Writer →    │    │  incidents, RCA     │   │  ML feature gen    │
    │  Neo4j + Time-DB  │    │  correlations       │   │  → gold Delta Lake │
    └────────┬─────────┘    └──────────┬──────────┘   └─────────┬─────────┘
             │                          │                        │
             ▼                          ▼                        ▼
    ┌───────────────────────────────────────────────────────────────────┐
    │                     DATA LAKE (S3 / ADLS / GCS)                    │
    │  Bronze: raw events (Parquet, immutable, days-to-years retention)  │
    │  Silver: cleaned, deduped, joined with dimensions                  │
    │  Gold:   business aggregates (per-link/hour, incident stats, ...)  │
    └───────────────────────────────────────────────────────────────────┘
                                       │
                        ┌──────────────┼──────────────┐
                        ▼              ▼              ▼
              ┌───────────────┐  ┌──────────┐  ┌────────────────┐
              │ Neo4j         │  │ Time-DB  │  │ Vector DB      │
              │ (topology)    │  │ (metrics)│  │ (RAG corpus)   │
              └───────┬──────┘  └────┬─────┘  └────────┬───────┘
                      │              │                 │
                      └──────────────┼─────────────────┘
                                     │
                                     ▼
                      ┌───────────────────────────────┐
                      │      NETGRAPH AGENTS           │
                      │  (read-only consumers)         │
                      │  Feasibility | Sellable-BW |   │
                      │  Impact | Path | Planning |    │
                      │  Mitigation                    │
                      └───────────────┬───────────────┘
                                     │
                                     ▼
                      ┌───────────────────────────────┐
                      │  EP TEAM CONSOLE (HITL)        │
                      │  Pre-Sales | What-If | Post-   │
                      │  Sales tabs + Approve button   │
                      └───────────────────────────────┘
```

## 6A.5 What should be stored in Neo4j (and what should NOT be)

**Store in Neo4j:**
- Devices, interfaces, links (nodes + edges)
- Service ↔ device relationships
- Customer ↔ service relationships
- Maintenance-window affects-relationships
- Small edge properties: `latency_ms`, `capacity_gbps`, `reliability_3m_pct`

**Do NOT store in Neo4j:**
- Raw SNMP counter time-series (millions of rows/hour) — belongs in a time-series DB
- Runbook text — belongs in a vector DB
- Long audit logs — belongs in append-only object storage
- Config snapshot blobs — belongs in S3

**Rule of thumb:** if the query is *"give me the path/neighborhood/blast radius"*, use Neo4j. If it's *"give me the average over the last 24 hours"* or *"find similar text"*, use something else.

## 6A.6 Where Kafka fits (plain language)

**Analogy:** Kafka is the **conveyor belt** in a factory. Producers drop items on; consumers pick them up. If a consumer is slow or crashes, items stay on the belt until it recovers. Multiple consumers can watch the same belt without interfering.

**Why NetGraph needs it in production:**
1. **Decoupling** — Splunk Adapter can push events without knowing who reads them.
2. **Replay** — debugging an incident? Replay the topic from a past timestamp.
3. **Fan-out** — one alert feeds Twin-Writer, Flink correlator, S3 archiver, all at once.
4. **Back-pressure absorption** — a Splunk alert storm won't overwhelm Neo4j; Kafka buffers.

**[PoC — what I actually built]**: NetGraph uses direct HTTP POSTs today (Splunk Adapter → Twin). Kafka is the production path.

## 6A.7 Where Spark fits

**Analogy:** Spark is the **overnight accountant**. It doesn't touch live traffic; it churns through last month's data and produces reports.

**Uses in NetGraph (production-scale):**
- Aggregate raw telemetry into hourly/daily rollups.
- Prepare training data for anomaly-detection ML models.
- Compute long-window KPIs (30-day reliability per link).

**Spark is NOT for real-time.** Flink is. If you're asked in the interview *"why Flink and not Spark for the mitigation path?"*, answer: *"Spark Streaming has minute-level latency and micro-batch semantics. Mitigation needs sub-second stateful event correlation, which is Flink's core strength."*

## 6A.8 Where telemetry data belongs

Two-tier storage:

1. **Hot tier** — last 7 days, in **TimescaleDB / ClickHouse**. Sub-second queries for the What-If and Post-Sales dashboards.
2. **Cold tier** — everything older, in **Parquet on S3**. Cheap. Queryable by Spark for reports.

Age-based lifecycle: nightly job promotes 7-day-old data from hot to cold, then deletes from hot.

## 6A.9 How logs are handled

Three different log streams:

| Stream | Purpose | Store | Retention |
|---|---|---|---|
| **App logs** (agent activity, HTTP requests) | Debugging | Loki or Elasticsearch | 30 days |
| **Audit logs** (every HITL approval, every push) | Compliance | Postgres + append-only S3 | 7 years (regulated) |
| **LLM trace logs** (tool calls, prompts, responses) | Model observability | LangSmith / Langfuse | 90 days |

**Interview line:** *"App logs are ephemeral debugging aids. Audit logs are legal evidence. LLM traces are model quality data. Three different retention policies, three different systems."*

## 6A.10 How a production-grade EDH would process NetGraph's data

Putting it all together, an Enterprise Data Hub view:

1. **Ingest** — Kafka Connect pulls from Splunk, SNMP pollers, ServiceNow. Sources unchanged (adapter-only).
2. **Bus** — Kafka topics, one per domain (`network.telemetry.*`, `service.health.*`, `incident.*`, `audit.*`).
3. **Process** — Flink for real-time (sessionization, RCA correlation); Spark for batch (aggregates, ML feature gen).
4. **Store** — medallion pattern in the lake; specialist stores (Neo4j, TimescaleDB, vector DB) as **materialized views** for specific query patterns.
5. **Govern** — schema registry (Confluent / Apicurio), lineage tool (DataHub / Amundsen), data catalog, access control per topic.
6. **Serve** — NetGraph agents read from Neo4j / Time-DB / vector DB. BI dashboards read gold-tier Parquet. ML models read features from a feature store.
7. **Observe** — every stage emits metrics to Prometheus; distributed traces via OpenTelemetry.

**Interview mic-drop line:**
> "The PoC is a single-process demo. A production EDH would put Kafka in front of every write path, use Flink for real-time correlation and Spark for batch, keep Neo4j and the time-series DB as materialized views over the lake, and add a schema registry plus lineage so any downstream consumer knows exactly where a data point came from and when it was last updated."

---

# SECTION 6B — WHY AI SHOULD NOT BE USED (mature engineering judgment)

**Study Priority: MUST KNOW** — this is where you separate yourself from candidates who "put AI on everything." Interviewers actively look for this maturity.

## 6B.1 The uncomfortable truth

Most enterprise problems do **not** need an LLM. LLMs are non-deterministic, expensive, latency-heavy, and hallucinate. If a `switch/case` or a SQL query solves your problem, use it. **NetGraph's design deliberately restricts the LLM to a narrow role** — precisely because most of the work is safer done by other tools.

## 6B.2 When deterministic systems are better

Use a deterministic system when:

- The problem has a **closed-form solution** (arithmetic, shortest paths, sorting).
- Correctness is **verifiable** (yes/no answers, constraint satisfaction).
- The **same input must always produce the same output** (regulatory, financial, safety-critical).
- Latency matters (< 50 ms).
- Cost per query matters (millions of queries/day).

In NetGraph:
- **Shortest path?** Dijkstra on Neo4j, not LLM.
- **Sellable-bandwidth math?** OR-Tools CP-SAT, not LLM.
- **Impact table?** Solver + rule table, not LLM.
- **Vendor CLI rendering?** Jinja template, not LLM.

## 6B.3 Why AI should not own mathematical calculations

Three reasons:

1. **LLMs approximate.** They're trained on text. They don't compute; they pattern-match on how numbers look in text.
2. **LLMs hallucinate numbers with fluent confidence.** "220 Gbps of headroom" sounds authoritative even when it's invented.
3. **Reproducibility is not guaranteed.** The same prompt can yield different numbers on different runs — a nightmare for audit and regression testing.

**NetGraph rule:** every number in every response must trace back to a solver output hash. The LLM writes the sentence; the solver produces the number.

## 6B.4 Why AI should not autonomously execute network changes

- **Blast radius.** One bad push on a core router can outage millions of customers.
- **Non-reversibility.** Some changes propagate faster than we can roll back (e.g., BGP route withdrawal).
- **Accountability gap.** If the AI acted alone, who is answerable to the regulator?
- **Regulatory risk.** EU AI Act likely classifies telecom-critical automation as *high-risk*, which mandates human oversight.

That is why NetGraph is **Level-2 HITL** (propose + human approve + execute with rollback), never **Level-3** (fully autonomous).

## 6B.5 Safety-critical system design principles applied to NetGraph

- **Fail closed, not open** — if the solver is unavailable, the agent refuses rather than guessing.
- **Defense in depth** — SHACL gate + HITL + snapshot + rollback + health verification are independent layers.
- **Bounded blast radius** — one intent, one device (or a tightly scoped set); no "run this everywhere."
- **Auditable trails** — every decision and every action recorded with timestamps and identities.
- **Reversibility** — every push has a pre-declared rollback.

## 6B.6 Human accountability

An AI cannot be held legally responsible. A person must be. NetGraph's HITL model makes this concrete: **the operator who clicks Approve is the person on the record.** The AI is a decision-support tool, not an agent of the company.

## 6B.7 Enterprise compliance & governance requirements

Real telco environments involve:

- **SOX / ISO 27001** audit trails (who did what, when).
- **GDPR** on customer data touched during operations.
- **NIS2 Directive** (EU) — critical-infrastructure operational resilience.
- **Change management** — often ITIL-based; changes go through a Change Advisory Board.
- **Segregation of duties** — proposer and approver are different people for high-risk changes.

An "autonomous AI" is incompatible with all of the above. HITL is the compliance-friendly design.

## 6B.8 When rule-based systems are preferable

Prefer rules over AI when:

- The domain is **narrow and stable** (a runbook exists and rarely changes).
- **Explainability is a hard requirement** (regulators want a decision tree, not a probability).
- The **cost of a wrong answer is catastrophic**.
- The organisation has **decades of documented playbooks** already.

Telecom has all of these. Which is why NetGraph pairs LLMs with rule-based intent catalogues, solver constraints, and SHACL policies — the rules cover the known-good cases; the LLM handles the fuzzy natural-language surface.

## 6B.9 When NOT to reach for an LLM at all

- Login and authentication.
- Billing calculations.
- Real-time control loops.
- Anything with cryptographic requirements.
- Deterministic search over structured data (SQL wins).
- Simple text extraction (regex often wins).

## 6B.10 Where AI *should* be used in NetGraph

Only where it adds value the alternatives can't:

- **Turning ambiguous natural-language asks into structured constraints** — a task tailor-made for LLMs.
- **Choosing which tools to call and in what order** — the tool-loop reasoning pattern.
- **Narrating a solver's proof in human-readable Markdown** — LLMs do this beautifully.
- **Retrieving and summarizing runbooks** (RAG).

## 6B.11 Where AI is deliberately NOT used in NetGraph

- **All arithmetic** — solver only.
- **All vendor CLI** — templates only.
- **Auto-execution** — HITL only.
- **Fault-injection triggering** — removed entirely in v2.
- **SLA renegotiation** — reframed to a `sla_risk` flag; EP humans decide.

**Interview line (memorize):**
> "Every 'AI-everywhere' proposal I saw in NetGraph's design phase was tested against the question: could a deterministic system do this instead? Wherever the answer was yes, the LLM was cut from the loop. That's why the LLM never computes numbers, never writes vendor commands, and never executes. It's the narrowest possible role that still adds value."

---

# SECTION 7 — RESPONSIBLE AI

**Study Priority: MUST KNOW** — Orange is a regulated EU telco. Every AI role there interviews on Responsible AI.

Responsible AI is not "add a filter." It is a **discipline** covering the entire lifecycle. NetGraph is a good case study because it operates in a **high-stakes, regulated, safety-critical** domain.

## 7.1 The seven principles (and how NetGraph maps to them)

### 1. Transparency
- **Principle:** users should know what the AI did and why.
- **NetGraph:** every response ships with a **solver proof object** and a **tool-call trace**. The UI has a "Trust Panel" showing model card, audit-chain integrity, override count. Operators see the exact reasoning path.

### 2. Explainability
- **Principle:** the reasoning must be inspectable.
- **NetGraph:** the LLM narrates a decision **grounded in tool results**. Every claim in the final Markdown must trace to a hash of a tool result. This is stronger than most enterprise AI.

### 3. Human oversight
- **Principle:** humans stay in control of consequential decisions.
- **NetGraph:** Level-2 HITL gate. No auto-execute, ever. Single-use bcrypt token, optional two-person rule, 10-min expiry.

### 4. Accountability
- **Principle:** someone is on the hook when things go wrong.
- **NetGraph:** audit chain records operator ID + token ID + timestamp for every approval. Every push has a name attached.

### 5. Safety
- **Principle:** the system must not cause harm even under failure.
- **NetGraph:** snapshot-before-push + auto-rollback + SHACL structural safety gate + solver-only intents. Defense in depth.

### 6. Fairness
- **Principle:** the system does not systematically disadvantage any group.
- **NetGraph in telco:** fairness = "no customer's incident gets deprioritized because of implicit bias in mitigation ranking." Achieved by making rank criteria explicit (recovery time × blast radius) and auditable, not learned.

### 7. Reliability
- **Principle:** the system behaves predictably.
- **NetGraph:** deterministic solver for all numbers, bounded agent loops (max 10 tool calls / 30s), fallback paths for every failure mode.

## 7.2 Risk management

Framework you should mention: **NIST AI RMF** (Govern → Map → Measure → Manage). In NetGraph terms:

- **Govern:** decide up-front what agents may and may not do (adapter-only, no CLI generation).
- **Map:** identify risks (hallucinated CLI, wrong routing decision, over-execution).
- **Measure:** track hallucination detection rate, rollback rate, operator override rate.
- **Manage:** if metrics drift, throttle or disable affected agents.

## 7.3 Monitoring AI in production

- **Per-agent latency SLO** (p95 < 30 s for Pre-Sales, < 60 s for Mitigation).
- **Hallucination detection rate** — response validator catches these before they reach the user.
- **Operator override rate** — if humans reject > 20% of proposals, retrain / reprompt.
- **Rollback rate** — if > 5% of pushes roll back, freeze auto-approval for high-severity.
- **Model drift** — snapshot representative queries monthly, compare responses.

## 7.4 HITL AI systems

The core insight: HITL is not "a human sometimes checks." It is **a designed interaction pattern** with:
- Clear **decision points** (approve / defer / reject).
- **Explanation** at each decision point.
- **Time budgets** so humans aren't the bottleneck.
- **Escalation paths** when the human can't decide.

## 7.5 Enterprise AI governance

**[Production-scale — how it would evolve]**

At Orange scale, you would add:
- **Model registry** with version + prompt + tool-set + owner + review date.
- **Prompt-change review process** (like code review for prompts).
- **Red-teaming** before deployment.
- **Regular audits** by an AI ethics board.
- **Kill switch** at the orchestrator level — disable one agent without touching the others.

## 7.6 Reliability & robustness (deep dive)

Responsible AI ≠ Safety only. **Reliability** = the system does what it says, every time, under load.

Reliability layers in NetGraph:

- **Solver-owned math** — deterministic, reproducible outputs.
- **Bounded loops** — max 10 tool calls, 30-second wall clock per agent.
- **Fallback tiers** — if the primary LLM API is down, route to a smaller model tier; if the solver is down, refuse rather than guess.
- **Idempotent tools** — every twin read/query is safe to retry.
- **Circuit breakers** on external dependencies (Splunk, vendor portals).

**Robustness** = the system degrades gracefully under weird input.
- **Ambiguous prompts** → agent asks a clarifying question.
- **Adversarial prompts** (prompt injection) → input sanitization + system-prompt hardening.
- **Missing tools** → agent returns `TOOL_UNAVAILABLE` with what it managed to gather.

## 7.7 AI audits — what auditors actually want to see

Auditors don't want your prompt. They want proof of **process discipline**. Show them:

1. **Every decision has a traceable input hash + output hash + model version + timestamp.**
2. **Every autonomous execution required a human's signed approval.**
3. **Every prompt version is under source control with an owner.**
4. **Every model change was preceded by an eval run and reviewed.**
5. **Rollback rate + override rate are monitored.**
6. **Access control** — who can approve what, at which severity.

NetGraph's **audit chain + HITL token + prompt registry** design was built with this in mind.

## 7.8 Monitoring AI systems in production (concrete metrics)

**[Production-scale — how it would evolve]**

| Metric | What it tells you | Alert if |
|---|---|---|
| Hallucination detection rate | Response validator catches | Trending up |
| Operator override rate | Human disagreement with AI | > 20 % over rolling window |
| Rollback rate | Bad mitigations | > 5 % of pushes |
| Mean time to answer (p95) | UX health | Above agent SLO |
| Tool-call fan-out | Complexity per query | Spike suggests confusion |
| LLM cost per query | Budget health | Cost/query trending up |
| Escalations to human | Cases the AI could not solve | Sudden jump |
| Solver infeasibility rate | Data quality upstream | Sudden jump |

## 7.9 Enterprise Responsible AI practices (frameworks to name-drop)

- **NIST AI RMF** (Govern → Map → Measure → Manage).
- **EU AI Act** — telecom operations tools likely fall in the **high-risk** category, mandating human oversight, audit logs, robustness testing.
- **ISO/IEC 42001** — AI management system standard.
- **Orange's own AI Principles** (public) — look them up before the interview.

## 7.10 How NetGraph currently addresses vs. how it could improve

| Principle | PoC today | Production improvement |
|---|---|---|
| Transparency | Tool-call trace + solver proof attached to every response | Add per-response confidence + coverage % to UI |
| Explainability | Markdown narrative grounded in tool results | Add "why not X" explanations for rejected alternatives |
| Human oversight | HITL approval token, single-use, 10-min | Add role-based approval + optional two-person rule |
| Accountability | Audit chain with operator ID | Push audit to append-only WORM storage; independent audit portal |
| Safety | Snapshot + rollback + Health Prober | Add SHACL policy library maintained by SecOps; automated red-team runs |
| Fairness | Explicit rank criteria in solver | Regular bias review of mitigation ranking across customers |
| Reliability | Bounded loops, deterministic solver | Full eval harness + shadow-mode deployment |
| Governance | Prompts in code | Prompt registry + review board + model card per agent |
| Monitoring | Basic app logs | Full LLM observability (LangSmith / Langfuse) + drift monitoring |

---

# SECTION 8 — HALLUCINATIONS

**Study Priority: MUST KNOW** — this is the single most-asked topic in enterprise AI interviews right now.

## 8.0 Frame hallucinations as a SYSTEM DESIGN problem (not just an LLM problem)

The mistake most candidates make: they treat hallucinations as *"the LLM is wrong."* The mature view is:

> **A hallucination is a system output that is ungrounded. The system, not the model, is responsible for preventing it from causing harm.**

Even a perfect LLM would hallucinate occasionally. The architecture must ensure that when it does, the harmful output is **detected and blocked** before it reaches a device or a customer. NetGraph's design does this at four independent layers: **grounding** (RAG), **structured outputs** (schema validation), **response validation** (numeric traceability), and **HITL** (human approval gate).

**Interview line:**
> "I don't design my system as if the LLM won't hallucinate. I design it as if it will — and I add layers so that a hallucination is caught before it can cause damage."

## 8.1 What is a hallucination?

**Definition:** an LLM output that is **fluent and confident but factually wrong or ungrounded**. Because the model was trained to produce plausible-sounding text, it will invent details rather than say "I don't know."

## 8.2 Why hallucinations occur

- LLMs are **next-token predictors**, not fact databases.
- Training data was static and stale.
- The model was rewarded for confident-sounding answers, not for calibrated uncertainty.
- Ambiguous prompts push the model into pattern-completion mode.

## 8.3 Types of hallucination

| Type | Example in NetGraph |
|---|---|
| **Factual** | "PAR-CORE-01 has 24 interfaces" when it actually has 32. |
| **Structural** | Invents a nonexistent BGP session between devices that aren't peers. |
| **Numerical** | Claims 200 Gbps headroom on a link that actually has 20 Gbps. |
| **Procedural** | Recommends a command that would take down the wrong interface. |
| **Contextual** | Applies EU regulation to an APAC customer. |
| **Overconfidence** | Says "certainly feasible" when it should be "likely feasible pending X." |

## 8.4 Why hallucinations are dangerous in telecom

- **Numerical hallucination on capacity** → oversold link → SLA breach.
- **Procedural hallucination on mitigation** → wrong device configured → outage widened.
- **Contextual hallucination on policy** → GDPR breach on customer data.
- **Structural hallucination on topology** → mitigation proposal that assumes a path that doesn't exist → operator wastes time verifying.

In the interview say:
> "Hallucinations in a telecom operations system are not stylistic issues — they can cause customer-facing outages and regulatory violations. That's why NetGraph's architecture is designed so the LLM is **structurally prevented** from producing the classes of output that would be dangerous."

## 8.5 Mitigation techniques (deep dive)

### RAG (Retrieval-Augmented Generation)
Give the LLM the exact runbook chunk before it answers. In NetGraph: Feasibility agent calls `wiki.search("Acme contract")` and grounds its answer in retrieved text. Reduces contextual and factual hallucination.

### Structured outputs
Force the LLM to output JSON matching a schema. In NetGraph: Mitigation Agent's intent JSON is schema-validated before it reaches NAPI-Write. Structural hallucination becomes a schema violation, which fails loudly.

### HITL
Even after all mitigations, a human reviews high-stakes decisions.

### Tool calling
Instead of asking the LLM to "compute headroom," you register a tool `solver.solve_feasibility` and let the model call it. The number comes from the tool, not the model. Numerical hallucination eliminated for tool-returned values.

### Validation pipelines
Post-hoc checks. NetGraph's **response validator** parses the Markdown and rejects any numeric claim not traceable to a tool result hash. This is a hard architectural gate.

### Confidence scoring
Ask the model to output a confidence score alongside its answer. If below threshold, escalate or abstain (`INSUFFICIENT_DATA`).

### Constraint checking
The SHACL safety gate on intents catches structural violations before execution.

### Retrieval systems
Vector DB (Qdrant/Weaviate) of runbooks, contracts, and vendor docs. Every fact-answer starts with retrieval.

### Grounding mechanisms
Give the model **facts**, not just questions. Grounded prompts halve hallucination rates in practice.

## 8.5b Enterprise risks of hallucinations (why enterprises fear this more than consumers)

- **Financial** — a wrong quote loses a deal or oversells capacity.
- **Regulatory** — an unsupported claim breaches GDPR, MiFID, or telecom-specific rules.
- **Reputational** — one viral bad response damages brand trust for years.
- **Liability** — if a customer acts on a hallucinated response and suffers loss, the enterprise is exposed.
- **Operational** — engineers stop trusting the tool; adoption collapses.
- **Auditability** — every hallucinated claim in an audit trail is a smoking gun.

## 8.5c Telecom-specific risks

- **Overselling capacity** on a link that isn't actually available → SLA breach.
- **Recommending the wrong reroute** → outage widened, not fixed.
- **Suggesting an intent that violates vendor rules** → device rejects, or worse, accepts and misbehaves.
- **Naming a device or link that doesn't exist** → operator wastes minutes hunting during an incident.
- **Applying wrong regulatory context** (EU rule to APAC customer) → compliance violation.
- **Confidently wrong latency numbers** → customer signs an SLA the network cannot meet.

## 8.5d Failure-scenario walkthroughs (memorize these)

**Scenario 1: Numeric hallucination.**
- *Ungrounded output:* "PAR→FRA has 220 Gbps headroom" (invented).
- *NetGraph defense:* solver call is mandatory; response validator hashes the number against solver output; mismatch → reject + reprompt.

**Scenario 2: Procedural hallucination.**
- *Ungrounded output:* Mitigation intent says `shutdown interface ge-0/0/0` on the wrong device.
- *NetGraph defense:* intent JSON is schema-validated; NAPI-Write template renders only from the bounded intent catalogue; SHACL gate blocks pushes that violate structural policy; HITL operator sees a preview before approving.

**Scenario 3: Structural hallucination.**
- *Ungrounded output:* "reroute via PAR-CORE-99" — a device that doesn't exist.
- *NetGraph defense:* every path proposal must come from `twin.k_shortest_paths`, which only returns real nodes; response validator rejects any device reference not present in a tool result.

**Scenario 4: Contextual hallucination.**
- *Ungrounded output:* "GDPR does not apply to this Acme deployment" — applied wrong regulation.
- *NetGraph defense:* RAG grounds contract-relevant facts from the wiki store; if wiki retrieval returns nothing, agent abstains with `INSUFFICIENT_DATA`.

## 8.5e Architectural mitigation stack (the four independent layers)

```
Layer 1 — GROUNDING
   RAG retrieves relevant facts before the LLM speaks.
   Solver is called for every quantitative claim.

Layer 2 — STRUCTURED OUTPUTS
   Every agent's output is a JSON schema.
   Malformed output is rejected before it leaves the agent.

Layer 3 — VALIDATION PIPELINES
   Response validator parses the final Markdown.
   Any number / device / path not traceable to a tool result → reject.
   Any intent JSON not matching the bounded intent catalogue → reject.

Layer 4 — HUMAN-IN-THE-LOOP
   For consequential actions (device push), a human must approve.
   Preview + blast radius + rollback intent shown.
   Approval is single-use, time-bounded, and audited.
```

Each layer catches things the others miss. This is **defense in depth**, applied to LLMs.

## 8.6 Is NetGraph susceptible to hallucination?

**Structurally, no — for the classes that matter.** The design principles ensure:
- **Numbers come from the solver.** Cannot be hallucinated.
- **Actions come from a bounded intent catalogue.** Cannot invent new commands.
- **Every claim is validated against tool result hashes.** Anything ungrounded gets rejected.

**Where hallucination could still leak in:**
- The **narrative synthesis** at the end ("this is a low-risk change" — is it really?). Mitigation: keep narrative claims tied to solver-computed properties (blast radius, expected recovery).
- **RAG retrieval quality** — if the wrong runbook chunk is retrieved, the answer inherits the error. Mitigation: chunk quality curation + retrieval eval loop.
- **Tool selection** — the LLM might skip a tool it should have called. Mitigation: minimum-required-tools per agent class enforced by the orchestrator.

---

# SECTION 9 — LLM SYSTEM DESIGN

**Study Priority: HIGH PRIORITY** for the tool-loop + structured-output + multi-agent concepts. **NICE TO KNOW** for LangGraph internals — say *"I chose LangGraph for X reason, but I'm not claiming deep expertise in its internals."*

## 9.1 Why LLMs at all?

Because the **input side is fuzzy**. A sales engineer will type *"Acme needs a 200G Paris-Frankfurt link, Palo Alto FW, by July, EU-only"*. No traditional API handles that. LLMs are the right tool for **unstructured-to-structured translation** and **narrative synthesis**.

**Where LLMs are NOT used in NetGraph:**
- Arithmetic (solver does it)
- Vendor CLI generation (templates do it)
- Deciding when to auto-execute (never — HITL does it)

## 9.2 Why multi-agent?

Discussed in §3.1. Summary: **specialization + bounded blast radius per agent**.

## 9.3 LangGraph architecture decisions

**Why LangGraph specifically:**
- First-class support for **tool loops** (not just linear chains).
- Explicit **state graphs** — you can visualize and debug the flow.
- Support for **checkpointing** — resume an agent mid-loop if a tool times out.
- Integrates with LangSmith for observability.

**Alternatives considered:**
- **Raw OpenAI function calling** — works but no state management.
- **Autogen** — good for research, less production-hardened.
- **Custom orchestrator** — more work, more control. NetGraph could migrate here later if LangGraph becomes a constraint.

## 9.4 Tool-calling workflow

- Each agent has a **registered tool set** in its config.yaml.
- Tools are Python functions with typed inputs (Pydantic models).
- The LLM sees the tool schema, picks one, calls it, sees the result, iterates.
- Every call is logged with input/output hashes.

## 9.5 Structured outputs

- Every agent has an **output schema** (JSON) declared in `prompts/<agent>/v1_schema.json`.
- The LLM is instructed to produce JSON matching the schema.
- The response validator rejects malformed outputs and reprompts once; if second try fails, escalate.

## 9.6 Memory management

- **Session state** stored in Postgres per user × per tab (multi-turn chats).
- **Prompt cache** for high-frequency prompts (Anthropic prompt caching cuts token cost 90% on repeated system prompts).
- **Twin state is NOT in the LLM context** — the LLM queries it via tools each time. Keeps context small, keeps decisions grounded on current data.

## 9.7 Failure handling

| Failure | Handling |
|---|---|
| Tool timeout | Retry once; on second failure, agent returns `TOOL_UNAVAILABLE` with partial results |
| LLM API error | Backoff + retry; fall through to a smaller model tier |
| Schema violation | Reprompt with the error; if still bad, escalate |
| Agent hits max iterations | Return `INSUFFICIENT_DATA` with what it tried |
| Solver infeasible | Return infeasibility with binding constraints |
| Response validator rejects | Reprompt with rejection reason |

## 9.8 Orchestration logic

- Orchestrator = tiny classifier LLM + intent-keyword router.
- Given a user message, it picks one of the six specialists.
- Ambiguous → asks a clarifying question.
- Multi-part questions → sequential specialists, each with its own context.

## 9.9 What a production-grade LLM architecture looks like

**[Production-scale — how it would evolve]** — none of this is in the PoC. Present these as design ideas, not experience.

- **Model router** — pick model by cost/capability per request (Claude Haiku for routing, Sonnet for analysis, Opus for high-stakes mitigation).
- **Prompt registry with version control** — treat prompts like code.
- **Eval harness** — golden set of ~500 queries; regression tests before any prompt change.
- **Shadow mode** — new agent versions run alongside old, comparing outputs, before going live.
- **Guardrails layer** (e.g., NeMo Guardrails) for input/output safety.
- **Rate limits and cost caps** per user, per team, per agent.
- **Observability** — LangSmith or Langfuse traces every agent turn.

> If asked "have you built any of this?" answer honestly: *"No — I built the tool-loop pattern and the response validator in the PoC. The rest is what I'd add if the tool went into production."*

---

# SECTION 9A — FAILURE SCENARIOS

**Study Priority: HIGH PRIORITY** — the "what if X breaks?" question is a favorite of senior interviewers testing engineering maturity.

Frame every answer with four beats: **What can fail? → How does it fail? → How do we detect it? → How do we recover?**

## 9A.1 LLM failures

- **What can fail:** provider outage, rate limit, latency spike, model returns malformed output, model refuses due to safety filter.
- **Failure mode:** requests time out or return garbage. Agent stalls.
- **Detection:** per-request timeout; response validator catches malformed JSON; latency SLO alerts.
- **Recovery:**
  - Retry once with backoff.
  - Fall through to a smaller/cheaper model tier.
  - If still failing → return `LLM_UNAVAILABLE` to the user with a friendly message; queue for later replay.
- **Production consideration:** multi-provider abstraction (Anthropic + Azure OpenAI + a self-hosted fallback) so no single provider outage is fatal. **[Production-scale — how it would evolve]**

## 9A.2 Agent failures

- **What can fail:** agent hits max iterations without converging; picks the wrong tool; loops.
- **Failure mode:** slow response, or `INSUFFICIENT_DATA` verdict, or wrong answer.
- **Detection:** iteration counter + wall-clock budget in the tool-loop runtime; response validator; operator override rate metric.
- **Recovery:**
  - Bounded loops: hard cap at 10 tool calls / 30 seconds; agent returns `INSUFFICIENT_DATA` with what it tried.
  - Escalation to human operator with the partial trace.
  - Automatic ticket for prompt tuning.
- **Production consideration:** shadow-mode deployment of new agent versions before switchover.

## 9A.3 Retrieval (RAG) failures

- **What can fail:** vector DB down; embedding drift after model change; retrieval returns irrelevant chunks; corpus is stale.
- **Failure mode:** agent grounds on wrong context → contextual hallucination.
- **Detection:** retrieval-relevance eval; agent abstention rate; per-chunk retrieval frequency (a rarely-retrieved chunk may be misindexed).
- **Recovery:**
  - Cache last-known-good embeddings.
  - Refuse to answer if no chunks above relevance threshold.
  - Fallback to keyword search when vector search is unhealthy.
- **Production consideration:** re-embedding pipeline on any model/prompt change, plus a corpus refresh schedule owned by a data steward.

## 9A.4 Digital Twin failures

- **What can fail:** Neo4j crashes; stale data; write throughput saturated; graph consistency broken by partial updates.
- **Failure mode:** agents answer with outdated topology; solver produces wrong paths.
- **Detection:** Twin freshness heartbeat (last-update timestamp per node type); health check on each store.
- **Recovery:**
  - **[PoC — what I actually built]** — single Neo4j instance; failure = downtime.
  - **[Production-scale — how it would evolve]** — Neo4j causal cluster (leader + read replicas); Kafka replay to rebuild state from bronze events; per-region sharding so one shard failure doesn't blackhole all queries.
  - Agents check freshness; if stale beyond threshold, refuse and alert.

## 9A.5 Telemetry failures

- **What can fail:** SNMP polls fail; NetConf sessions drop; Splunk stream lags; probes blocked by ACL.
- **Failure mode:** Twin looks healthy but reflects state from hours ago.
- **Detection:** per-source last-seen timestamp; per-service probe cadence monitor; anomaly on flat-lined counters.
- **Recovery:**
  - Multiple data sources: Splunk (events) + NAPI-Read (state polls) + Health Prober (synthetic) — losing one doesn't lose all signal.
  - Explicit `STALE_DATA` verdict from agents when freshness is below threshold.
  - Alert on-call to check adapter health.

## 9A.6 Network failures

- **What can fail:** management-plane connectivity to devices dies; vendor portal API is throttled; a whole POP loses reachability.
- **Failure mode:** NAPI-Read returns errors; mitigations can't be pushed.
- **Detection:** per-device reachability probe; adapter error-rate metric.
- **Recovery:**
  - Graceful degradation: agents mark affected devices as "unmanaged"; solver excludes them from feasibility.
  - Push retries with backoff.
  - Escalate to human if reachability doesn't return within budget.

## 9A.7 HITL failures

- **What can fail:** operator approves the wrong proposal; token leaks; approval flow bypassed; operator not available in time.
- **Failure mode:** wrong change pushed, or SLA breach because no one clicked.
- **Detection:** audit chain flags token reuse; approval latency SLO; post-mortem review of overrides.
- **Recovery:**
  - Single-use bcrypt token, 10-min expiry.
  - Optional two-person rule for high-blast-radius intents.
  - Automatic escalation to secondary approver if primary doesn't respond within incident SLA.
  - Post-mortem loop: bad approvals feed back into prompt/UX tuning.
- **Production consideration:** RBAC on which intents each role can approve; per-role rate limits.

## 9A.8 Data failures

- **What can fail:** schema drift in Splunk events; catalog data corrupted; contract wiki edited to wrong content.
- **Failure mode:** downstream parsing errors; wrong grounding; wrong quotes.
- **Detection:** schema-registry validation at ingest; data-quality monitors (row counts, null rates); wiki change alerts.
- **Recovery:**
  - Reject non-conforming events at the adapter (fail closed).
  - Data-lake bronze layer preserves raw events for replay after fix.
  - Versioned wiki with rollback.

## 9A.9 Validation failures

- **What can fail:** response validator misses an ungrounded number; schema is too lax; policy gates outdated.
- **Failure mode:** hallucination reaches the user, or bad intent reaches NAPI-Write.
- **Detection:** shadow-mode diffing against golden set; operator override spike.
- **Recovery:**
  - Update validator rules.
  - Tighten schemas.
  - Add missing SHACL policies.

## 9A.10 Kafka / Spark / pipeline failures

**[Production-scale — how it would evolve]** — the PoC does not use Kafka/Spark yet.

- **Kafka broker failure:** topics replicated across brokers; consumer groups resume from last committed offset. Producers use idempotent writes.
- **Consumer lag:** monitor consumer-group lag; scale consumer instances horizontally.
- **Spark job failure:** re-run from checkpoint; bronze data is immutable so replays are safe.
- **Flink job failure:** stateful checkpoints in S3; restart from last checkpoint.
- **Schema evolution:** enforced via schema registry with backward-compatibility rules.

## 9A.11 The "resilience mindset" summary

**Interview line:**
> "I designed NetGraph assuming every component fails eventually. Each agent has bounded loops so it can't hang. Each write path can be replayed from Kafka. Each device change has a snapshot and a pre-declared rollback. Each answer either grounds in tool results or refuses. The system's job isn't to be perfect — it's to fail visibly and recoverably."

---

# SECTION 9B — TECHNOLOGY TRADE-OFFS

**Study Priority: MUST KNOW** — "why this technology and not X?" is the second-most-asked interview question after "walk me through the architecture."

For each decision, use the four-beat template: **Problem → Choice → Alternative → Trade-off.**

## 9B.1 Neo4j vs PostgreSQL

- **Problem:** store network topology and answer graph queries (paths, neighborhoods, blast radius).
- **Choice:** Neo4j.
- **Alternative:** PostgreSQL with recursive CTEs.
- **Trade-off:** Neo4j wins on graph-native query expressiveness and performance for path queries; loses on ecosystem breadth, operational tooling, and cost. For a topology-heavy workload the win is worth it. For flat tabular data, Postgres would win.

## 9B.2 LangGraph vs LangChain

- **Problem:** build agents that reason via tool loops, not just linear chains.
- **Choice:** LangGraph.
- **Alternative:** raw LangChain, or plain OpenAI function calling.
- **Trade-off:** LangGraph gives you explicit state graphs, checkpointing, and better debuggability. It's more setup than plain function calling but pays back the moment the agent has to loop or branch. LangChain (non-graph) tends to hide the flow, which hurts observability. **[NICE TO KNOW]** — don't overclaim expertise; say *"I chose LangGraph for the state-machine model."*

## 9B.3 Kafka vs direct API ingestion

- **Problem:** move events from external sources into the Twin reliably.
- **Choice:** Direct HTTP in the PoC; Kafka in production.
- **Alternative:** synchronous REST calls forever; or a message queue like RabbitMQ.
- **Trade-off:** Direct APIs are simpler to build (great for PoC) but couple producer and consumer, lose events on outages, and don't allow replay or fan-out. Kafka adds ops complexity but gives replay, decoupling, and horizontal scale. RabbitMQ is easier to operate than Kafka but weaker at replay and analytics-scale throughput.
- **[PoC — what I actually built]** direct HTTP. **[Production-scale — how it would evolve]** Kafka.

## 9B.4 Spark vs Pandas

- **Problem:** aggregate large volumes of telemetry into rollups and ML features.
- **Choice:** Spark for production; Pandas would be fine for the PoC's small scale.
- **Alternative:** Pandas + Dask.
- **Trade-off:** Pandas is friction-free but single-node — it dies at hundreds-of-millions of rows. Spark scales horizontally but has JVM overhead and steeper learning curve. Dask is a middle ground. For enterprise EDH scale, Spark is the industry standard.

## 9B.5 Data Lake vs Data Warehouse

- **Problem:** where do we store raw + processed data for years, cheaply?
- **Choice:** Data Lake (S3 + Parquet + medallion tiers).
- **Alternative:** Snowflake / BigQuery / Redshift.
- **Trade-off:** Warehouses give better SQL performance and governance out of the box but cost more and constrain data shape (structured only). Lakes are cheap and flexible (all data shapes welcome) but require more engineering discipline for quality. Modern **lakehouse** (Delta Lake, Iceberg, Hudi) blur the line and are the practical answer for most enterprise EDH designs.

## 9B.6 AI Agents vs rule-based systems

- **Problem:** answer diverse operational questions from natural-language input.
- **Choice:** hybrid — LLMs for the fuzzy surface, rules and solvers for the deterministic core.
- **Alternative:** pure rules (playbooks + a decision tree) or pure LLM ("let the model figure it out").
- **Trade-off:** Pure rules can't handle unstructured input but are perfectly auditable. Pure LLM handles fuzziness but hallucinates. The hybrid gets the best of both — LLM for translation and narration, rules/solvers for correctness. See Section 6B.

## 9B.7 HITL vs fully autonomous execution

- **Problem:** who executes the change once we know what to do?
- **Choice:** Level-2 HITL.
- **Alternative:** Level-3 autonomous execution (AI decides and acts).
- **Trade-off:** Autonomy is faster and doesn't need on-call humans. HITL is slower but keeps a human answerable to regulators. In a safety-critical, regulated telecom environment, the accountability gap alone forces HITL. See Section 6B.4.

## 9B.8 OR-Tools CP-SAT vs custom heuristics

- **Problem:** solve constraint problems like sellable-bandwidth and mitigation ranking.
- **Choice:** Google OR-Tools CP-SAT.
- **Alternative:** hand-written greedy heuristics; or a MILP solver like Gurobi.
- **Trade-off:** CP-SAT is free, well-supported, expressive, and returns proofs of infeasibility. Custom heuristics are faster to write for one problem but don't generalize and are hard to explain. Commercial solvers (Gurobi) are faster on some problems but cost money and add a vendor dependency.

## 9B.9 Vector DB (Qdrant/Weaviate) vs full-text search (Elasticsearch)

- **Problem:** retrieve relevant runbook chunks for RAG.
- **Choice:** Vector DB.
- **Alternative:** Elasticsearch keyword/BM25 search.
- **Trade-off:** Vector search finds semantically similar text even when wording differs. Keyword search is faster and cheaper but misses paraphrases. Hybrid (both, then rerank) is the enterprise-grade answer. **[Production-scale — how it would evolve]** — a hybrid retrieval + reranker is the mature choice; the PoC just uses one.

## 9B.10 Model choice (Anthropic Claude family) vs alternatives

- **Problem:** need a strong reasoning LLM with good structured-output support.
- **Choice:** Claude (via API).
- **Alternative:** GPT-4-class, Gemini, open-weights (Llama, Mistral).
- **Trade-off:** Managed APIs (Claude / GPT / Gemini) have the best quality and simplest ops but you don't own the model. Open-weights give control and privacy but require GPU infra and MLOps discipline. For a PoC, managed API is the right call. For production in a regulated telco with data-residency concerns, you'd evaluate self-hosted or EU-region deployments.

---

# SECTION 10 — INTERVIEW PREPARATION

**Study Priority: MUST KNOW** — the questions in this section are the ones most likely to be asked.

## 10.1 Twin / Neo4j questions

- Why did you choose Neo4j over PostgreSQL for topology?
- Explain the CAP tradeoffs of your Twin. Is it CP or AP?
- How would you handle a Neo4j primary failure in production?
- How does your Twin stay consistent with the real network?
- What's the cost of adding a new node type to the Twin? (schema evolution)
- If Neo4j didn't exist, how would you build the Twin in PostgreSQL? What would you lose?
- How do you version the topology so you can query historical state?

## 10.2 Agent + LLM questions

- Why multi-agent rather than one big agent with all tools?
- How do you prevent one hallucinated agent output from poisoning downstream agents?
- What's the difference between a tool-loop agent and a linear pipeline agent? Why does NetGraph use the former?
- Walk me through how the Mitigation Agent produces its ranking. Where does the LLM stop and the solver start?
- If your LLM provider is down, does the system still work? At what degraded level?
- How do you evaluate agent quality? Show me your eval harness design.
- What's your prompt versioning strategy? How do you roll back a bad prompt?
- How would you A/B test a new agent version against the old?

## 10.3 Data engineering / Enterprise Data Hub questions

- Draw the production data pipeline on a whiteboard.
- Where would you put Kafka? Why?
- Explain your medallion architecture. What's in bronze vs silver vs gold?
- How do you handle late-arriving events?
- What's your data retention policy? Why?
- How would you support both real-time (Flink) and batch (Spark) consumers off the same event stream?
- How do you handle schema evolution across Kafka topics?
- What's your feature store strategy? Why do you need one for NetGraph?

## 10.4 Networking questions

- What is the difference between latency and jitter?
- Why is TWAMP better than ICMP for continuous measurement?
- Explain BGP session flap in one sentence. What are the common causes?
- How does ISIS metric shifting reroute traffic?
- Why does NetGraph use synthetic probes instead of relying only on device counters?

## 10.5 Scale + design questions

- Take NetGraph from 3K devices to 100K. What changes?
- Take NetGraph from 1 region to global multi-region. What changes?
- What's your disaster recovery strategy?
- What's the p95 latency you'd commit to for the Mitigation Agent? How would you defend it?
- Where's the biggest single point of failure in the current PoC?
- How would you handle 10× the number of concurrent EP users?

## 10.6 Tradeoff questions

- Why not just build a rule-based system? What do LLMs add over `if incident.type == 'bgp_flap': run_playbook_42`?
- Why did you keep Level-2 HITL instead of Level-3 auto-execute?
- Why not use a graph neural network to predict mitigations?
- What's the cost of a false negative from your solver? A false positive?
- Why do you have both Splunk polling **and** webhook receiving? Isn't that duplication?

## 10.7 Responsible AI questions

- Walk me through your response validator. What does it catch, what does it miss?
- How do you prove to a regulator that the AI didn't make a specific decision alone?
- How do you handle a scenario where the AI proposal is subtly biased against a particular customer?
- What's your kill switch? At what layer is it implemented?
- Who owns the risk when an LLM hallucination causes a rollback?
- How do you evaluate your system for fairness in a telco context where "fairness" is unusual?

## 10.8 Hallucination questions

- Give me three concrete hallucinations your system could produce and how you prevent each.
- Is grounding via RAG enough? What else do you need?
- How do you measure hallucination rate in production?
- What's a hallucination that would slip past your response validator?
- Why is structured output not sufficient by itself?

## 10.9 Telecom-specific questions

- How does NetGraph fit into a real Orange NOC workflow today? Where does it plug in? Where does it stop?
- How would you handle a **multi-vendor** mitigation that touches Cisco, Juniper, and Nokia in one push?
- What's the failure mode you're most afraid of? How do you defend against it?
- How do you handle scheduled maintenance vs a real incident?
- What's your relationship with ServiceNow? Splunk? Vendor portals?

## 10.10 Killer "senior architect" questions (be ready)

- If you had to rewrite NetGraph from scratch today, what would you change and why?
- What's the biggest architectural bet you made that you'd defend for another year, and one you'd revisit?
- If Orange decides to open-source NetGraph, what has to change first?
- Draw the failure modes matrix — for each critical component, list detection + mitigation + blast radius.
- Which part of the system would you build differently if you had to comply with an EU AI Act "high-risk" classification?
- If tomorrow your LLM provider raised prices 10×, how would you respond?
- What percentage of the value comes from the LLM vs the solver? Defend the number.
- What would it take for you to trust an auto-execute (Level-3) mode?

---

# APPENDIX A — 60-second elevator pitch (memorize verbatim)

> "NetGraph is an internal AI decision-support tool for Orange Business's Evolution Platform team. It combines a Neo4j digital twin of the backbone network, a Google OR-Tools constraint solver, and a team of LangGraph AI agents to answer three kinds of questions in seconds instead of hours: can we sell this deal, what happens if I make this change, and how do I mitigate this incident before an SLA breach. The architecture is adapter-only — read-only from every existing system — and every device change goes through a human-in-the-loop approval gate with automatic snapshot and rollback. The core anti-hallucination guarantee is that the LLM never generates numbers or vendor commands; the solver produces every number and NAPI-Write renders vendor CLI from a bounded intent catalogue. It's built as a PoC today; the production path is a Kafka-backed data hub feeding Neo4j for topology, ClickHouse for time-series, and a data lake for long-term analytics."

# APPENDIX B — What "adapter-only, EP-centric" really means (the design constraint that shaped everything)

- **We never ask another team to change how they work.** Splunk stays Splunk. ServiceNow stays ServiceNow. Vendor portals stay vendor portals. NetGraph plugs in on the outside.
- **The only outbound signals are two webhooks:** `service.degraded` and `service.restored`. EP team owns customer comms.
- **No customer-facing UI.** No SLA renegotiation. No new business processes.
- **This constraint is what makes the tool actually adoptable inside a large telco** — the political cost of touching other teams' tooling is enormous.

# APPENDIX C — The three sentences that summarize NetGraph's safety model

1. **The LLM chooses strategy; the solver owns math; templates own vendor commands.**
2. **Every device change is snapshot → HITL-approved → pushed → health-verified → auto-rolled-back on failure.**
3. **Every claim in every response traces to a hash of a tool result — otherwise the response validator rejects it.**

If you can say those three sentences with conviction, you can defend NetGraph in any interview room.
