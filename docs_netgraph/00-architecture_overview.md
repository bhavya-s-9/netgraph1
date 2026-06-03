# Architecture Overview

High-level system structure and component relationships.

---

## Goal

Operator-grade autonomous network operations platform. Mirrors NetoAI's product surface (NAPI + DigiTwin + ViNG + safety + audit) at simulator scale. Runs on a single laptop. No real network needed.

---

## Seven-process architecture

Two frontends, five backend services.

```
┌──────────────────────────┐         ┌──────────────────────────┐
│      Sim Console          │         │     Operator Console      │
│      React + Vite         │         │     React + Vite          │
│      Port 3001            │         │     Port 3030             │
│      (lab / demo runner)  │         │     (NOC operator)        │
└───────────┬──────────────┘         └────────────┬─────────────┘
            │ HTTP + WS                           │ HTTP + WebSocket
            │ (sim only)                          │
            │                ┌────────────────────┴────────────────────┐
            │                │                                          │
            │                ▼                                          ▼
            │       ┌──────────────────┐                       ┌──────────────────┐
            │       │   Agents          │◀──────────────────── │      NAPI          │
            │       │   (ViNG + GSPEC)  │                       │   (write path)     │
            │       │   Port 8105       │      intents          │   Port 8004        │
            │       │                   │                       │                   │
            │       │   6 LLM agents    │                       │   Vendor CLI       │
            │       │   + Wiki maint    │                       │   render + grade   │
            │       │   + audit chain   │                       │   + snapshot       │
            │       └─────┬──────┬──────┘                       └─────────┬──────────┘
            │             │      │                                        │
            │             │      │ tools                                  │
            │             ▼      ▼                                        │
            │       ┌──────────────────┐                                 │
            │       │      Twin         │                                 │
            │       │   (DigiTwin)      │                                 │
            │       │   Port 8003       │                                 │
            │       │                   │                                 │
            │       │   Neo4j KG +      │                                 │
            │       │   what-if +       │                                 │
            │       │   enrichment +    │                                 │
            │       │   forecasting     │                                 │
            │       └────────┬─────────┘                                 │
            │                │                                            │
            │                │ live sync                                  │
            │                ▼                                            │
            │       ┌──────────────────┐                                 │
            │       │     Ingest        │                                 │
            │       │     Port 8002     │                                 │
            │       │                   │                                 │
            │       │   normalize       │                                 │
            │       │   dedup           │                                 │
            │       │   correlate       │                                 │
            │       │   Situations      │                                 │
            │       └────────┬─────────┘                                 │
            │                │                                            │
            │                │ telemetry                                  │
            ▼                ▼                                            ▼
┌────────────────────────────────────────────────────────────────────────────┐
│                              Simulator                                       │
│                              Port 8001                                       │
│                                                                              │
│  3000 devices (6 vendors)                                                   │
│  syslog + SNMP + gNMI emitters                                              │
│  BSS / CRM endpoints                                                        │
│  CLI grader (validates NAPI's commands)                                     │
│  fault injection control plane (driven only by Sim Console)                 │
└────────────────────────────────────────────────────────────────────────────┘
```

The Sim Console is the **only** client allowed to call `/sim/faults/*`. The Operator Console has no fault-injection routes wired into its API layer — this preserves the zero-cheat boundary at the network layer, not just by convention.

---

## Process roles

### 1. Simulator (port 8001)

Models the entire outside world: network devices, customers, services, BSS/CRM.

- Generates and serves topology (3000 devices, 6 vendors, 5G core)
- Emits telemetry continuously (syslog, SNMP traps, gNMI streams)
- Counter drift baseline so predictive agents have signal even without faults
- Fault injection control plane for operator-triggered scenarios
- BSS/CRM endpoints: customers, services, tickets, notifications
- CLI grader: NAPI sends real vendor commands here, sim validates and applies if valid

### 2. Ingest (port 8002)

Turns raw telemetry into actionable Situations.

- Multi-protocol normalizer (syslog regex, SNMP MIB-based, gNMI structured)
- Output: TMF-642 alarm shape
- Dedup window per `(device, alarm_type, interface)`
- Correlator with primacy table — promotes the root symptom, suppresses cascade
- Situation state machine: NEW → ENRICHING → PROMOTED → CLOSED
- Flap detection separates noise from genuine state changes

### 3. Twin (port 8003)

The DigiTwin: knowledge graph + simulation + enrichment + forecasting.

- Neo4j as graph store
- TMF-639/638/629 read endpoints
- Topology queries: neighbours, blast radius, alternate paths
- Live oper_status updates from sim telemetry
- Enrichment: weather joined per site, coverage class joined per location
- Historian: per-device counter history
- What-if engine: deterministic subgraph mutation, no LLM in simulation core
- Forecasting: trend extrapolation on counters

### 4. NAPI (port 8004)

The write path. Translates intents into vendor commands. Multi-protocol facade.

- Intent catalogue (~20 actions matching NetoAI's scope)
- Vendor CLI templates per vendor (Cisco IOS-XE, Cisco IOS-XR, Nokia SR-OS, Juniper Junos, Huawei VRP, Ericsson)
- Renderer: intent + device → vendor commands
- Driver abstraction: sim_driver today, real Netmiko/ncclient swappable later
- Config snapshot before each write
- Rollback on failure
- TMF-640 Service Activation endpoints
- Confirmation polling: verifies twin oper_status reconverged

### 5. Agents (port 8105 — shifted +100 from canonical 8005 per ADR-0016)

The reasoning layer. **Seven agents** total: six ViNG-equivalent agents (Troubleshooting, Alarm Prediction, Capacity Management, Config Management, Customer Ops, Network Planning) plus the **Wiki Maintainer** utility agent. The Wiki Maintainer counts toward agent process metrics, health-strip dots, and the `agent_*` dashboards even though it never reads alarms directly — it processes `situation.closed` events and runs the weekly lint pass.

- **Troubleshooting Agent**: alarm ingest, RCA, plan recommendation
- **Alarm Prediction Agent**: timer-driven slope detection
- **Capacity Management Agent**: trend extrapolation, breach prediction
- **Config Management Agent**: drift detection, auto-rollback proposal
- **Customer Ops Agent**: impact resolution, notification, SLA credit
- **Network Planning Agent**: what-if scenarios, rollout proposals
- **Wiki Maintainer Agent** (utility): updates the case wiki on successful closures
- **G-SPEC**: declarative SHACL-style safety constraints in YAML
- **Audit writer**: hash-chained append-only log
- All agents call into Twin (read) and NAPI (write through HITL gate)

### 6. Operator Console (port 3030)

NOC operator's UI. React + Vite. **Eight functional tabs + a Health route** (Operations, Map, Agents, Predictive, Diagnostics, What-If, Audit, Customer Ops, plus `/health` as a 9th route).

- Operations, Map, Agents, Predictive, Diagnostics, What-If, Audit, Customer Ops
- Live updates via WebSocket
- HITL approval gate: NAPI executions paused until operator clicks
- Audit chain verifier
- Wiki browser embedded in Diagnostics
- Talks to ingest/twin/napi/agents only. No path to sim fault-injection endpoints.

### 7. Sim Console (port 3001)

Lab manager / demo runner's UI. React + Vite. Five tabs.

- Topology (ground-truth graph with active-fault overlay, click-to-inject)
- Fault Injection (catalogue picker, preview, active-faults table, scenario chain)
- Telemetry (live syslog / SNMP / gNMI tail before ingest)
- BSS (read-only customers, services, tickets)
- Reset (clear faults, reset state, regenerate topology, replay scenario)
- Talks **only** to the simulator (port 8001). Visually distinct (amber accent) so demo recordings cannot be confused with the operator side.
- See [08-design_plan.md](08-design_plan.md) for full spec.

---

## Data flow — a Situation lifecycle

```
1. Fault injected at Simulator
2. Simulator emits telemetry stream (syslog, SNMP, gNMI)
3. Ingest normalizes and dedups
4. Ingest correlates into a Situation, promotes by primacy
5. Twin updates KG oper_status to reflect new device state
6. Agents observe PROMOTED Situation
7. Troubleshooting Agent runs:
   a. Prefetch from Twin (topology, impact, site context)
   b. Retrieve from Wiki (similar past cases)
   c. LLM reasoning with tool loop
   d. Diagnosis with confidence
8. Customer Ops Agent observes SERVICE_IMPACTED, queues notifications
9. Network Planning Agent (optional) runs what-if for alternate strategies
10. Agents propose plan → SHACL safety gate validates
11. NAPI renders plan into vendor commands
12. UI shows command preview to operator
13. Operator clicks approve (HITL)
14. NAPI snapshots current config, pushes commands to sim
15. Sim grader validates command grammar + intent, applies state change
16. Twin oper_status updates from new telemetry
17. NAPI confirmation poll: did twin reconverge?
18. Customer Ops Agent dispatches notifications
19. Situation transitions to CLOSED
20. If all promotion gates pass → Wiki Maintainer Agent writes case
21. Audit chain records every step
```

---

## Data stores

| Store | Role |
|---|---|
| **Postgres** | Telemetry partitions, customers, services, sit history, vectors via pgvector |
| **Neo4j** | Topology, services, customers, live state |
| **SQLite** | Audit log (hash-chained, single-writer) |
| **pgvector** | Embeddings of wiki pages for retrieval |
| **Filesystem** | Wiki markdown files (git-versioned), config snapshots |

---

## External dependencies

- **GPT-OSS-120b** via LiteLLM proxy (only LLM, all reasoning)
- **T-VEC** embedding model (HuggingFace, local CPU inference, telecom-tuned)

---

## Inter-process communication

- **HTTP REST** for synchronous request/response (queries, commands, intents)
- **WebSockets** for live event streams (telemetry, situations, agent runs)
- No gRPC, no message broker, no event bus middleware

---

## Process startup

`start.py` orchestrates all seven processes. Opens terminal windows for visibility during development. Each process exposes `/health` for readiness checks. Startup order:

1. Simulator (must be up first — generates topology)
2. Twin (loads topology from sim)
3. Ingest (subscribes to sim telemetry)
4. NAPI (initializes vendor templates)
5. Agents (subscribes to ingest situations + twin events)
6. Sim Console (depends only on Simulator)
7. Operator Console

---

## Observability

- **Prometheus client** in each process exposes `/metrics`
- **Loguru** structured JSON logs written to `logs/{process}.log`
- **No** OpenTelemetry, **no** Grafana, **no** Jaeger
- UI Health tab displays summarised Prometheus metrics

---

## Key design principles

1. **Zero-cheat enforcement** — agents never see the fault label or ground truth from sim
2. **HITL non-bypassable** — every NAPI execution requires operator approval
3. **Defense-in-depth safety** — SHACL gate + plan validator + twin re-check before execution
4. **Wiki as hint, never authority** — retrieved cases inform reasoning, never replace it
5. **Pluggable adapters** — sim today, real Netmiko/Splunk swap later without rewriting
6. **Auditable everything** — append-only hash-chain over every decision and action
7. **Realism over infra-grade** — NetoAI-shaped content, not Kubernetes-grade infrastructure
