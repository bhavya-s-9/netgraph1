# NetGraph — Master Implementation Plan

End-to-end build, broken into nine iterations matching `docs_netgraph/00-implementation_plan.md` but with concrete subtasks and file paths. Each subtask is small enough to land independently. Living document — refined as work proceeds.

Legend: ☐ pending · ◐ in progress · ☑ done

---

## Iteration 0 — Project Scaffold

Foundation only. Goal: `python start.py` brings up six FastAPI shells; each `/health` returns 200; `pytest`, `ruff`, `mypy --strict` clean on empty scaffold.

### 0.1 Top-level project files
- ☑ `README.md`
- ☑ `pyproject.toml` (deps + ruff + mypy + pytest config)
- ☑ `.python-version`
- ☑ `.env.example`
- ☑ `.gitignore`
- ☑ `.pre-commit-config.yaml`
- ☐ `LICENSE` (MIT — match dependency expectations)

### 0.2 `src/` package skeleton
- ☐ `src/__init__.py`
- ☐ `src/common/` — `__init__.py`, `config.py`, `logging.py`, `metrics.py`, `errors.py`, `http_client.py`, `idempotency.py`, `tmf_models.py`, `auth.py`
- ☐ `src/sim/` — `__init__.py`, `main.py`
- ☐ `src/ingest/` — `__init__.py`, `main.py`
- ☐ `src/twin/` — `__init__.py`, `main.py`
- ☐ `src/napi/` — `__init__.py`, `main.py`
- ☐ `src/agents/` — `__init__.py`, `main.py`
- ☐ `src/verdict_oracle/` — `__init__.py`, `main.py` (port 8006, optional)

### 0.3 FastAPI shells (one per process)
Each has `/health`, `/ready`, `/metrics`, X-Inter-Service-Key middleware, tenant middleware (no-op in single-tenant mode), structured loguru, Prometheus exporter, graceful shutdown.

### 0.4 `start.py` orchestrator
- ☐ Reads `.env`, sequences process start (Postgres + Neo4j check → sim → twin → ingest → napi → agents → verdict-oracle → ui)
- ☐ Port-kill guard (allowed names only)
- ☐ Per-process readiness probe with timeouts
- ☐ Cross-platform terminal spawn (Windows ConsoleNew + macOS osascript + linux gnome-terminal/tmux fallback)
- ☐ SIGINT → graceful shutdown broadcast

### 0.5 Migrations scaffold
- ☐ `migrations/postgres/alembic.ini`
- ☐ `migrations/postgres/env.py`
- ☐ `migrations/postgres/versions/001_initial.py` (tenants, users)
- ☐ `migrations/neo4j/apply.py`
- ☐ `migrations/neo4j/001_constraints.cypher`

### 0.6 Audit DB bootstrap
- ☐ `src/agents/audit/schema.sql`
- ☐ `src/agents/audit/chain.py` (writer skeleton)
- ☐ `src/agents/audit/verifier.py` (skeleton)
- ☐ Bootstrap on first agents-process start

### 0.7 LiteLLM configuration
- ☐ `config/litellm.yaml`
- ☐ `src/agents/llm/client.py` (LiteLLM wrapper stub)

### 0.8 Tests scaffold
- ☐ `tests/conftest.py`
- ☐ `tests/sim/__init__.py`, `tests/ingest/__init__.py`, `tests/twin/__init__.py`, `tests/napi/__init__.py`, `tests/agents/__init__.py`
- ☐ `tests/test_smoke.py` — `pytest` runs clean

### 0.9 ADRs
- ☐ `docs_netgraph/adr/0000-template.md`
- ☐ Existing ADRs already present (0011-0015)

### 0.10 Scripts
- ☐ `scripts/apply_migrations.py`
- ☐ `scripts/load_twin.py` (stub)
- ☐ `scripts/regenerate_topology.py` (stub)
- ☐ `scripts/verify_audit.py`
- ☐ `scripts/seed_wiki.py` (stub)
- ☐ `scripts/ingest_rag_docs.py` (stub)

### 0.11 UI scaffold
- ☐ `ui/package.json`, `ui/tsconfig.json`, `ui/vite.config.ts`, `ui/index.html`
- ☐ `ui/src/main.tsx`, `ui/src/App.tsx`, `ui/src/routes/` (8 placeholder pages)
- ☐ `ui/src/lib/api.ts`, `ui/src/lib/ws.ts`, `ui/src/lib/types.ts`
- ☐ `ui/src/styles/theme.css` (Tailwind + design tokens from `08-design_plan.md`)
- ☐ `tailwind.config.ts`, `postcss.config.cjs`

### 0.12 Data and runtime dirs
- ☐ `data/.gitkeep`, `logs/.gitkeep`, `data/snapshots/.gitkeep`

### Exit gate
- ☐ `python start.py` boots all six (+oracle) processes
- ☐ All `/health` return 200
- ☐ `pytest` clean (zero tests, no errors)
- ☐ `ruff check .` clean
- ☐ `mypy --strict src` clean
- ☐ `python scripts/apply_migrations.py` succeeds against running Postgres + Neo4j

---

## Iteration 1 — Simulator Foundation

Generate 3000-device topology, stream baseline telemetry, persist to Postgres + Neo4j.

### 1.1 PRNG seed tree (`01-topology_algorithms.md`)
- ☐ `src/sim/topology/prng.py` — blake2b-derived per-label streams
- ☐ Reserved labels enumerated; test for reproducibility

### 1.2 Sites
- ☐ `src/sim/topology/cities.py` — full 50-site catalogue from `01-sites_full_list.md`
- ☐ `src/sim/topology/koppen.py` — Köppen lookup
- ☐ Timezone derivation via `tzfpy`
- ☐ `SITES_HASH` constant test

### 1.3 Role taxonomy and policy
- ☐ `src/sim/topology/roles.py` — role enum, role policy per tier (`01-topology_algorithms.md`)
- ☐ Vendor weighting per role

### 1.4 Topology builder
- ☐ `src/sim/topology/builder.py` — sites → devices → links pipeline
- ☐ Backbone partial mesh (K=3 + cross-region + random fill)
- ☐ Metro hub-spoke
- ☐ 5G core service mesh
- ☐ Leaf-spine DC fabric
- ☐ Optical ring
- ☐ SD-WAN edges

### 1.5 IP / BGP / IGP allocation
- ☐ `src/sim/topology/ip_plan.py` — loopback v4/v6, transit /30, customer /29-/27, management 172.16/12
- ☐ `src/sim/topology/bgp_plan.py` — AS allocation hash-stable
- ☐ `src/sim/topology/igp_plan.py` — ISIS metric defaults + ±10% jitter

### 1.6 Vendor models
- ☐ `src/sim/vendors/schema.py` — abstract VendorModel
- ☐ Per-vendor: `cisco_iosxe.py`, `cisco_iosxr.py`, `nokia_sros.py`, `juniper_junos.py`, `huawei_vrp.py`, `ericsson.py` (OS versions, syslog header, command grammar reference)

### 1.7 Device registry + state
- ☐ `src/sim/device_registry.py` — `Device` dataclass with name-mangled `__active_fault`
- ☐ Interfaces, counters, routing state (BGP/OSPF/ISIS neighbours), running config snapshot

### 1.8 BSS generator (`01-bss_generator.md`)
- ☐ `src/sim/bss/generator.py` — synthetic customer names, region/language/SLA distributions, NPS, contract €
- ☐ `src/sim/bss/services.py` — service type allocation, bandwidth, SLA targets
- ☐ Suurballe K=2 disjoint paths with lex tie-break (ADR-0012)

### 1.9 Path engine
- ☐ `src/sim/path_engine.py` — Dijkstra + Suurballe over NetworkX

### 1.10 Counter matrix + drift (`01-counter_matrix.md`)
- ☐ `src/sim/templates/metrics/*.yaml` — per-vendor counter declarations
- ☐ `src/sim/telemetry/drift.py` — mean-reverting random walk

### 1.11 Telemetry emitter (`03-transport_contracts.md`)
- ☐ `src/sim/telemetry/syslog_emitter.py` — RFC 5424/3164 + vendor headers
- ☐ `src/sim/telemetry/snmp_emitter.py` — `pysnmp` traps
- ☐ `src/sim/telemetry/gnmi_server.py` — `pygnmi` OpenConfig server
- ☐ `src/sim/telemetry/forwarder.py` — UDP→HTTP shim for syslog+SNMP
- ☐ Per-stream rate metrics

### 1.12 TMF manifest + persistence
- ☐ `src/sim/topology/manifest.py` — TMF-639 serializer
- ☐ Postgres mirror: `devices`, `sites`, `links` (`04-schema_addenda.md`)
- ☐ Neo4j load via batch tx (1000 nodes/tx)

### 1.13 BSS endpoints
- ☐ `/bss/customers`, `/bss/customers/{id}`, `/bss/services/*`, `/bss/notify`, `/bss/tickets/*`, `/bss/sla/breaches`
- ☐ Notification sink (records to DB)

### 1.14 Sim endpoints
- ☐ `/sim/info`, `/sim/topology`, `/sim/topology/{devices,links,sites,device/{hostname}}`
- ☐ `/sim/discover/{hostname}*`
- ☐ `/sim/reset`

### 1.15 Reproducibility tests
- ☐ Same seed → byte-identical topology hash
- ☐ BSS reproducible test

### Exit gate
- ☐ `MATCH (n:Device) RETURN count(n)` returns ≈3000
- ☐ Sim runs steady-state 1 h no errors
- ☐ Telemetry rate ≤ 1000 ev/s at baseline

---

## Iteration 2 — Fault Catalogue

54 faults with cascades, recovery cascades, BFD-aware timing, zero-cheat enforcement.

### 2.1 Catalogue data
- ☐ `data/fault_catalogue.json` generated from `02-fault_catalogue_seed.md` content
- ☐ `scripts/generate_fault_catalogue.py`
- ☐ Schema validation at load (`02-fault_catalogue_spec.md`)
- ☐ Catalogue lint script

### 2.2 Cascade resolver (`02-cascade_resolution.md`)
- ☐ `src/sim/scenarios/resolver.py` — all symbolic selectors
- ☐ BFD detection per device (P, RR, tier-1 PE, 5G internal default on)
- ☐ Hold-timer fallback for non-BFD targets
- ☐ Depth/breadth caps + deterministic sampling

### 2.3 Scenario engine
- ☐ `src/sim/scenarios/engine.py` — inject / clear / state machine
- ☐ Async cascade scheduler with `cascade_drift_ms` metric
- ☐ Duration models: persistent / self_recovering / cascading
- ☐ `POST /sim/faults/inject` + `/clear` + `/active`

### 2.4 Cheat channel
- ☐ `WS /sim/cheat-channel` (operator-only)
- ☐ Audit + process-boundary tests
- ☐ Zero-cheat test parametrized over all 54 fault IDs

### 2.5 Sim grader stub (full impl in iter 5)
- ☐ `POST /sim/remediate` — 422 with reason for now
- ☐ `POST /sim/remediate/dry-run`

### Exit gate
- ☐ Each fault injectable and clearable; recovery cascade fires
- ☐ Zero-cheat test green for all 54 faults

---

## Iteration 3 — Ingest Pipeline

Raw telemetry → TMF-642 → dedup → primacy correlation → Situations.

### 3.1 Normalizers
- ☐ `src/ingest/parsers/syslog/<vendor>.py` (regex per vendor)
- ☐ `src/ingest/parsers/snmp.py` (OID → alarm)
- ☐ `src/ingest/parsers/gnmi.py` (path → alarm)
- ☐ TMF-642 Pydantic model in `src/common/tmf_models.py`

### 3.2 Ingest endpoints
- ☐ `/ingest/syslog`, `/ingest/snmp`, `/ingest/gnmi`, `/ingest/telemetry`
- ☐ Disk outbox for forwarder durability

### 3.3 Dedup
- ☐ `src/ingest/dedup.py` — `(device, alarm_type, interface)` 60s window
- ☐ In-memory + Postgres backstop

### 3.4 Primacy table + correlator
- ☐ `src/ingest/primacy.yaml` (full table from `02-primacy_table.md`)
- ☐ `src/ingest/correlator.py` — cluster rule + strict-max + fiber_cut whitelist
- ☐ Audit `SITUATION_NEW`, `SITUATION_PROMOTED`

### 3.5 Situation state machine
- ☐ `src/ingest/situations.py` — NEW→ENRICHING→PROMOTED→CLOSED
- ☐ Postgres persistence
- ☐ `GET /situations*` + `/situations/{id}` + `WS /situations/stream`

### 3.6 Flap detection
- ☐ 5×UP↔DOWN in 120s threshold; FLAPPING status routing

### 3.7 Historian
- ☐ `src/ingest/historian.py` — counter_history partition writes
- ☐ `GET /historian/{device}/{metric}` + slope

### 3.8 Twin sync emitter
- ☐ On PROMOTED with state-change alarm → POST `/twin/sync` with idempotency

### Exit gate
- ☐ Inject fiber_cut → exactly one Situation, headline `interface_down`
- ☐ Same fault twice in 60s → second deduped
- ☐ 100% of faults produce a Situation within 10 s

---

## Iteration 4 — Twin + Enrichment

Neo4j knowledge graph, TMF read APIs, what-if engine, forecasting.

### 4.1 Schema (`04-data_model.md` + `04-schema_addenda.md`)
- ☐ Cypher constraints + indexes
- ☐ Migration files

### 4.2 Loader + sync
- ☐ `src/twin/loader.py` — bootstrap from sim topology
- ☐ `src/twin/sync.py` — POST `/twin/sync` handler, oper_status + bgp state

### 4.3 Topology queries
- ☐ `/topology/{neighbors,resolve-ip,impact,paths,alternates,site}`
- ☐ Suurballe over Neo4j subgraph

### 4.4 TMF endpoints
- ☐ TMF-639 Resource Inventory
- ☐ TMF-638 Service Inventory
- ☐ TMF-629 Customer Inventory
- ☐ TMF-676 Trouble Ticket

### 4.5 Enrichment
- ☐ Weather + coverage joined per site
- ☐ Anomaly score field maintained

### 4.6 What-if engine
- ☐ `src/twin/what_if/engine.py` — subgraph clone + mutation + recompute
- ☐ `src/twin/what_if/narrator.py` — LLM narration (uses agents tool)
- ☐ `POST /twin/what-if` + `/narrate` + `/scenarios`

### 4.7 Forecasting
- ☐ `src/twin/forecasting/slope.py` — linregress over historian
- ☐ `src/twin/forecasting/capacity.py` — breach prediction
- ☐ `GET /forecast/{capacity,device/{hostname}}`

### 4.8 WebSocket events
- ☐ `WS /twin/events` — `twin.state_changed`

### Exit gate
- ☐ Inject fault → twin oper_status updates within 5 s
- ☐ What-if `set FRA-P-01 oper_status DOWN` → deterministic impact JSON
- ☐ Capacity forecast emits breach prediction on synthetic trend

---

## Iteration 5 — NAPI

Vendor CLI rendering + sim-as-grader + safety + plan lifecycle.

### 5.1 Intent catalogue
- ☐ `src/napi/intent_catalogue.yaml` (20 intents from `05-intent_catalogue.md`)
- ☐ Pydantic loader

### 5.2 Vendor templates (`01-vendor_templates_full.md`)
- ☐ `src/napi/templates/{cisco_iosxe,cisco_iosxr,nokia_sros,juniper_junos,huawei_vrp,ericsson}.yaml`
- ☐ Jinja2 renderer

### 5.3 Drivers
- ☐ `src/napi/drivers/base.py` (abstract)
- ☐ `src/napi/drivers/sim_driver.py` (real path for v1)
- ☐ Stubs: `netmiko_driver.py`, `ncclient_driver.py`, `gnmi_driver.py`

### 5.4 Sim grader (`01-vendor_grammars_full.md`)
- ☐ `src/sim/grader/grammars/<vendor>.yaml`
- ☐ `src/sim/grader/cli_validator.py` — regex pass + context stacks
- ☐ `src/sim/grader/intent_verifier.py` — sequence + capture-consistency checks
- ☐ `POST /sim/remediate` returns VALID / INVALID(reason)

### 5.5 Snapshots
- ☐ `src/napi/snapshots/store.py` — Postgres-backed config blobs
- ☐ Snapshot taken before every execute

### 5.6 Safety engine (`05-safety_constraints.md`)
- ☐ `src/napi/safety/constraints.yaml` (20 intent constraint sets)
- ☐ `src/napi/safety/universal.yaml`
- ☐ `src/napi/safety/functions.py` (`alternate_paths`, `creates_loop`, etc.)
- ☐ `src/napi/safety/evaluator.py`

### 5.7 Plan lifecycle (`05-approval_flow.md`)
- ☐ `plans` Postgres table migration
- ☐ State machine: DRAFT→SAFETY_OK→AWAITING_APPROVAL→APPROVED→EXECUTING→CONFIRMED/ROLLED_BACK/EXPIRED
- ☐ approval_token (bcrypt-hashed, single-use)
- ☐ Plan-expiry sweeper

### 5.8 Endpoints
- ☐ `/napi/{intents,render,execute,dry-run}`
- ☐ `/napi/snapshot/{device}`, `/napi/restore/{snapshot_id}`
- ☐ `/napi/confirm/{action_id}`
- ☐ `/napi/safety/{check,constraints}`
- ☐ `/tmf640/serviceActivationConfiguration/v4/*`

### 5.9 Confirmation poll
- ☐ `src/napi/confirm/twin_poll.py` — postcondition match within SLA → CONFIRMED

### 5.10 Audit hooks
- ☐ Every step writes audit event with prev-hash chain

### Exit gate
- ☐ Intent `interface_reset` on Nokia → correct SR-OS commands → graded VALID
- ☐ Same intent on Cisco → correct IOS-XE commands → graded VALID
- ☐ Malformed command → 422 with structured reason
- ☐ Snapshot+restore round-trips losslessly

---

## Iteration 6 — Agents + Safety + Audit

Seven agents + verdict oracle + audit hash chain.

### 6.1 LLM client
- ☐ `src/agents/llm/client.py` — LiteLLM wrapper, retries, circuit breaker
- ☐ `src/agents/llm/tool_loop.py` — JSON-mode loop with MAX_TOOL_ROUNDS
- ☐ `src/agents/llm/schema.py` — Pydantic output validators

### 6.2 Tool registry
- ☐ `src/agents/tools/{twin,napi,wiki,rag,historian,ingest,audit,bss}.py`
- ☐ Each tool typed Pydantic + circuit-breaker decorated

### 6.3 Event bus + orchestrator
- ☐ `src/agents/orchestrator.py` — in-process asyncio.Queue per topic
- ☐ Per-agent semaphores + global LLM semaphore

### 6.4 Audit chain (full impl)
- ☐ `src/agents/audit/chain.py` — single-writer asyncio.Lock + WAL SQLite
- ☐ `src/agents/audit/verifier.py` — walks chain, finds break
- ☐ `POST /audit/verify` + `/audit/events` + `/audit/situation/{id}`

### 6.5 Scheduler
- ☐ `tick.5min` aligned to wall clock; `tick.weekly` Sundays 02:00 UTC
- ☐ Background jobs (plan expiry, idempotency sweeper, partition manager, audit self-verify)

### 6.6 Agents
- ☐ `src/agents/troubleshooting/` — LangGraph: entry → prefetch → planning → reasoning⇄tool_exec → validation → exit
- ☐ `src/agents/prediction/`
- ☐ `src/agents/capacity/`
- ☐ `src/agents/config_mgmt/`
- ☐ `src/agents/customer_ops/`
- ☐ `src/agents/planning/`

### 6.7 Confidence scoring (`06-confidence_numeric_scoring.md`)
- ☐ `src/agents/troubleshooting/confidence_scoring.py` + `.yaml`
- ☐ Deterministic cap; LLM-emitted confidence min'd with score-based cap

### 6.8 Prompt pack
- ☐ `prompts/{troubleshooting,prediction,capacity,config_mgmt,customer_ops,planning,wiki_maintainer}/v1.{md,_examples.md,_schema.json}`
- ☐ `prompt_version` recorded in `llm_traces`

### 6.9 Verdict Oracle (`05-verdict_oracle.md` + ADR-0013)
- ☐ `src/verdict_oracle/main.py` — port 8006
- ☐ Canonicalisation (`05-verdict_field_tolerance.md`)
- ☐ Failure-mode: tickets buffered, promotion stalls

### 6.10 Approval endpoints
- ☐ `/approval/pending`, `/approval/{plan_id}/{approve,deny}`
- ☐ `/reasoning/diagnoses/{situation_id}`, `/reasoning/pipeline`, `WS /reasoning/stream`

### Exit gate
- ☐ Fiber-cut Situation → Troubleshooting diagnosis with HIGH confidence
- ☐ Alarm Prediction fires on synthetic memory leak
- ☐ Safety rejects invalid plan with reason
- ☐ Audit chain verifier OK after 1000 events

---

## Iteration 7 — Wiki + Retrieval

LLM-maintained markdown wiki, pgvector retrieval, strict promotion gates.

### 7.1 Wiki repo bootstrap
- ☐ `wiki-repo/` bare init; `wiki/` submodule
- ☐ Seed content from `07-wiki_spec.md`
- ☐ `scripts/seed_wiki.py`

### 7.2 Seed runbooks (`07-wiki_seed_runbooks.md`)
- ☐ 10 markdown runbooks under `wiki/default/runbooks/`

### 7.3 Promotion gate + maintainer
- ☐ `src/agents/wiki_maintainer/promotion.py`
- ☐ `src/agents/wiki_maintainer/agent.py` — LangGraph + git ops via gitpython
- ☐ Pattern matching (cosine ≥ 0.85) + reconfirmation count + tier transitions
- ☐ Auto-pages: situation, pattern, node, index, log

### 7.4 Embeddings
- ☐ `src/common/embeddings.py` — T-VEC loader + fallback to `all-mpnet-base-v2`
- ☐ `wiki_embeddings` Postgres table + pgvector ivfflat

### 7.5 Retrieval
- ☐ `POST /wiki/retrieve` with filters
- ☐ `POST /wiki/rag/retrieve` (RAG corpus)

### 7.6 Lint pass
- ☐ `src/agents/wiki_maintainer/lint.py` — 8 rules
- ☐ `tick.weekly` trigger
- ☐ `meta/failures-log.md` append

### 7.7 RAG corpus (`07-rag_corpus.md` + `07-rag_seed_corpus.md`)
- ☐ `data/rag_sources/{runbooks,rfc_summaries,vendor_docs,sops,cve_advisories}/`
- ☐ `scripts/ingest_rag_docs.py` — chunk + embed + upsert
- ☐ `scripts/audit_rag_licenses.py`

### 7.8 Operator override
- ☐ `POST /reasoning/situations/{id}/human-approve`
- ☐ `POST /wiki/patterns/{slug}/promote-golden`

### Exit gate
- ☐ Resolve same fault 3× → pattern auto-promotes to `verified`
- ☐ New similar fault → top-K retrieval includes the pattern
- ☐ Diagnosis confidence rises after wiki injection
- ☐ Injected contradiction → lint flags it

---

## Iteration 8 — Operator UI

React + Vite + Tailwind. Eight tabs. Dark theme. WebSocket-driven live updates.

### 8.1 Scaffold (most done in iter 0)
- ☐ Install deps: react, react-router, tanstack-query, zustand, cytoscape, recharts, lucide-react, tailwindcss, shadcn-ui primitives, @axe-core/react
- ☐ Theme tokens from `08-design_plan.md`

### 8.2 Shell
- ☐ `HealthStrip`, `Sidebar`, `ApprovalBanner`

### 8.3 Hooks + API + WS clients (`10-ui_component_contracts.md`)
- ☐ Hooks: `useAuth`, `useSituations`, `useTopology`, `useAgents`, `usePredictions`, `useDiagnosis`, `useApprovalToken`, `useAudit`, `useNotifications`, `useWiki`, `useHealth`, `useWebSocket`
- ☐ `lib/api.ts` REST clients per backend
- ☐ `lib/ws.ts` reconnecting multiplex

### 8.4 Tabs
- ☐ Operations (situations table, filters, inject-fault dialog)
- ☐ Map (Cytoscape + Klay + overlays + detail panels)
- ☐ Agents (status grid + detail panel + metrics chart)
- ☐ Predictive (alarm predictions + capacity forecasts)
- ☐ Diagnostics (per-Situation drilldown — most complex)
- ☐ What-If (structured builder + chat)
- ☐ Audit (table + filters + chain verifier)
- ☐ Customer Ops (notifications + breaches + credits)
- ☐ Health (process grid + metrics)
- ☐ Wiki browser (markdown reader inside Diagnostics)

### 8.5 Auth + login
- ☐ Login screen
- ☐ Cookie session + role-aware nav (`ADR-0015`)

### 8.6 Tests
- ☐ Vitest hooks + components
- ☐ Playwright smoke for golden path (deferred E2E)

### Exit gate
- ☐ Inject fault → operator sees Situation appear within 5 s
- ☐ Approve → NAPI executes → operator sees result within seconds
- ☐ Deny → Situation escalates
- ☐ Audit chain verifier in UI confirms integrity

---

## Cross-cutting concerns (apply throughout)

| Concern | Where addressed |
|---|---|
| Tenant propagation | All HTTP middleware, every table, Neo4j props (`04-tenant_propagation.md`) |
| Idempotency | All write endpoints; `idempotency_cache` (Iter 0 schema; full use Iter 3+) |
| Zero-cheat | Sim only (`01-simulation_logic.md`); enforced via tests every iter |
| Observability | Loguru JSON + Prometheus per process (Iter 0 wired) |
| ADRs | New non-obvious choice → numbered ADR under `docs_netgraph/adr/` |
| Changelog | `docs_netgraph/00-changelog.md` updated at iteration close |
| CI hooks | pre-commit on every commit; GH Actions when 2nd dev joins |

---

## Order of operations across iterations

```
Iter 0  scaffold        ┐
Iter 1  sim             ├──→ standalone runnable (telemetry but no consumer)
Iter 2  fault catalogue ┘
Iter 3  ingest          ──→ situations emerge
Iter 4  twin            ──→ topology queries + what-if usable
Iter 5  napi            ──→ commands executable end-to-end through sim
Iter 6  agents          ──→ closed-loop reasoning + approval
Iter 7  wiki + RAG      ──→ learning loop closes
Iter 8  UI              ──→ operator-usable product
```

Earlier iterations stay shippable on their own — Iter 1 alone is "telemetry simulator", Iter 3 is "AIOps without remediation", Iter 5 is "auto-pilot off; manual remediation surface", Iter 6 is "AI-assisted ops without case learning".

---

## Daily progress tracking

This file is the canonical plan. As iterations land, mark ☑ and add ADRs when a decision deviates from the docs. New sub-tasks discovered during work get appended to the relevant iteration section.
