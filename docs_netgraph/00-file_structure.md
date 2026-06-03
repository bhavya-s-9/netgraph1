# File Structure

Directory layout and what each folder does.

---

## Top level

```
project-root/
├── README.md
├── pyproject.toml          # Python package config + dependencies
├── poetry.lock             # Or uv.lock — pinned dependency versions
├── .python-version         # Python version pin (3.11+)
├── .env.example            # Documents required environment variables
├── .gitignore
├── .pre-commit-config.yaml # ruff + mypy + pytest hooks
├── start.py                # Orchestrator that launches all seven processes (5 backends + 2 UIs)
├── docs/                   # Architecture and design documents
├── src/                    # All Python source code
├── ui/                     # React frontend
├── tests/                  # All tests (unit, integration, e2e)
├── migrations/             # DB migration scripts (alembic + neo4j)
├── data/                   # Generated topology, audit DB, wiki
├── wiki/                   # Markdown knowledge base (LLM-maintained)
├── prompts/                # GPT-OSS-120b prompts per agent
├── logs/                   # Runtime logs from each process
├── scripts/                # One-off operational scripts
└── .github/
    └── workflows/          # GitHub Actions when dev #2 joins
```

---

## src/ — Python source

Five service packages plus a shared `common/` — one per backend process. The two UIs live under `ui/` (see below), not `src/`.

```
src/
├── sim/                    # Process 1 — Simulator
│   ├── __init__.py
│   ├── main.py             # FastAPI app + /sim/* endpoints
│   ├── topology/
│   │   ├── builder.py      # Generates the 3000-device topology from seed
│   │   ├── roles.py        # Device role taxonomy
│   │   ├── cities.py       # Geographic site data
│   │   ├── ip_plan.py      # IPv4/IPv6 allocation
│   │   └── manifest.py     # TMF-639 manifest serializer
│   ├── vendors/
│   │   ├── schema.py       # Vendor model interface
│   │   ├── cisco_iosxe.py
│   │   ├── cisco_iosxr.py
│   │   ├── nokia_sros.py
│   │   ├── juniper_junos.py
│   │   ├── huawei_vrp.py
│   │   └── ericsson.py
│   ├── device_registry.py  # In-memory device state, name-mangled private state
│   ├── telemetry_emitter.py # Syslog + SNMP + gNMI generation
│   ├── scenario_engine.py  # Fault injection control plane (zero-cheat enforced)
│   ├── fault_catalogue.py  # ~50 fault definitions
│   ├── path_engine.py      # Dijkstra over ISIS/OSPF metrics
│   ├── grader/
│   │   ├── cli_validator.py    # Per-vendor grammar checks
│   │   ├── intent_verifier.py  # Command set → intent mapping
│   │   └── templates/          # Per-vendor command grammar (YAML)
│   ├── bss/
│   │   ├── customers.py        # Customer endpoints (TMF-629)
│   │   ├── services.py         # Service endpoints (TMF-638)
│   │   ├── tickets.py          # Trouble ticket (TMF-676)
│   │   ├── notifications.py    # Notification sink
│   │   └── sla.py              # SLA tracking
│   └── gnmi_server.py      # OpenConfig gNMI server
│
├── ingest/                 # Process 2 — Ingest pipeline
│   ├── __init__.py
│   ├── main.py             # FastAPI app + /ingest/* + /situations/* endpoints
│   ├── normalizer.py       # Multi-vendor → TMF-642
│   ├── dedup.py            # 60-second window
│   ├── correlator.py       # Primacy table + Situation grouping
│   ├── situations.py       # State machine + persistence
│   ├── primacy.py          # The 14-level primacy table
│   ├── historian.py        # Counter history persistence
│   └── adapters/
│       ├── sim_adapter.py      # Subscribes to sim telemetry
│       └── splunk_adapter.py   # Stub for future Splunk integration
│
├── twin/                   # Process 3 — Digital Twin
│   ├── __init__.py
│   ├── main.py             # FastAPI app + /twin/* + TMF-639/638/629 endpoints
│   ├── loader.py           # Initial topology load from sim into Neo4j
│   ├── sync.py             # Live oper_status updates
│   ├── topology.py         # Graph queries (neighbours, impact, paths)
│   ├── enrichment.py       # Weather + coverage joins
│   ├── what_if/
│   │   ├── engine.py           # Deterministic mutation + recompute
│   │   ├── mutator.py          # Subgraph operations
│   │   └── narrator.py         # LLM narration of outcomes
│   ├── forecasting/
│   │   ├── slope.py            # Trend extrapolation
│   │   └── capacity.py         # Capacity breach prediction
│   └── tmf/
│       ├── tmf638.py           # Service Inventory
│       ├── tmf639.py           # Resource Inventory
│       ├── tmf629.py           # Customer Inventory
│       └── tmf676.py           # Trouble Ticket
│
├── napi/                   # Process 4 — Network Action API
│   ├── __init__.py
│   ├── main.py             # FastAPI app + /napi/* + TMF-640 endpoints
│   ├── renderer.py         # Intent + device → vendor commands
│   ├── intent_catalogue.py # ~20 intents
│   ├── drivers/
│   │   ├── base.py             # AbstractDeviceDriver interface
│   │   ├── sim_driver.py       # Posts to sim grader
│   │   ├── netmiko_driver.py   # Stub for real SSH/CLI
│   │   ├── ncclient_driver.py  # Stub for real NETCONF
│   │   └── gnmi_driver.py      # Stub for real gNMI
│   ├── templates/
│   │   ├── cisco_iosxe.yaml
│   │   ├── cisco_iosxr.yaml
│   │   ├── nokia_sros.yaml
│   │   ├── juniper_junos.yaml
│   │   ├── huawei_vrp.yaml
│   │   └── ericsson.yaml
│   ├── snapshots/
│   │   └── store.py            # Config backup/restore
│   ├── confirm/
│   │   └── twin_poll.py        # Confirmation polling
│   ├── safety/
│   │   ├── gates.py            # Pre-execution validation
│   │   ├── shacl_engine.py     # YAML constraint evaluation
│   │   └── constraints.yaml    # The safety constraint set
│   └── tmf640.py           # Service Activation API
│
├── agents/                 # Process 5 — Agents + reasoning + audit
│   ├── __init__.py
│   ├── main.py             # FastAPI app + /agents/* endpoints
│   ├── orchestrator.py     # Event bus + agent dispatch
│   ├── llm/
│   │   ├── client.py           # LiteLLM wrapper, GPT-OSS-120b
│   │   ├── tool_loop.py        # JSON-based tool invocation
│   │   └── schema.py           # Output validation schemas
│   ├── tools/
│   │   ├── twin_tools.py       # Twin queries exposed as tools
│   │   ├── napi_tools.py       # NAPI calls exposed as tools
│   │   ├── wiki_tools.py       # Wiki retrieval tools
│   │   └── rag_tools.py        # RAG doc retrieval
│   ├── troubleshooting/
│   │   ├── agent.py            # Troubleshooting (RCA) agent
│   │   ├── graph.py            # LangGraph pipeline
│   │   └── nodes/              # Per-step node implementations
│   ├── prediction/
│   │   └── agent.py            # Alarm Prediction agent
│   ├── capacity/
│   │   └── agent.py            # Capacity Management agent
│   ├── config_mgmt/
│   │   └── agent.py            # Config Management agent
│   ├── customer_ops/
│   │   └── agent.py            # Customer Ops agent
│   ├── planning/
│   │   └── agent.py            # Network Planning agent
│   ├── wiki_maintainer/
│   │   ├── agent.py            # Wiki Maintainer agent
│   │   ├── promotion.py        # Promotion gate evaluator
│   │   └── lint.py             # Weekly lint pass
│   └── audit/
│       ├── chain.py            # Hash-chained writer
│       ├── verifier.py         # Chain verification
│       └── events.py           # Event type definitions
│
└── common/                 # Shared utilities across processes
    ├── __init__.py
    ├── config.py           # Pydantic settings
    ├── logging.py          # Loguru configuration
    ├── metrics.py          # Prometheus client setup
    ├── http_client.py      # Shared HTTP client with retries
    ├── idempotency.py      # Idempotency-Key handling
    ├── tmf_models.py       # Pydantic models for TMF shapes
    └── errors.py           # Error type definitions
```

---

## ui/ — React frontends

Two independent Vite apps. Sibling folders under `ui/`. A shared package holds anything used by both (canvas renderer, theme tokens, API typings).

```
ui/
├── shared/                       # Shared across both apps
│   ├── package.json
│   ├── tsconfig.json
│   └── src/
│       ├── canvas/               # Topology graph renderer (force-directed + geo)
│       ├── theme/                # Colour tokens, typography, lucide-react setup
│       ├── api/                  # Generated TS types from OpenAPI schemas
│       └── ws/                   # WebSocket client + reconnect logic
│
├── operator/                     # Operator Console — port 3030
│   ├── package.json
│   ├── vite.config.ts            # dev server port 3030
│   ├── tsconfig.json
│   ├── index.html
│   ├── src/
│   │   ├── main.tsx
│   │   ├── App.tsx
│   │   ├── routes/
│   │   │   ├── operations.tsx
│   │   │   ├── map.tsx
│   │   │   ├── agents.tsx
│   │   │   ├── predictive.tsx
│   │   │   ├── diagnostics.tsx
│   │   │   ├── what_if.tsx
│   │   │   ├── audit.tsx
│   │   │   └── customer_ops.tsx
│   │   ├── components/
│   │   │   ├── shell/
│   │   │   │   ├── HealthStrip.tsx
│   │   │   │   ├── Sidebar.tsx
│   │   │   │   └── ApprovalBanner.tsx
│   │   │   ├── situations/
│   │   │   ├── agents/
│   │   │   ├── audit/
│   │   │   └── chat/
│   │   ├── lib/
│   │   │   └── api.ts            # REST clients for ingest/twin/napi/agents ONLY
│   │   ├── hooks/
│   │   │   ├── useSituations.ts
│   │   │   ├── useTopology.ts
│   │   │   ├── useAgents.ts
│   │   │   └── useApproval.ts
│   │   └── styles/
│   │       └── theme.css         # uses --accent: #0066cc
│   └── public/
│
└── sim/                          # Sim Console — port 3001
    ├── package.json
    ├── vite.config.ts            # dev server port 3001
    ├── tsconfig.json
    ├── index.html
    ├── src/
    │   ├── main.tsx
    │   ├── App.tsx
    │   ├── routes/
    │   │   ├── topology.tsx
    │   │   ├── faults.tsx
    │   │   ├── telemetry.tsx
    │   │   ├── bss.tsx
    │   │   └── reset.tsx
    │   ├── components/
    │   │   ├── shell/
    │   │   │   ├── SimHealthStrip.tsx
    │   │   │   └── Sidebar.tsx
    │   │   ├── faults/
    │   │   │   ├── InjectDrawer.tsx
    │   │   │   ├── CataloguePicker.tsx
    │   │   │   ├── PreviewPanel.tsx
    │   │   │   ├── ActiveFaultsTable.tsx
    │   │   │   └── ScenarioRunner.tsx
    │   │   ├── topology/
    │   │   │   └── GroundTruthGraph.tsx  # wraps shared canvas with sim-state colouring
    │   │   ├── telemetry/
    │   │   │   ├── SyslogTail.tsx
    │   │   │   ├── SnmpTail.tsx
    │   │   │   └── GnmiTail.tsx
    │   │   ├── bss/
    │   │   └── reset/
    │   ├── lib/
    │   │   └── api.ts            # REST client for /sim/* ONLY
    │   ├── hooks/
    │   │   ├── useCatalogue.ts
    │   │   ├── useActiveFaults.ts
    │   │   ├── useTelemetryStream.ts
    │   │   └── useSimState.ts
    │   └── styles/
    │       └── theme.css         # uses --accent-sim: #cc6600 + diagonal "SIM" watermark
    └── public/
```

**Why split, not single-app-with-routes**: keeps the zero-cheat boundary at the build level. The operator bundle never includes a fault-injection client. A leaked operator URL cannot navigate to `/topology` with an inject button — that route doesn't exist in its router.

---

## tests/

```
tests/
├── conftest.py             # Shared fixtures
├── sim/
│   ├── test_topology.py
│   ├── test_vendors.py
│   └── test_grader.py
├── ingest/
│   ├── test_normalizer.py
│   ├── test_dedup.py
│   └── test_correlator.py
├── twin/
│   ├── test_loader.py
│   ├── test_queries.py
│   └── test_what_if.py
├── napi/
│   ├── test_renderer.py
│   ├── test_drivers.py
│   └── test_safety.py
├── agents/
│   ├── test_troubleshooting.py
│   ├── test_prediction.py
│   ├── test_wiki_maintainer.py
│   └── test_audit_chain.py
├── integration/
│   ├── test_end_to_end.py      # Inject fault → see Situation closed
│   └── test_wiki_promotion.py
└── fixtures/
    ├── topology_seed_1337.json
    ├── vendor_syslogs/
    └── fault_scenarios/
```

---

## migrations/

```
migrations/
├── postgres/               # Alembic-managed
│   ├── alembic.ini
│   ├── env.py
│   └── versions/
│       ├── 001_initial.py
│       ├── 002_situations.py
│       ├── 003_raw_telemetry_partitioned.py
│       ├── 004_pgvector.py
│       ├── 005_napi_actions.py
│       └── 006_wiki_embeddings.py
└── neo4j/
    ├── 001_constraints.cypher
    ├── 002_indexes.cypher
    └── apply.py            # Migration runner
```

---

## data/ — Generated and runtime data

```
data/
├── topology_manifest.json  # Generated from sim
├── fault_catalogue.json    # ~50 fault definitions
├── bss_customers.json      # Generated customer DB
├── bss_services.json
├── audit.db                # SQLite hash-chained log
├── checkpoints.db          # LangGraph state (if used)
└── snapshots/              # NAPI config backups
    └── <device>/<timestamp>.json
```

---

## wiki/ — LLM-maintained knowledge base

See `data_model.md` for details. Filesystem layout matches the wiki schema. Git-versioned within its own subrepo or branch.

---

## prompts/

```
prompts/
├── troubleshooting/
│   ├── v1.md               # System prompt
│   ├── v1_examples.md      # Few-shot examples
│   └── v1_schema.json      # Output JSON schema
├── prediction/
├── capacity/
├── config_mgmt/
├── customer_ops/
├── planning/
└── wiki_maintainer/
```

Every prompt versioned. Audit records which version generated which response.

---

## scripts/

```
scripts/
├── regenerate_topology.py  # Regenerate sim topology with new seed
├── load_twin.py            # Load topology into Neo4j
├── apply_migrations.py     # Run all Postgres + Neo4j migrations
├── verify_audit.py         # Run audit chain verifier
├── ingest_rag_docs.py      # Ingest reference docs into pgvector
├── lint_wiki.py            # Manual lint pass on wiki
└── replay_situation.py     # Replay a past Situation against current pipeline
```

---

## .github/workflows/

```
.github/workflows/
├── test.yml                # PR validation: ruff + mypy + pytest
├── e2e.yml                 # End-to-end test on PR
└── lint_wiki.yml           # Periodic wiki lint
```

---

## Hidden / generated

```
.venv/                      # Python virtualenv (gitignored)
node_modules/               # NPM packages (gitignored)
__pycache__/                # Python bytecode (gitignored)
.mypy_cache/                # mypy cache (gitignored)
.pytest_cache/              # pytest cache (gitignored)
*.log                       # Log files (gitignored)
```

---

## Naming conventions

- Python modules: `lowercase_with_underscores`
- Python classes: `CapitalisedWords`
- Python functions/variables: `lowercase_with_underscores`
- React components: `PascalCase`
- React hooks: `useCamelCase`
- Markdown files: `lowercase_with_hyphens.md`
- YAML files: `lowercase_with_underscores.yaml`
- TypeScript files: `camelCase.ts`
- Cypher files: `lowercase_with_underscores.cypher`
