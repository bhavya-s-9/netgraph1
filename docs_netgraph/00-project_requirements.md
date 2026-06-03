# Project Requirements

Functional and non-functional requirements. These are the contractual commitments. Anything outside this scope is deferred.

---

## Functional requirements

### F1. Network simulation

- F1.1 — Generate fleet topology reproducibly from a seed; target ~2840 devices in the 2500–3000 window (per [ADR-0017](adr/0017-fleet-size-rebalance.md); branding rounds to "~3000 devices")
- F1.2 — Six vendor models: Cisco IOS-XE, Cisco IOS-XR, Nokia SR-OS, Juniper Junos, Huawei VRP, Ericsson
- F1.3 — Multi-tier topology: backbone, metro, 5G core, SD-WAN edge, security
- F1.4 — Emit telemetry continuously via syslog, SNMP, gNMI
- F1.5 — Inject any of ~50 fault types into any device via REST API
- F1.6 — Simulated BSS/CRM with customers, services, SLA tiers, contact methods
- F1.7 — Per-device running config retrievable for backup/restore flow
- F1.8 — Counter baseline drift so predictive agents have signal absent faults
- F1.9 — Zero-cheat — fault labels never exposed via any northbound API

### F2. Telemetry ingest

- F2.1 — Parse syslog formats from all six vendors
- F2.2 — Parse SNMP traps and gNMI structured updates
- F2.3 — Emit normalized TMF-642 alarm format
- F2.4 — Dedup window per `(device, alarm_type, interface)`
- F2.5 — Correlate alarms by primacy table — promote root symptom
- F2.6 — Situation lifecycle: NEW → ENRICHING → PROMOTED → CLOSED
- F2.7 — Flap detection on rapidly toggling state
- F2.8 — Publish Situations via WebSocket and HTTP

### F3. Digital Twin

- F3.1 — Neo4j knowledge graph of devices, links, services, customers
- F3.2 — TMF-639 Resource Inventory read endpoints
- F3.3 — TMF-638 Service Inventory read endpoints
- F3.4 — TMF-629 Customer Inventory read endpoints
- F3.5 — Topology queries: neighbours, blast radius, alternate paths, impact
- F3.6 — Live oper_status sync from ingest pipeline
- F3.7 — Per-site enrichment: weather, coverage class
- F3.8 — Historian: counter history per device
- F3.9 — What-if engine: deterministic subgraph mutation + impact recompute
- F3.10 — LLM narration of what-if outcomes (not in simulation core)
- F3.11 — Capacity forecasting via trend extrapolation

### F4. NAPI (Write path)

- F4.1 — Intent catalogue covering NetoAI's documented action scope
- F4.2 — Vendor CLI templates per vendor per intent
- F4.3 — Render intent + device → real vendor commands
- F4.4 — Driver abstraction: sim_driver, stubs for netmiko/ncclient/gnmi swap
- F4.5 — Config snapshot before write
- F4.6 — Rollback restoration on failure or operator command
- F4.7 — TMF-640 Service Activation endpoints
- F4.8 — Confirmation polling against twin after write
- F4.9 — Every NAPI action logged to audit chain

### F5. Agents

- F5.1 — Troubleshooting Agent: RCA from alarm to plan with confidence
- F5.2 — Alarm Prediction Agent: forecast critical alarms from slope detection
- F5.3 — Capacity Management Agent: predict capacity breaches
- F5.4 — Config Management Agent: detect drift, propose rollback
- F5.5 — Customer Ops Agent: resolve impact, generate notifications, calc SLA credit
- F5.6 — Network Planning Agent: what-if scenarios, rollout recommendations
- F5.7 — Wiki Maintainer Agent: write cases on successful closures
- F5.8 — All agents use GPT-OSS-120b via LiteLLM
- F5.9 — Tool-using loop with deterministic post-processing on key outputs
- F5.10 — SHACL safety constraints applied before any NAPI call
- F5.11 — Wiki retrieval injected as prompt context

### F6. UIs

Two separate React + Vite apps. Different audiences, different ports, different scopes.

**F6a. Operator Console (port 3030)** — NOC operator's read/approve surface

- F6.1 — Operations tab: live Situations feed
- F6.2 — Map tab: topology visualisation with health colours
- F6.3 — Agents tab: per-agent status + run history
- F6.4 — Predictive tab: alarm predictions + capacity forecast
- F6.5 — Diagnostics tab: per-Situation drilldown with evidence chain
- F6.6 — What-If tab: structured + conversational scenarios
- F6.7 — Audit tab: searchable history with chain verifier
- F6.8 — Customer Ops tab: notifications, SLA breaches, credits
- F6.9 — HITL approval gate before any NAPI execution
- F6.10 — Wiki browser linked from Diagnostics tab
- F6.11 — Live updates via WebSocket

**F6b. Sim Console (port 3001)** — lab manager / demo runner's inject + inspect surface

- F6.12 — Topology tab: ground-truth graph from sim, click device → "Inject fault here"
- F6.13 — Fault Injection tab: catalogue picker, applicability-filtered targets, preview, active-faults table, scenario chain runner
- F6.14 — Telemetry tab: live tails of syslog, SNMP, gNMI before ingest
- F6.15 — BSS tab: read-only customers, services, tickets
- F6.16 — Reset tab: clear faults, sim reset, regenerate topology, replay scenario
- F6.17 — Sim Console talks only to sim (port 8001); operator backends reject its origin via CORS
- F6.18 — Operator Console talks only to ingest/twin/napi/agents; sim rejects its origin via CORS
- F6.19 — Sim Console visually distinct from Operator Console (amber accent + "SIM" watermark) so demo recordings cannot be confused

### F7. Wiki and case-based learning

- F7.1 — Markdown wiki structure: nodes, situations, patterns, faults, vendors, customers, runbooks
- F7.2 — LLM maintainer agent updates wiki on closures meeting promotion gates
- F7.3 — Promotion gates: confidence HIGH + verdict in {MATCH, HUMAN_APPROVED} + commands VALID + twin reconverged + zero rollbacks + zero safety overrides. HUMAN_APPROVED path applies when operator explicitly approved despite verdict mismatch — see [05-verdict_oracle.md](05-verdict_oracle.md) and [07-wiki_spec.md](07-wiki_spec.md).
- F7.4 — Three-tier confidence: provisional → verified → golden
- F7.5 — pgvector embeddings of wiki pages using T-VEC
- F7.6 — Retrieval tool returns top-K wiki pages by symptom similarity
- F7.7 — Weekly lint pass: contradictions, orphans, stale pages
- F7.8 — Wiki versioned via git — every promotion is a commit
- F7.9 — Wiki is hint only; full diagnosis cycle still runs

### F8. Audit

- F8.1 — Hash-chained append-only audit log in SQLite
- F8.2 — Verifier endpoint walks chain, reports first broken link
- F8.3 — Per-Situation drilldown of all events
- F8.4 — Audit retains: decisions, tool calls, LLM prompts/responses, NAPI commands, approval clicks

---

## Non-functional requirements

### NF1. Performance

- NF1.1 — Sim baseline ~1000 events/sec across the fleet; supports **up to 10K events/sec peak** during fault cascades. See [01-simulation_logic.md](01-simulation_logic.md).
- NF1.2 — Ingest pipeline processes events within 1 second median latency
- NF1.3 — Twin oper_status update within 5 seconds of fault injection
- NF1.4 — Troubleshooting Agent produces diagnosis within **180 seconds** of Situation promotion (per [06-agent_orchestration.md](06-agent_orchestration.md) — LLM tool-loop budget)
- NF1.5 — UI live updates appear within 2 seconds of backend event
- NF1.6 — pgvector retrieval returns top-K within 200ms for wiki of up to 5000 pages

### NF2. Resource budget

- NF2.1 — Total RAM consumption fits within 8 GB headroom on a typical developer laptop
- NF2.2 — No single process exceeds 1.5 GB resident memory
- NF2.3 — Postgres + Neo4j combined under 600 MB resident
- NF2.4 — All five backend processes total under 2 GB resident (Vite dev servers excluded; each adds ~150 MB)
- NF2.5 — Disk: under 5 GB total for sim data, audit, wiki, snapshots

### NF3. Reliability

- NF3.1 — Each process can restart independently without corrupting persistent state
- NF3.2 — All write APIs idempotent via `Idempotency-Key` header
- NF3.3 — Audit chain survives process crash mid-write
- NF3.4 — Sim state recoverable from Postgres on restart
- NF3.5 — Wiki survives crash (git commits are atomic)

### NF4. Observability

- NF4.1 — Every process exposes Prometheus `/metrics` endpoint
- NF4.2 — Structured JSON logs to `logs/{process}.log` via loguru
- NF4.3 — Per-Situation tracing: situation_id propagated through all events
- NF4.4 — UI Health tab summarises core metrics
- NF4.5 — Critical errors raise visible alerts in operator UI

### NF5. Auditability

- NF5.1 — Every operator action recorded with timestamp + identity
- NF5.2 — Every LLM call recorded with prompt + response + token counts
- NF5.3 — Every NAPI command recorded with vendor, device, command set, result
- NF5.4 — Hash chain provides tamper evidence
- NF5.5 — Audit log retained indefinitely; no automatic purge

### NF6. Realism

- NF6.1 — Syslog templates match real vendor formats (regex-validated against documented examples)
- NF6.2 — SNMP trap OIDs match real MIB definitions
- NF6.3 — 3GPP 5G core functions match TS 23.501 §4.2 nomenclature
- NF6.4 — OpenConfig gNMI paths match published YANG models
- NF6.5 — TMF API responses validate against published OpenAPI schemas
- NF6.6 — No fabricated data — every realistic-looking field traces to a real reference

### NF7. Safety

- NF7.1 — Every NAPI execution requires explicit operator approval (HITL)
- NF7.2 — SHACL constraints validated before plan presented for approval
- NF7.3 — Plan validation re-checked at execution time (defense-in-depth)
- NF7.4 — Confidence == LOW automatically routes to escalation, no execution
- NF7.5 — Reversal plan generated for every action where reversal is possible
- NF7.6 — Non-rollbackable actions flagged explicitly in UI

### NF8. Maintainability

- NF8.1 — Type hints required throughout codebase, mypy strict
- NF8.2 — Tests adjacent to code; per-module test coverage above 70%
- NF8.3 — Pre-commit hooks enforce lint + type check + fast tests
- NF8.4 — ADRs recorded under `docs/adr/` for non-obvious choices
- NF8.5 — Public API contracts documented in `api_reference.md`
- NF8.6 — Inter-process schemas versioned

### NF9. Extensibility

- NF9.1 — New vendor: add YAML template + syslog regex, no code change to NAPI core
- NF9.2 — New fault type: add to catalogue, no change to ingest pipeline
- NF9.3 — New agent: implement Agent interface + register, no change to event bus
- NF9.4 — Real device driver: implement Driver interface, no change to NAPI core
- NF9.5 — New TMF API: add endpoint module, no change to other Twin endpoints

### NF10. Security

- NF10.1 — Secrets via `.env`, never in version control
- NF10.2 — Process-to-process header-based shared key
- NF10.3 — UI authentication via simple local credential (production replacement: OIDC, deferred)
- NF10.4 — Audit log access read-only for operators
- NF10.5 — Customer PII synthesised — no real names in sim data

---

## Out of scope

### Explicit non-requirements

- NR1 — Real device CLI execution
- NR2 — Multi-tenancy
- NR3 — OIDC, mTLS, Vault, K8s, GitOps
- NR4 — HA, multi-region, disaster recovery
- NR5 — Voice agent, multilingual UI
- NR6 — 4G domain (LTE / eNB / MME / SGW / PGW / HSS)
- NR7 — Competitor Analysis Agent (out of telco-ops scope)
- NR8 — TSLAM-4B local inference
- NR9 — ARCEP / GDPR compliance instrumentation
- NR10 — OpenTelemetry, Grafana
- NR11 — gRPC inter-service bus
- NR12 — Auto-execution without operator approval

---

## Acceptance criteria

The project is considered "v1 complete" when:

1. All functional requirements F1–F8 implemented and tested
2. All non-functional requirements NF1–NF10 verifiable through metrics, logs, or tests
3. End-to-end smoke test passes: inject fiber-cut → Situation → diagnosis → plan → approval → execution → twin convergence → wiki promotion → audit verification
4. Operator can walk through all eight UI tabs without errors
5. Wiki contains at least 10 promoted cases from synthetic test runs
6. Documentation under `docs/` is complete and current
