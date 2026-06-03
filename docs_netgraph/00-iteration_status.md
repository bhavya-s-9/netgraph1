# Iteration Status

Coordination doc. Tracks parallel work between chats. Updated by whichever chat lands work.

Conventions:
- **Owner**: which chat owns runtime integration
- **Status**: `not-started` / `in-progress` / `partial` / `complete`
- **Done**: what's landed on disk
- **Blocked-on**: what must finish before remaining work can land
- **Files**: paths that this iteration produced (newest first)

Last update: 2026-06-02 — **Audit fix campaign landed**. Rounds 1–7 of the 329-finding audit close: 37/37 CRITICAL, 95/95 HIGH, and ~117/118 MEDIUM landed across all 6 domains (sim backend, agents, twin+ingest, napi+verdict+common, operator UI, sim UI). Auth: session cookie HMAC-signed + empty-key guard (`src/common/auth.py`). HITL: bcrypt single-use approval token + session-sourced operator + retry/idempotency on `/approval/grant|deny` (`src/agents/approval/routes.py`). NAPI safety: DSL restricted to Mapping (`src/napi/safety/expr.py`), atomic plan transitions + token TOCTOU close (`plans/store.py:transition_atomic`). UI: verifier GET + correct response shape (`ui/src/lib/api.ts`), chat payload aligned with backend Pydantic (`ui/src/types/chat.ts`), UNKNOWN vs BROKEN audit-chain semantics (`useAudit.ts`), `useMemo` on Map device lookup, TanStack Query on capacity forecasts, AbortController 60s on whatIf POST, `crypto.randomUUID()` for session IDs. Sim: WS-accept order fix, snapshot `_replay` dedupe, multi-fault revert isolation, run cancel race lock (`src/sim/`). Sim UI: `useMemo` on `sevByFault` map (`ActiveFaultsBar`), services error state (`Bss.tsx`). Twin: psycopg call via `asyncio.to_thread`, CancelledError re-raised in historian, what-if peer-tenant debug log. Verdict Oracle: deque-eviction on `_tickets`, `intents_equivalent(None, None)` returns False, `compare_digest` on key check. **Remaining**: ~88 LOWs (cleanups, stale `Iter N` comments, magic numbers, doc tweaks) and SUI domain LOWs — backlog, not blocking. Audit campaign complete enough to declare Iter-0–9 hardened. Prior 2026-06-02 audit-landing entry follows.

Prior update 2026-06-02 — **Multi-domain independent audit landed**. Six parallel auditors swept `src/sim/`, `src/agents/`, `src/twin/`+`src/ingest/`, `src/napi/`+`src/verdict_oracle/`+`src/common/`, operator UI (`ui/src/`+`ui/shared/`), sim UI (`ui/sim/`). 329 findings total: 37 CRITICAL, 95 HIGH, 118 MEDIUM, 88 LOW. Consolidated report at `docs_netgraph/00-audit_2026-06-02.md`. Top-5 land-first: (1) sign session cookie + close empty-key auth bypass in `src/common/auth.py`; (2) wire HITL approval bcrypt single-use token + auth on `src/agents/approval/routes.py`; (3) restrict NAPI safety DSL to Mapping in `src/napi/safety/expr.py:186`; (4) fix verifier GET/POST + chain-status response-shape mismatch in `ui/src/lib/api.ts:253`; (5) fix sim multi-fault revert + `_replay` dedupe + WS-accept order in `src/sim/scenarios/engine.py`+`internal_truth.py`+`ui/sim/.../active_faults_store.ts`. Four "known gaps" from prior update refuted by code-on-disk: `latency_ms`/`sr_policy_id`/`flex_algo_id` on `:CONNECTED_TO` landed (`persist.py:253-278`), `SR_POLICY`+`HAS_SEGMENT` writes landed (`persist.py:289-352`), raw_telemetry partitioning landed (`migrations/postgres/.../0005`), aggregate `/topology/links` landed (`twin/routes/topology.py:152-194`), Side A `*_sr_grammar.yaml` loaders wired in vendor `.py` files. Prior 2026-06-01 update follows.

Prior update 2026-06-01 — **Iter 8 + Iter 9 land complete; Iter 4 + Iter 5 audited for SR data-plane gaps; Iter 0–9 status crystallised before /compact**. **Iter 9 backend close-out (main chat)**: multi-fault per device (`_active` re-keyed to `(hostname, fault_id)`, `Device._Device__active_fault` is now a list, clear() accepts optional fault_id, FaultAlreadyActive only on exact duplicate, regression tests adapted), scenarios runner + REST surface (`src/sim/scenarios/runner.py` with all 10 selector kinds + per-step `duration_seconds` auto-clear; `src/sim/routes/scenario_runs.py` exposes GET /sim/scenarios + /sim/scenarios/{id} + POST /run + /runs + /runs/active + /runs/{id} + /runs/{id}/cancel; route order fix so `/runs*` doesn't shadow `/{scenario_id}`), `/sim/faults/active` gated behind X-Inter-Service-Key (Sim Console keeps access; operator UI 403), snapshot-on-connect frame for `/sim/internal-truth/stream` (active-fault set replayed with `_replay: true` flag before live drain), POST `/sim/faults/preview` (per-vendor syslog + SNMP render via `spec.syslog_templates` + `spec.snmp_oids`), `InjectRequest.duration_seconds` + auto-clear scheduler. **11/11 Iter-9 route tests + 5/5 engine regression green.** **Iter 8 close-out (main chat)**: F6.10 Wiki browser panel in Diagnostics (`ui/src/components/diagnostics/WikiRelatedPanel.tsx` + `agentsAPI.wikiRetrieve` + `agentsAPI.ragRetrieve` calling LIVE `/wiki/retrieve` + `/rag/retrieve`); F6.11 session-cookie → inter-service-key bridge in `src/common/auth.py` (browsers can hit HTTP + WebSocket backends via `netgraph_session` cookie; falls back to `X-Inter-Service-Key` header for process-to-process callers; ready for OIDC swap-in per NR3); ui/shared/topology/ extraction (TopologyCanvas + types promoted to `ui/shared/topology/`; operator `ui/src/components/map/{TopologyCanvas,types}.ts` reduced to thin re-exports; sim chat retargets when ready). **Iter 4 + Iter 5 deep follow-up gaps identified** (7 real code gaps captured in their respective Iter sections + todo list): persist layer skips `latency_ms`/`sr_policy_id`/`flex_algo_id` on `:CONNECTED_TO` + never writes `SR_POLICY`/`HAS_SEGMENT`; Postgres historian + raw_telemetry partitioning never landed; `/twin/what-if/narrate` rescheduled to Iter 11 C10 + Iter 12 D7; sim grader has no SR/FlexAlgo validation; snapshot/restore loses SR policy state; vendor `.py` registries don't load Side A's `*_sr_grammar.yaml`. **None block Iter 10+** (Iter 6–9 all landed green without them) — they DO block end-to-end SR scenarios. Cross-iter smoke: 47/47 (smoke + zero-cheat + orchestrator + scenario engine + Iter-9 routes). All 6 process /health endpoints return 200.

Prior update 2026-06-01: **Iter 7 (Wiki + Retrieval) lands complete end-to-end (main chat).** Postgres pgvector migration 0004 applied (wiki_embeddings + rag_documents, 768-dim VECTOR, IVF-flat cosine, ext vector). T-VEC client wired with dual-backend (real sentence-transformers + deterministic pseudo for tests). seed_wiki.py initialises wiki-repo (bare) + wiki/ working clone + 21 file copy + commit + 18-page embed. RAG ingest pipeline ships 196 chunks across 34 files via heading-first chunker + (source_path, chunk_index) UNIQUE + content_hash short-circuit. /wiki/retrieve + /rag/retrieve routes wired; wiki_tools + rag_tools stubs replaced with real in-process retrieval. **Wiki Maintainer Agent** body live — F7.3 promotion gate + tier matrix (provisional → verified at 3 reconfirmations; golden = operator-only; decay [0.7, 0.9) → demote, ≥ 0.9 → archive; golden never decays); writer commits as `wiki-maintainer <agent@netgraph.local>` + refreshes embeddings + audits WIKI_COMMITTED + WIKI_PROMOTED. **Weekly lint pass** implements all 8 rules from 07-wiki_spec.md (contradictions / orphans / stale / schema / broken-links / stale-patterns / dup-situations / under-threshold-verified) + auto-archive + auto-demote; appends to wiki/meta/failures-log.md. **Scheduler** wired into agents-process lifespan — emits tick.5min (every 5 min) + tick.weekly (next Sunday 02:00 UTC); Wiki Maintainer topics extended to (situation.closed, tick.weekly). **Iter 7.8 unblocks Side B**: GET /agents/audit/verify (F8.2 hash-chain integrity) + /agents/audit/events (F8.3 paginated, situation_id/agent/event_type/actor filters + before_seq cursor) + /agents/runs (derived from audit chain GROUP BY run_id with ok/timeout/error/in_flight status) + /agents/runs/{run_id} (full event timeline + token/tool-call rollup). **33 new tests + 141 Iter-6/7 regression sweep green; all 6 process /health endpoints return 200.** Iter 7 → complete; Iter 8 fully unblocked; next critical-path piece = Iter 10 algorithms.

Prior update 2026-06-01: (side chat B — five Iter-6/7.8 unblocked tabs landed). **Predictive** wires LIVE `GET /forecast/capacity` (slope + breach-ETA + recommended action per `src/twin/forecast.py`); alarm predictions on fixture until Iter 7.8 `/agents/predictions`. **What-If** wires LIVE `POST /twin/what-if` — `MutationBuilder` emits the `{kind, device|link_a|link_b|metric|…, routing_mode, flex_algo_id}` shape `src/twin/whatif/mutations.py:Mutation` accepts (SR + FlexAlgo routing_mode pass-through per Decision 2); `ImpactReport` renders the live `mutations / broken_paths / rerouted_paths / capacity_warnings / affected_devices / summary` shape; LLM narration fixture until Iter 11 C10 + Iter 12 wire `/twin/what-if/narrate`. **Customer Ops** wires LIVE TMF-629 + TMF-638 (`/tmf629/customerManagement/v4/customer`, `/tmf638/serviceInventoryManagement/v4/service?customer_id=`); `impact_severity` badges + `sla_renegotiation_proposals` render against the live `prompts/customer_ops/v1_schema.json` shape, derived locally from each service's SLA target until Iter 7.8 wires `/agents/runs?agent=customer_ops`. **Agents** wires LIVE `GET /agents/health` for the 7-agent name list; per-agent run history awaits Iter 7.8 `/agents/runs`. **TrustPanel** flips **audit-chain integrity** to LIVE — POSTs `/agents/audit/verify` on open (Iter 7.8) and replaces the mocked status + verified_at with the verifier verdict; other five signals stay on `MOCK_TRUST` until Iter 14 `/agents/trust-metrics`. Files: `components/predictive/{PredictivePage,ForecastPanel,PredictionsList}.tsx`, `components/whatif/{WhatIfPage,MutationBuilder,ImpactReport}.tsx`, `components/customer_ops/{CustomerOpsPage,CustomerList,ServiceTable,ImpactSeverityBadge,SlaRenegotiationPanel}.tsx`, `components/agents/{AgentGrid,AgentCard}.tsx`, `components/trust/TrustPanel.tsx` patch, hooks `use{CapacityForecasts,AlarmPredictions,Customers,CustomerOpsRun,Agents}.ts`, `twinAPI` + `agentsAPI` extensions in `lib/api.ts`, new types in `lib/types.ts`, `routes/{Predictive,WhatIf,CustomerOps,Agents}.tsx` thin wrappers. **No App.tsx edits** in this batch — coordination flag from the ApprovalBanner insertion still open. **Doc divergence noted**: `10-ui_component_contracts.md` § Agents tab referenced `GET /agents`; live shape is `GET /agents/health` returning `{agents: [name, …]}`.

Prior update 2026-06-01: side chat B — Iter 8 HITL approval banner + Diagnostics shell + Audit shell landed. **LIVE Iter 6 wiring**: `<ApprovalActionBar>` POSTs against `/approval/grant` + `/approval/deny` (per `src/agents/approval/routes.py`); `<ApprovalBanner>` reads pending approvals from the live `/situations` poll filtered to `AWAITING_APPROVAL` and routes "Review" → `/diagnostics/:id`. **Fixture-backed** until Iter 7 ships read endpoints: `useDiagnosis()` returns a deterministic Troubleshooting Agent `final_output` (schema-compliant `markdown_response` with `### Hypothesis` + `## Final Verdict` per `prompts/troubleshooting/v1_schema.json`); `useAudit()` tries `/agents/audit/events` live and falls back to a fixture chain. **App.tsx coordination flag re-opened**: ApprovalBanner inserted between `<HealthStrip>` and the route row. Operator `package.json` gains `react-markdown@^9` + `remark-gfm@^4`. Doc divergence: `10-ui_component_contracts.md` § ApprovalActionBar referenced `POST /approval/{plan_id}/approve`; LIVE backend uses `/approval/grant` + `/approval/deny` with `plan_id` in the body.

Prior update 2026-06-01: **Iter 6 (Agents + Safety) lands complete end-to-end (main chat).** Orchestrator skeleton (event bus + dispatcher + registry + Agent ABC with D5 scope_devices + D7 markdown_response fields), LLM layer (httpx LiteLLM + tool loop + D7 Markdown validator + D8 ReasoningMode), tool wrappers for twin/napi/wiki/rag with D5 scope + D6 Levenshtein fuzzy + routing_mode pass-through, Postgres migration 0003 (services.service_class + sensitivity_profile + service_path with 7-value CHECK enum), BSS generator wiring of `data/service_classes.yaml`, **7 LangGraph agent pipelines** all subclassing a new `BaseLLMAgent` (Customer Ops post-validate enforces A9 impact_severity + D11 SLA-renegotiation normalisation), HITL approval REST routes `POST /approval/{grant,deny,request}` audited as HUMAN_APPROVAL/APPROVAL_DENIED + bus-published, state-machine `on_agent_completed` honours NF7.4 (LOW→ESCALATED), 10 SR/FlexAlgo SHACL helper bodies in `safety/functions.py`. **126/126 Iter-6-related tests green.** Agents process boots end-to-end and `/health` returns 200. Iter 6 → **complete**; Iter 7 (wiki runtime) now unblocked.

Prior update 2026-06-01: (side chat B — Iter 8 Track 1.1 Map tab landed against live Iter 4 twin. `ui/src/components/map/{MapPage,TopologyCanvas,DeviceDetailPanel,types}.tsx` + `ui/src/hooks/useTopology.ts` + `twinAPI` block in `ui/src/lib/api.ts` + `Device`/`Link`/`Site` types. Devices from `GET /topology/devices`, sites from `GET /topology/sites`, links from per-device `/topology/device/{hostname}` fan-out (chunked at 16) + (a,b) dedupe — twin has no aggregate `/topology/links` endpoint, logged as Iter 10 backend gap. HTTP poll every 30s; WS `/twin/events` deferred until inter-service-key → cookie-auth bridge ships, same blocker as Operations. Node click pushes `device` chip into chat scope per Iter 13 rule. `TopologyCanvas` is a duplicate of the sim canvas (sim-chat sign-off on extraction still open). Operator `package.json` gains `cytoscape` + `react-cytoscapejs` + matching `@types/*` — `npm install` required before next dev run.)

Prior update 2026-06-01: (main chat + 3 side chats — **SR/FlexAlgo critical-path retrofit landed end-to-end**. Migration 002 (`SR_POLICY` + `HAS_SEGMENT` + 4 new `:CONNECTED_TO` properties) applied against live Neo4j cleanly. Sim generator synthesises `latency_ms` + FlexAlgo plane + 20% SR-policy overlay on inter-region backbone (8 new tests, full 196-test sim suite green). What-if engine threads `routing_mode ∈ {isis, sr_policy, flex_algo}` through `_service_provisioning` via NetworkX subgraph-view filter. 4 SR intents schema-only in `intent_catalogue.yaml` (`apply_sr_policy`, `remove_sr_policy`, `change_flex_algo_membership`, `re_signal_sr_path`); catalogue test pinned-20 → pinned-24, 9/9 NAPI catalogue + renderer tests green; 17/17 Neo4j-dependent tests green post-apply. **Side chat A** landed all 6 prompt/content tasks (D11+A9 schemas, D7 Markdown template, A5 service-class taxonomy + RFC citations, 5 SR faults + 15 vendor templates 100% round-trip, SHACL pre-staging, 3 SR runbooks). **Side chat B** landed chat-pane scaffold + trust panel with 6 real-network signals + Operations tab live against Iter 3 (⚠️ App.tsx coordination flag still open). **Side chat C** landed all 5 docs (ADRs 0020/0021/0022 + `01-sr_policy_design.md` + `08-design_plan.md` chat-pane appendix). Folder renamed by user from `docs_netgraph/New folder/` → `docs_netgraph/Neto Ai_Demo/`; cross-doc links inside that folder still authoritative.)

Prior update 2026-06-01: planning landing for **NetoAI-parity work** based on May demo analysis under `docs_netgraph/Neto Ai_Demo/`; three decisions ruled — (1) trust signals come from real-network signals not Verdict Oracle so the sim-only binding constraint stays intact, (2) SR Policy + FlexAlgo IN scope, (3) operator UI is **hybrid chat-pane on every tab**, not a chat-first rewrite. Reopens Iter 0/1/2/4/5 for SR/FlexAlgo retrofit; introduces Iter 10–14 sections for parity work. Three parallel-chat tracks defined under `Neto Ai_Demo/netoai_parity_chats.md`.

Prior update: 2026-05-28 (main chat: Iter 5 NAPI runtime landed + reaudit fillers — intent catalogue + Jinja2 renderer + safe DSL safety evaluator (AST walker, no eval) + bcrypt-hashed approval tokens + plan state machine (Postgres) + full-device snapshot/restore + confirmation poller (Twin polling) + executor (safety re-check, snapshot, drive, confirm, rollback) + sim grader (strict vendor-grammar + intent-sequence verification with state mutations) + Verdict Oracle runtime (canonicalisation + 4-field scorer with intent equivalence; SIM-CONSOLE ONLY) + sim-side ticket emitter; **35 napi tests passing** including Nokia SR-OS render-pair test and 4-test snapshot/restore round-trip suite added in the user-driven reaudit; 10 Iter-5 cross-doc contradictions resolved against NetoAI product pattern)

---

## Cross-iter pending + blocker chain

What is **blocked**, what blocks it, and who owns the unblock. Reads top-down: any iter can start when none of its blockers remain open. **Source of truth** for "what can a chat pick up now?" — keep this in sync when work lands.

### Dependency chain at a glance

```
Iter 0 (scaffold)         ── nothing blocks ──
Iter 1 (sim foundation)   ── complete ──
Iter 2 (fault catalogue)  ── complete ──
Iter 3 (ingest pipeline)  ── complete ──

Iter 4 (twin + Neo4j)     ◀ unblocked, not-started
   └─ inherits: replace /twin/sync stub (from Iter 3 reaudit)

Iter 5 (NAPI runtime)     ◀ unblocked, partial (static data done)
   └─ blocks: Iter 6 agent tool layer

Iter 6 (agents + safety)  ◀ blocked
   ├─ Iter 4 twin tools
   └─ Iter 5 NAPI runtime tools

Iter 7 (wiki + retrieval) ◀ blocked
   ├─ Iter 0 pgvector migration
   ├─ Iter 6 audit chain
   └─ Iter 3 situation-closure hooks (live; can wire now)

Iter 8 (operator UI)      ◀ partially blocked, scaffold landed
   ├─ Iter 3 done → Operations tab unblocked NOW
   ├─ Iter 4 → Map + What-If tabs
   ├─ Iter 6 → Agents, Diag, Predictive, Audit, CustomerOps tabs
   └─ Iter 9 / ui/shared → topology canvas extraction

Iter 9 (sim UI)           ◀ runtime content landed (3 rounds); backend gaps remain
   ├─ scenarios runner (main chat)
   ├─ multi-fault engine change (main chat)
   ├─ /sim/faults/active gating or removal (main chat)
   ├─ internal-truth snapshot-on-connect (main chat)
   ├─ POST /sim/faults/preview (main chat)
   ├─ InjectRequest.duration_seconds (main chat)
   ├─ BSS tickets/notifications endpoints (waits on Iter 6)
   ├─ Audit-chain write on destructive sim actions (waits on Iter 6)
   ├─ ui/shared/ extraction (touches main chat's ui/ tree; coordinate)
   └─ Per-protocol Telemetry tail WS (main chat)
```

### Cross-iter — SR/FlexAlgo retrofit (2026-06-01)

Per Decision 2 (Segment Routing + FlexAlgo IN scope), reopen Iter 0/1/2/4/5 for SR-related additions. Split into **critical path** (must land before Iter 6 runtime so agent tools see the final data shape) and **deep work** (can run in parallel with Iter 6/7).

**Critical-path SR retrofit (~5-7 days, blocks Iter 6 runtime):**
- Iter 0: new Neo4j migration adding `sr_policy_id`, `flex_algo_id`, `latency_ms` properties to `:CONNECTED_TO` + new `SR_POLICY` node label with `HAS_SEGMENT` rel
- Iter 1: topology generator synthesises SR-policy overlay on a subset of links (data only — no vendor grammar yet); generator also writes `latency_ms` from geographic distance
- Iter 4: `shortest_path` accepts `weight_field` selector honouring `routing_mode ∈ {isis, sr_policy, flex_algo}`; what-if `service_provisioning` accepts `routing_mode` parameter
- Iter 5: intent catalogue adds 4 SR intents (`apply_sr_policy`, `change_flex_algo_membership`, `remove_sr_policy`, `re_signal_sr_path`) — Pydantic schema entries only

**Deep SR retrofit (~9-12 days, runs in parallel with Iter 6/7):**
- Iter 2: 4-6 new SR faults (`sr_policy_down`, `sr_te_lsp_signalling_fail`, `flex_algo_plane_partition`, `sid_collision`, `sr_policy_path_miscompute`) with per-vendor syslog templates + SNMP OIDs (Cisco IOS-XR + Nokia SR-OS + Juniper Junos as primary SR vendors) + primacy table entries + cascade recovery
- Iter 3: parser regex for the new SR syslog templates; primacy table updates
- Iter 5: SHACL safety constraints for SR intents (e.g. "cannot remove last SR policy on a customer-carrying link"); sim grader validates SR command grammar + mutates state; snapshot/restore captures SR policy state
- Iter 1 vendor models: extend Cisco IOS-XR + Nokia SR-OS + Juniper Junos `vendor.py` with SR-MPLS / SRv6 command grammar + counter sets (SR policy uptime, SID misroute count)

### Flat pending list (everything that hasn't landed yet)

Grouped by owner so a chat can pick the next slate in one read.

**Main chat — backend runtime**
- Iter 0 closing: confirm both UI dev servers boot (3030 + 3001), all five `/health` return 200, finalise `.env.example` with `PORT_UI_OPERATOR=3030` + `PORT_UI_SIM=3001`. **Blocked-on**: nothing.
- Iter 4: Neo4j schema, TMF-639/638/629 endpoints, topology queries (neighbours, blast-radius, alt-paths, impact), live oper_status sync, weather/coverage joins, historian, what-if, forecasting; **replace `/twin/sync` 200-stub** with Neo4j writer that updates `Device.oper_status` / `bgp_session_status` and emits `twin.state_changed` over WS. **Blocked-on**: nothing.
- Iter 5 runtime: `renderer.py`, vendor drivers, `snapshots/store.py`, `confirm/twin_poll.py`, `safety/{evaluator,functions,shacl_engine}.py`, `tmf640.py`, `/napi/*` endpoints, `verdict_oracle/canonicalisation.py`. **Blocked-on**: nothing (Iter 1 done).
- Iter 6 runtime: `orchestrator.py`, LiteLLM client + tool loop + schema validators, twin/napi/wiki/rag tools, 7 LangGraph agent pipelines, audit hash-chain (writer + verifier + events), HITL approval gate wiring, **replace `state_machine.py` promotion stub** with Troubleshooting-Agent-driven enrichment + confidence-gated promotion. **Blocked-on**: Iter 4 (twin tools) + Iter 5 runtime (napi tools).
- Iter 7 runtime: `seed_wiki.py`, `ingest_rag_docs.py`, `audit_rag_licenses.py`, Wiki Maintainer Agent code, promotion + pattern-matching algorithm, three-tier confidence flow, `/wiki/retrieve`, weekly lint scheduler, Postgres pgvector migration `006_wiki_embeddings.py`, T-VEC client. **Blocked-on**: Iter 6 audit chain + agent scaffold + Iter 3 situation-closure event hooks (which are live).
- Iter 9 backend gaps (now enumerated in iter-9 "Remaining (backend)" below):
  scenarios runner + REST, multi-fault engine change (~30 lines), gate or remove `/sim/faults/active`, snapshot-on-connect frame for `/sim/internal-truth/stream`, `POST /sim/faults/preview`, `InjectRequest.duration_seconds`. **Blocked-on**: nothing (data layer + UI ready).

**Main chat — frontend (Operator Console)**
- Iter 8 per-route content: Operations (Iter 3 done — **unblocked NOW**), Map (Iter 4), Agents/Diag/Predictive/Audit/CustomerOps (Iter 6), What-If (Iter 4); HITL approval banner + flow, audit chain verifier UI, shared topology canvas. **Blocked-on**: per-tab as listed.

**Side chat — eligible now**
- `ui/shared/` extraction — touches main chat's `ui/` tree; coordinate first. **Blocked-on**: alignment on layout divergence (Option A vs Option B in § below).
- `scripts/lint_scenarios.py` — run `load_scenarios` against `data/scenarios/` in CI so a malformed scenario fails fast. **Blocked-on**: nothing.
- Iter 2 doc nit — amend gate 3 in `02-fault_catalogue_spec.md:224` to "...where SNMP is the primary mechanism for that vendor" (recorded in Iter 2 § Open semantic note). **Blocked-on**: nothing.

### What "complete" means in this doc

A row reads `complete` when:
1. All Done items are merged on disk.
2. All exit criteria from `00-implementation_plan.md` for that iter pass.
3. No "Blocked-on" entries remain.
4. Remaining items are explicitly tagged **deferred** (with a reason) rather than pending.

Side-chat deliverables (data, scaffolds, docs) count toward Done; they do not promote the iter to `complete` on their own — runtime integration by main chat is required.

---

## Iter 0 — Project Scaffold

- Owner: main chat
- Status: in-progress
- Done: src/ packages exist (sim, ingest, twin, napi, agents, common), start.py present, .venv set up, pyproject locked, basic FastAPI placeholders
- Blocked-on: nothing
- Remaining: confirm both UI dev servers boot (3030 + 3001), confirm all five backend `/health` return 200, finalise `.env.example` with `PORT_UI_OPERATOR=3030`, `PORT_UI_SIM=3001`
- Open runtime bug (2026-05-28 reaudit): **Twin + NAPI `/health` return 503
  on Windows.** psycopg async pool fails to connect under the default
  `ProactorEventLoop`; raises *"Psycopg cannot use the 'ProactorEventLoop'
  to run in async mode. Please use a compatible event loop, for instance
  by setting 'asyncio.set_event_loop_policy(WindowsSelectorEventLoopPolicy())'"*.
  `grep -r 'WindowsSelectorEventLoopPolicy\|set_event_loop_policy' src/`
  returns nothing — the policy is never set in the repo. Sim + Ingest +
  Verdict unaffected (Sim uses sync psycopg; Ingest has no PG pool at
  startup; Verdict uses SQLite). Fails `tests/test_smoke.py::test_health_endpoint`
  for `src.twin.main` + `src.napi.main` and blocks the Iter 0 exit criterion
  *"all five backend /health endpoints return 200 OK"*. Fix: one block at
  the top of `src/common/app_factory.py`:
  ```python
  import sys, asyncio
  if sys.platform == "win32":
      asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
  ```
  Verify start.py launcher fires this before any subprocess event loop
  spins up.
- **Fix landed (2026-05-28, main chat)**: `src/common/app_factory.py:23-30`
  now sets `WindowsSelectorEventLoopPolicy` at module import — runs
  before any process imports its `app` or spins up a lifespan loop. All
  14 smoke + zero-cheat scaffold tests pass on Windows
  (`tests/test_smoke.py::test_health_endpoint[src.twin.main|src.napi.main]`
  → 200). start.py launches each backend as a uvicorn subprocess so
  every Python process imports `create_app` independently and gets the
  policy fix on import.
- **SR/FlexAlgo schema migration landed (2026-06-01, main chat)** — first
  critical-path retrofit step per § Cross-iter — SR/FlexAlgo retrofit:
  - `migrations/neo4j/apply.py` extended to dispatch `.py` migrations
    alongside `.cypher` (preparatory; future SR mutations may need
    procedural logic for parameter-driven UNWIND etc.)
  - `migrations/neo4j/002_sr_flexalgo_and_latency.cypher` — pure schema
    additions: `SR_POLICY.id` uniqueness constraint, 5 `sr_policy_*`
    indexes, `sr_segment_order` rel-property index, 4 new `:CONNECTED_TO`
    indexes (`connected_latency`, `connected_sr_policy`,
    `connected_flex_algo`, `connected_provisioning`). Cites RFC 8402,
    RFC 9256, RFC 9350.
  - `tests/migrations/test_neo4j_002_sr_flexalgo.py` — 5 tests verifying
    migration recorded as `:_Migration {version: 2}`, constraint + 9
    indexes present, SR_POLICY+HAS_SEGMENT writable with ordered
    segment_index, `:CONNECTED_TO` accepts `latency_ms`/`sr_policy_id`/
    `flex_algo_id`/`provisioning_class`. Tests skip cleanly when Neo4j
    unreachable (mirrors `tests/twin/conftest.py` pattern via new
    `tests/migrations/conftest.py`).
  - **Live-apply verified (2026-06-01):** `python migrations/neo4j/apply.py`
    applied 001+002 against the local Neo4j cleanly; all 5 migration tests +
    8 topology-query tests + 4 what-if tests passed (17/17) post-apply.

---

## Iter 1 — Simulator Foundation

- Owner: main chat
- Status: **SR critical-path landed 2026-06-01** (was complete 2026-05-28;
  reopened for retrofit). Deep vendor-grammar work still owned by side chat A
  (lands in parallel with Iter 6).
- Reopen reason: Decision 2 (SR + FlexAlgo IN). Critical-path: topology generator
  synthesises SR-policy overlay on link subset + writes `latency_ms` per link from
  geo distance. Deep: vendor model extensions for SR-MPLS / SRv6 grammar (Cisco
  IOS-XR + Nokia SR-OS + Juniper Junos). See § Cross-iter — SR/FlexAlgo retrofit
  above. Owner: main chat (critical-path) + side chat A (deep vendor work).
- **SR critical-path landings (2026-06-01, main chat):**
  - `src/sim/topology/models.py:TopoLink` extended with `latency_ms: float | None`,
    `sr_policy_id: str | None`, `flex_algo_id: int = 128` — all defaulted so existing
    callers compile unchanged
  - `src/sim/topology/sr_overlay.py` (new, 200 lines) — post-build enrichment:
    great-circle latency (200 km·ms⁻¹), FlexAlgo 129 assignment for inter-region
    backbone, SR-policy synthesis on 20% of inter-region backbone (random
    deterministic subset via new `sr.overlay` PRNG label). New `SrPolicy`
    dataclass: id, name, type, color (RFC 9256 §2.1), endpoint, headend,
    binding_sid (9000-base), segments (ordered Node-SID pairs). Cites
    RFC 8402 / RFC 9256 / RFC 9350.
  - `src/sim/topology/prng.py` adds `sr.overlay` label to the registered set
  - `src/sim/topology/builder.py:generate()` wires `synthesise_sr_overlay()` as
    the last step before returning the `Topology`. `Topology` carries
    `sr_policies: tuple[SrPolicy, ...]` field + `sr_policy_count` property;
    `topology_hash()` now folds latency_ms / sr_policy_id / flex_algo_id /
    sr_policies so determinism extends across the new fields
  - `tests/sim/test_sr_overlay.py` (new, 8 tests) — verifies every link carries
    `latency_ms`, intra-site links use the floor, inter-site latency scales
    with great-circle distance, inter-region backbone is on plane 129,
    SR-policy overlay covers exactly 20% of inter-region backbone, policies
    are well-formed with unique binding_sids, **same seed → byte-identical
    overlay**, different seeds yield different SR-policy selections
  - **Full sim suite 196 passed** post-landing (43 zero-cheat tests included);
    builder + topology tests + SR overlay tests + scenario engine tests all
    green
- Deep SR work (still pending — side chat A):
  - Vendor SR-MPLS / SRv6 command grammar in `src/sim/vendors/cisco_iosxr.py`,
    `nokia_sros.py`, `juniper_junos.py`
  - SR-policy counter sets (uptime, SID-misroute count)
  - **Side chat A T4 LANDED 2026-06-01**: 5 SR faults in
    `data/fault_catalogue.json` + per-vendor syslog/SNMP templates
    (IOS-XR / SR-OS / Junos) — 15 new templates all round-trip 100% per
    `scripts/validate_syslog_templates.py`; primacy table updated; pre-existing
    182 templates still 100%
- Done: topology builder + IP/BGP/IGP allocators + device registry + BSS
  generator + path engine + counter drift + persistence + sim REST routes
  + reproducibility tests; six vendor models under `src/sim/vendors/`
  (`base.py` + `cisco_iosxe.py` + `cisco_iosxr.py` + `nokia_sros.py` +
  `juniper_junos.py` + `huawei_vrp.py` + `ericsson.py`) carrying OS versions,
  syslog builders + parser regex, command grammar, counter sets and SNMP
  OID maps; per-vendor SNMP OID YAMLs auto-derived from catalogue
  (`scripts/generate_vendor_snmp_oids.py`); syslog emitter + SNMP trap
  emitter + gNMI provider/server scaffold under `src/sim/telemetry/`;
  scenario engine wired through `alarm_dispatcher`; vendor syslog fixtures
  + round-trip parser tests; soak harness + 6-second smoke test
- Blocked-on: nothing
- Remaining: 1-hour wall-clock soak run is operator-driven via
  `python scripts/soak_steady_state.py --seconds 3600` (CI smokes the
  same code path at 6 s via `tests/sim/test_soak_smoke.py`)

---

## Iter 2 — Fault Catalogue

- Owner: main chat (was complete; **reopened 2026-06-01 for deep SR work by side chat A**)
- Status: **reopened 2026-06-01** for SR/FlexAlgo retrofit (was complete 2026-05-28)
- Reopen reason: Decision 2. Add 4-6 new SR faults (`sr_policy_down`,
  `sr_te_lsp_signalling_fail`, `flex_algo_plane_partition`, `sid_collision`,
  `sr_policy_path_miscompute`) with per-vendor syslog templates + SNMP OIDs +
  primacy table entries + cascade recovery. Deep work — runs in parallel with
  Iter 6. Owner: side chat A.
- Done: 55 faults across 12 categories; per-vendor syslog templates + SNMP
  OIDs (catalogue inline + `default_snmp_oids.py` fills the remaining 27
  with realistic enterprise-MIB OIDs; Ericsson-only 5G faults exempt
  per `02-fault_catalogue_spec.md` SNMP table); recovery_cascade on every
  fault; cascade scheduler + BFD-aware hold-timer fallback; cascade
  resolver handles 18 selectors; sim REST API
  (`/sim/faults/catalogue|inject|clear|active`) + grader stub; alarm
  dispatcher fans every engine alarm out to the syslog + SNMP emitters
  built in Iter 1 closing; vendor syslog template validator
  (`scripts/validate_syslog_templates.py`) achieves 100% round-trip
  across 182 declared templates (11 Ericsson exempt); CI gate at
  `tests/sim/test_syslog_template_validator.py`
- Blocked-on: nothing
- Remaining: nothing — Iter 3 may proceed
- Open semantic note (2026-05-28 reaudit): 6 5G NF faults legitimately
  skip `snmp_oids` (3GPP TS 28.532 alarm IRP, not SNMP) — covered by
  `02-fault_catalogue_spec.md:199-201`, but gate 3 at
  `02-fault_catalogue_spec.md:224` ("every applicable vendor has a
  syslog_template and an snmp_oid entry") still reads as universal.
  Reconcile by amending gate 3 to "...where SNMP is the primary
  mechanism for that vendor" so the spec is internally consistent.
  Optional follow-up: extend loader `_lint_catalogue` to enforce the
  reconciled rule.

---

## Iter 3 — Ingest Pipeline

- Owner: main chat
- Status: complete (2026-05-28 — Iter 3 landing pass)
- Done: per-protocol normalizers
  (`src/ingest/normalizers/{syslog,snmp,gnmi}.py`); in-memory dedup with
  per-alarm-type window overrides; primacy correlator with graph-proximity
  cluster scope (NetoAI-style; same-site requirement dropped per Iter 3
  decision #2); Situation state machine NEW→ENRICHING→PROMOTED→CLOSED;
  flap detector emitting `metadata.flapping=true` flag (decision #5);
  in-memory historian writer + linear-regression slope endpoint;
  Twin sync emitter with tenacity exponential backoff + circuitbreaker +
  bounded outbox (10 000 entries) per `03-transport_contracts.md`;
  Twin `/twin/sync` stub now present so retry path closes cleanly;
  `WsHub` + `/situations/stream` WS endpoint with `?key=` auth;
  Prometheus counters/gauges/histogram;
  `/ingest/{syslog,snmp,gnmi,telemetry}` + `/alarms` + `/situations` +
  `/situations/active` + `/situations/{id}` +
  `/historian/{device}/{metric}` + `/historian/{device}/slope/{metric}` +
  `/ingest/reset` REST endpoints; 40 ingest tests covering all three
  exit criteria (fiber-cut → exactly one Situation, dedup suppresses
  second within 60 s, 100% of injected faults yield a Situation)
- Blocked-on (acknowledged scope-trims; not gaps):
  1. **Promotion logic is a stub** — `src/ingest/state_machine.py:8-12`
     auto-promotes when headline primacy ≥ 50 OR alarm_count ≥ 3 OR age ≥
     10 s. Real agent-driven promotion (Troubleshooting Agent enrichment
     → confidence → state) lands in **Iter 6**. Today this is sufficient
     for end-to-end situation visibility but it is not the final design.
  2. **Twin sync consumer is a stub** — `src/ingest/twin_sync.py` (the
     producer) is real with tenacity retry + circuitbreaker + bounded
     outbox; the receiver at `POST /twin/sync` is the Iter-3 stub in
     `src/twin/main.py` (logs + returns 200, `iteration: "3-stub"`).
     **Iter 4** replaces the stub with the Neo4j writer that updates
     `Device.oper_status` and emits `twin.state_changed` over WS.
- Remaining: Postgres-backed persistence + 30-day partitioning are
  **deferred** per Iter 3 decisions #3 + #7 — the in-memory store
  is the v1 shape and Iter 4 swaps the storage backend behind the
  same `InMemoryStore`-shaped protocol without touching pipeline code.
  Latency benchmark added in 2026-05-28 reaudit
  (`tests/ingest/test_pipeline_latency.py`) — asserts p95 normalize +
  correlate + state-machine + emit < 1 s and end-to-end fiber-cut →
  PROMOTED Situation < 10 s wall-clock on CI hardware

---

## Iter 4 — Twin + Enrichment

- Owner: main chat
- Status: **SR critical-path landed 2026-06-01** (was complete 2026-05-28;
  reopened for retrofit)
- Reopen reason: Decision 2. `shortest_path` needs `weight_field` selector honouring
  `routing_mode ∈ {isis, sr_policy, flex_algo}` (today hardcoded to `isis_metric`,
  [src/twin/store/neo4j_client.py:258](../src/twin/store/neo4j_client.py#L258));
  what-if `service_provisioning` accepts `routing_mode` parameter; `:CONNECTED_TO`
  edges expose `sr_policy_id`, `flex_algo_id`, `latency_ms` on reads;
  `SR_POLICY` node label + `HAS_SEGMENT` relationship surfaces. Critical-path —
  blocks Iter 6 runtime. Owner: main chat.
- **SR critical-path landings (2026-06-01, main chat):**
  - `src/twin/store/neo4j_client.py`: new `RoutingMode = Literal["isis",
    "sr_policy", "flex_algo"]` + `_ROUTING_MODE_MAP` (mode → weight_field +
    edge-predicate clause) + `_resolve_routing_mode()` resolver. Both
    `shortest_path` and `alternate_paths` accept `routing_mode` + `flex_algo_id`
    parameters; back-compat preserved (`weight_field=` still works for callers
    that pass it explicitly). Predicates inject `rel.sr_policy_id IS NOT NULL`
    or `rel.flex_algo_id = $flex_algo_id` into the Cypher WHERE clause.
  - `src/twin/whatif/mutations.py:Mutation` extended with
    `routing_mode: Literal["isis", "sr_policy", "flex_algo"] | None` +
    `flex_algo_id: int = 128`
  - `src/twin/whatif/engine.py`:
    - `LinkView` gains `latency_ms`, `sr_policy_id`, `flex_algo_id`
    - `_load()` pulls those fields from `store.links_of()` output (the
      raw rel dict already carries them post-migration-002) and stores
      them on the networkx edge data
    - New module-level helper `_filtered_graph_for_routing_mode()` returns
      an `nx.subgraph_view` filtered to the requested mode (cheap; no copy)
    - `_service_provisioning()` calls the filter helper before running
      `nx.shortest_path`; emits `routing_mode` in both the `rerouted_paths`
      and `broken_paths` records for transparency
  - **Tests against live Neo4j:** 17/17 pass — 5 migration tests + 8
    topology-query tests (`test_shortest_path_p_to_p` etc.) + 4 what-if
    tests (`test_service_provisioning_query`, `test_link_metric_change`,
    etc.) all green
- Deferred (not blocking Iter 6):
  - True weighted-Dijkstra over `isis_metric` in `shortest_path` (Cypher's
    built-in `shortestPath()` is unweighted; APOC's `apoc.algo.dijkstra` or
    `gds.shortestPath.dijkstra` is the right swap when capacity benchmarking
    lands). Current impl is unweighted hop-count + edge predicate.
- **Iter 4 deep follow-up — real code gaps (2026-06-01 audit):**
  1. **Persist layer doesn't write the new SR/FlexAlgo edge fields** —
     `src/sim/topology/persist.py:_write_links` (Cypher UNWIND/MERGE/SET
     around line 261) writes `link_type` + `bandwidth_gbps` + `isis_metric`
     + `ospf_cost` + `oper_status` to `:CONNECTED_TO`, but skips
     `latency_ms`, `sr_policy_id`, and `flex_algo_id` which Iter 1
     populates on every `TopoLink`. **Net effect:** the schema supports
     `routing_mode ∈ {sr_policy, flex_algo}` queries (Iter 4 SR
     critical-path), but they always return empty because no edges in
     Neo4j carry the discriminator data. Fix: add the 3 fields to the
     row dict + the SET clause. Owner: main chat.
  2. **`SR_POLICY` nodes + `HAS_SEGMENT` relationships are never written
     to Neo4j** — `topology.sr_policies` is materialised by Iter 1's
     SR overlay but `write_neo4j` doesn't iterate over it. Migration 002
     created the schema; the data path is missing. Same fix file as #1.
     Owner: main chat.
  3. **Postgres-backed historian + partitioning** — Iter 4 historian
     proxies to Ingest's in-memory store (~6 minutes at fleet scale).
     Full Postgres `raw_telemetry` with daily partitions was scoped as
     "Iter 5/6 prep" but neither iter landed it. Twin endpoints already
     expose the final shape. Owner: main chat — pick up alongside
     Iter 10 or as a focused follow-up.
  4. **`/twin/what-if/narrate` 503** — wires to the Planning Agent's
     narration output. Now scheduled for **Iter 11 C10 + Iter 12 D7**
     (per `Neto Ai_Demo/netoai_parity_plan.md`). The 2026-05-28
     "reminder to share NetoAI demo screenshot" is satisfied — full
     demo analysis landed under `docs_netgraph/Neto Ai_Demo/` 2026-06-01.
- Done: real Neo4j-backed Digital Twin —
  `src/twin/store/neo4j_client.py` async driver wrapper with event-loop
  hot-swap for tests; `src/twin/store/postgres_client.py` async psycopg
  pool for customer/service reads; comprehensive topology queries
  (`get_device`, `list_devices`, `neighbours`, `links_of`, `get_site`,
  `list_sites`, `resolve_ip`, `shortest_path`, `alternate_paths`);
  `/twin/sync` real handler that writes oper_status / admin_status /
  bgp_session_status to Neo4j and broadcasts `twin.state_changed` on
  `/twin/events` WS;
  full TMF-639/638/629/676 Pydantic envelopes
  (`src/common/tmf_models.py`) + read endpoints under
  `/tmf639/resourceInventoryManagement/v4/resource`,
  `/tmf638/serviceInventoryManagement/v4/service`,
  `/tmf629/customerManagement/v4/customer`;
  Open-Meteo weather enrichment with retry + circuit-breaker +
  15-min cache + Köppen-derived offline fallback
  (`src/twin/enrichment/weather.py`); `coverage_class` added to all 50
  sites (43 urban / 7 suburban) per `01-network_plan.md:186`;
  deterministic what-if engine with full NetoAI-style mutation set
  (device_down/up, link_down/up, link_metric_change, site_down,
  add_device, add_link, link_upgrade,
  **service_provisioning** "can I sell N Gbps without upgrading?");
  capacity forecasting with linear-regression slope detection +
  breach ETA + recommended action (expand_capacity /
  re_engineer_traffic / redistribute_services / schedule_maintenance)
  plus `synthetic_current` + `synthetic_slope` query params for
  pre-data-window callers; 15-day historian backfill helper
  (`src/twin/historian.synthesise_history`); comprehensive NOC
  endpoints under `/noc/*` (health-summary, devices-down, top-cpu,
  customers-on-device, services-traversing, predict-breach,
  site-rollup); 29 twin tests passing including two reaudit fillers
  added 2026-05-28 — `tests/twin/test_sync_latency.py` (4 tests)
  verifies the **5-second oper_status sync budget** end-to-end on the
  `/twin/sync` path (single-call write + readback measured at ~15 ms;
  10 concurrent syncs at ~32 ms; p95 < 500 ms across 20 calls) and
  `tests/twin/test_site_enrichment_shape.py` (3 tests) asserts the
  full weather + coverage_class response shape on
  `/topology/site/{id}` so refactors silently dropping enrichment
  keys fail CI
- Blocked-on (acknowledged carry-overs; not gaps):
  1. **Postgres-backed historian + partitioning** — Iter 4 historian
     proxies to Ingest's in-memory store (~6 minutes at fleet scale).
     Full Postgres `raw_telemetry` with daily partitions lands in
     Iter 5/6 prep; Twin endpoints already expose the final shape.
  2. **`/twin/what-if/narrate` LLM endpoint** returns 503 per Iter 4
     decision #5. **Reminder: user to share NetoAI demo screenshot**
     of their what-if narration UX before Iter 6 wires the LLM call.
- Remaining: nothing — Iter 5 (NAPI runtime) may proceed

---

## Iter 5 — NAPI

- Owner: split (static data done by side chat; runtime by main chat)
- Status: **SR critical-path landed 2026-06-01** (was complete 2026-05-28;
  reopened for retrofit). SHACL pre-staging delivered by side chat A.
- Reopen reason: Decision 2. Critical-path: intent catalogue adds 4 SR intents
  (`apply_sr_policy`, `change_flex_algo_membership`, `remove_sr_policy`,
  `re_signal_sr_path`) — schema entries only, blocks Iter 6 tool layer. Deep:
  per-vendor templates for those intents (Cisco IOS-XR + Nokia SR-OS + Juniper
  Junos) + SHACL safety constraints (e.g. "cannot remove last SR policy on a
  customer-carrying link") + sim grader validates SR commands + snapshot/restore
  captures SR policy state. Critical-path owner: main chat. Deep owner: side
  chat A.
- **SR critical-path landings (2026-06-01, main chat):**
  - `src/napi/intent_catalogue.yaml`: 4 SR intents added — `apply_sr_policy`,
    `remove_sr_policy`, `change_flex_algo_membership`, `re_signal_sr_path`.
    Vendors restricted to `[cisco_iosxr, nokia_sros, juniper_junos]` per
    mature SR support. Each intent declares params + preconditions +
    postconditions + reversal pairing. `reversal_map` extended with the
    `apply_sr_policy ↔ remove_sr_policy` pair.
  - `tests/napi/test_catalogue_and_renderer.py:test_catalogue_loads_intents`
    updated from pinned-20 to pinned-24 + new `assert` that the 4 SR IDs are
    present. **9/9 catalogue tests pass** post-change.
- **SR deep-work landings (2026-06-01, side chat A):**
  - SHACL safety constraints for the 4 SR intents pre-staged in
    `src/napi/safety/constraints.yaml` + 10 helper-function signatures
    documented inline for main-chat wiring in `src/napi/safety/functions.py`
    (Iter 6 deep-SR step) — **bodies LANDED Iter 6.8** (`src/napi/safety/
    functions.py` carries all 10; 17/17 tests).
  - Per-vendor command templates for the 4 SR intents — **LANDED**:
    `src/napi/templates/cisco_iosxr.yaml:205-247` +
    `src/napi/templates/nokia_sros.yaml` +
    `src/napi/templates/juniper_junos.yaml`. 4 SR intents × 3 vendors =
    12 templates verified on disk.
- **Iter 5 deep follow-up — real code gaps still pending (2026-06-01 audit):**
  1. **Sim grader SR command validation** — `src/sim/scenarios/grader.py`
     has zero SR / FlexAlgo grammar handling. The grader is the gate
     between NAPI's rendered commands and the sim's device state
     mutation; without SR awareness, executing an `apply_sr_policy` plan
     against a Cisco IOS-XR device in the sim grades as INVALID even when
     the rendered commands are correct. Owner: main chat.
  2. **Snapshot/restore SR-policy state capture** — `src/napi/snapshots/
     store.py` does NOT include SR-policy state in its per-device
     snapshot payload. A rollback after `apply_sr_policy` therefore
     restores the device's other config but silently loses the SR
     policy that was in flight, breaking the F4.6 reversal guarantee.
     Owner: main chat.
  3. **Vendor `.py` registries don't load `*_sr_grammar.yaml`** —
     Side A landed `src/sim/vendors/{cisco_iosxr,nokia_sros,
     juniper_junos}_sr_grammar.yaml` on 2026-06-01 (26 + 24 + 22
     commands). The matching `src/sim/vendors/<vendor>.py`
     `command_grammar` registries still don't read those YAMLs, so the
     sim accepts/rejects SR commands the same way it did pre-retrofit.
     Wire each vendor module's grammar loader to merge the SR YAML into
     its registry at startup. Owner: main chat.
- Iter 5 status: **complete** for the original 20 intents + SR critical-path;
  the 3 gaps above are deep-SR finishing work that doesn't block Iter 6/7/8/9
  (verified — all four iters land green without them). They DO block any
  end-to-end test that injects an SR fault → agent recommends an SR
  intent → operator approves → executor + snapshot/restore → twin
  reconverge. Pick up alongside Iter 10 algorithm work or as a focused
  follow-up week.
- Done — static data layer (side chat, 2026-05-28):
  - `src/napi/intent_catalogue.yaml` — 20 intents
  - `src/napi/safety/constraints.yaml` — 20 constraint sets
  - `src/napi/safety/universal.yaml` — universal blocked-by clauses
  - `src/napi/templates/{cisco_iosxe,cisco_iosxr,nokia_sros,juniper_junos,huawei_vrp,ericsson}.yaml`
  - `src/verdict_oracle/aliases.yaml`
- Done — runtime layer (main chat, 2026-05-28):
  - `src/napi/catalogue.py` — Pydantic catalogue loader (validates 20
    intents + 12 reversal pairs)
  - `src/napi/templates/__init__.py` — per-vendor template loader
  - `src/napi/renderer.py` — sandboxed Jinja2 with render-time unit
    conversions (e.g. `half_life_sec → half_life_min`)
  - `src/napi/safety/{evaluator,expr,functions}.py` — safe AST-walker
    DSL (no `eval`), 20 constraint sets + universal clauses, override
    semantics
  - `src/napi/snapshots/{__init__,store}.py` — Postgres-backed
    `napi_snapshots` with **full device state** (per Iter 5 decision
    #7): all interfaces, BGP/OSPF/ISIS neighbours, counters,
    twin+sim merge
  - `src/napi/drivers/{base,sim_driver,netmiko_driver,ncclient_driver,gnmi_driver}.py`
    — `sim_driver` real, real-device drivers raise `NotImplementedError`
    per Iter 5 decision #8
  - `src/napi/plans/{model,token,store}.py` — Plan dataclass + state
    machine + bcrypt-hashed approval tokens (per Iter 5 decision #2)
    + Postgres `plans` table writer with atomic state transitions
  - `src/napi/confirm/twin_poll.py` — confirmation poller that walks
    each intent's postconditions against the Twin's device snapshot
    (per Iter 5 decision #4: NetoAI closed-loop)
  - `src/napi/executor.py` — full execute flow: safety re-check →
    snapshot → driver → confirm → CONFIRMED / ROLLED_BACK with
    snapshot restore on driver reject or confirmation timeout
  - `src/napi/routes/{intents,plans,snapshots,tmf640}.py` + main
    wiring — endpoints: `/napi/intents`, `/napi/render`, `/napi/dry-run`,
    `/napi/plans`, `/napi/plans/{id}/approve|deny`, `/napi/execute`,
    `/napi/confirm/{id}`, `/napi/snapshot/{device}`,
    `/napi/snapshots/{device}`, `/napi/snapshot/{id}`,
    `/napi/restore/{id}`, `/tmf640/serviceActivationConfiguration/v4/service`
  - `src/sim/scenarios/grader.py` + real `/sim/remediate` + dry-run —
    strict vendor-grammar + intent-sequence verification with state
    mutations on success (per Iter 5 decision #3)
  - `src/verdict_oracle/canonicalisation.py` — loads `aliases.yaml`;
    hostname / interface / category / intent canonicalisation
  - `src/verdict_oracle/scorer.py` — 4-field scorer with intent
    equivalence; verdicts: MATCH / PARTIAL_MATCH / MISMATCH /
    UNVERIFIED / HUMAN_APPROVED
  - `src/verdict_oracle/store.py` + `src/verdict_oracle/main.py` —
    real Oracle process at port 8106 with `/verdict/tickets` +
    `/verdict/{situation_id}` + `/verdict/{ticket_id}/score`,
    X-Judge-Key gated
  - `src/sim/verdict_emitter.py` — sim-side ticket emitter, fail-soft
    when `JUDGE_ENABLED=false` or Oracle unreachable
  - 35 napi tests passing (catalogue + renderer + safety + token +
    sim grader + verdict oracle + **Nokia SR-OS render pair** +
    **snapshot/restore round-trip** added in 2026-05-28 reaudit)
- Iter 5 reaudit fillers (2026-05-28):
  - `tests/napi/test_catalogue_and_renderer.py::
    test_render_interface_reset_nokia_sros` — covers the second leg of
    the Iter 5 exit criterion "Same intent on Cisco device produces
    correct IOS-XE commands / Nokia device produces correct SR-OS
    commands"; verifies the MD-CLI `admin-state disable / enable` +
    explicit `commit` flow
  - `tests/napi/test_snapshot_round_trip.py` — 4 tests covering the
    Iter 5 exit criterion "Backup-restore round-trips a config without
    state loss": capture, mutate via `apply_sync`, restore, verify
    pre-mutation state == post-restore state; comprehensive payload
    shape check; list ordering for rollback flows; `napi_snapshots`
    table self-bootstrap
  - `tests/napi/conftest.py` — `WindowsSelectorEventLoopPolicy` set at
    import time so psycopg async pool can open on Windows hosts
- Blocked-on (acknowledged carry-overs; not gaps):
  1. **`/approval/*` endpoints in Agents process** — Iter 5 ships
     plan approval via `POST /napi/plans/{id}/approve|deny` on NAPI
     directly; the Agents-side `/approval/*` surface lands in Iter 6
     alongside agent event-bus.
  2. **TMF-640 multi-device atomic orchestration** — Iter 5 ships
     thin proxy (each intent surfaces as an individual plan); full
     saga / two-phase orchestration deferred to Iter 6+.
  3. **Audit-chain hash entries** — Iter 5 writes plan + execution
     to `plans` + `napi_actions` rows + loguru structured logs.
     Hash-chained `audit_chain` entries (`NAPI_EXECUTED`, etc.) land
     in Iter 6 alongside `src/agents/audit/chain.py` and reference
     the row ids written here.
- **Binding constraint inherited to Iter 8 (Operator Console)**:
  Verdict Oracle output is sim-only. The Operator Console MUST NOT
  expose any verdict data; only Sim Console reads from the Oracle.

---

## Iter 6 — Agents + Safety

- Owner: split (prompts done by side chat; runtime by main chat)
- Status: **complete 2026-06-01** — 126/126 tests across orchestrator +
  LLM layer + tools + agent pipelines + HITL routes + state machine +
  SHACL helpers + Postgres migration + service-class wiring
- **Iter 6 runtime landings (main chat, 2026-06-01):**
  - **6.0 orchestrator skeleton** —
    `src/agents/orchestrator/{bus,agent_base,dispatcher,registry}.py`.
    In-process EventBus with per-subscription `asyncio.Queue` + overflow
    drop → `EVENT_DROPPED` audit. `Agent` ABC + `AgentState` (with **D5
    `scope_devices` field**) + `AgentResult` (with **D7
    `markdown_response` field**). `dispatch()` wraps every agent run in
    `AGENT_STARTED` / `AGENT_COMPLETED` / `AGENT_TIMEOUT` / `AGENT_FAILED`
    /escalation audit rows. 12 tests.
  - **6.1 LLM layer** — `src/agents/llm/{client,loop,schema,
    markdown_validator}.py`. httpx-based LiteLLM client; **D8
    `ReasoningMode` ∈ {concise, explainable}** → per-mode model alias;
    full tool-call loop with `LLM_CALL` + `TOOL_CALL` audit per round +
    `ToolLoopExhausted` / `UnknownToolError`; **D7 Markdown validator**
    inspects per-section drill-down + Final Verdict block. Module
    renamed `tool_loop.py` → `loop.py` to avoid Python import shadowing
    with the exported `tool_loop` function. 12 tests.
  - **6.2 tool wrappers** —
    `src/agents/tools/{twin,napi,wiki,rag}_tools.py` +
    `_clients.py`. 8 twin tools + 4 napi tools + wiki/rag Iter 7
    stubs. **D5 scope_devices enforced as hard filter** on every tool;
    out-of-scope inputs still receive **D6 Levenshtein-≤2 fuzzy
    suggestions** ("did you mean edge-par?"). **routing_mode +
    flex_algo_id pass-through** on path queries. 14 tests.
  - **6.3 A5+A6 Postgres migration (`0003_service_class_and_path`)** —
    adds `services.service_class TEXT` (with 7-value CHECK enum from
    `data/service_classes.yaml`), `sensitivity_profile JSONB`, and
    `service_path TEXT[]` (interface-level hops alongside the existing
    hostname-level `primary_path`). Applied cleanly against the local
    Postgres.
  - **6.4 BSS generator wires service-class taxonomy** —
    `src/sim/bss/service_classes.py` (new) loads
    `data/service_classes.yaml` once per process; `_TYPE_TO_CLASS`
    maps every sim `ServiceType` → an A5 enum value. `Service`
    dataclass + generator populate `service_class` +
    `sensitivity_profile` + interface-level `service_path` on every
    Service. 6 new tests + 9/9 existing BSS regression green.
  - **6.5 7 LangGraph agent pipelines** —
    `src/agents/{troubleshooting,prediction,capacity,config_mgmt,
    customer_ops,planning,wiki_maintainer}/agent.py`, each subclassing
    a new `src/agents/_base_agent.py:BaseLLMAgent`. Every agent loads
    its `prompts/<name>/v1.md` + `v1_schema.json`, binds tools, runs
    the tool loop, emits `DIAGNOSIS_EMITTED` + `DIAGNOSIS_VALIDATED`
    audit rows. **CustomerOpsAgent.post_validate** enforces the
    **A9 `impact_severity` enum** (derived from per-class latency/loss
    thresholds when LLM omits) + **D11 `sla_renegotiation_proposals`
    null→[] normalisation**. `src/agents/__init__.py:bootstrap_agents()`
    registers all seven on the singleton bus. 9 new tests.
  - **6.6 audit chain** — already landed earlier; `src/agents/audit/
    __init__.py` now surfaces `get_writer` + `AuditEvent` at package
    root for clean lazy-binding from the bus.
  - **6.7 HITL gate + state-machine extensions** —
    `src/ingest/state_machine.py` gains
    `on_agent_completed`/`on_plan_proposed`/`on_approval_granted`/
    `on_approval_denied`/`on_executing` transition methods.
    **NF7.4 honoured**: LOW confidence → ESCALATED (never auto-execute).
    New `src/agents/approval/routes.py` exposes
    `POST /approval/{grant,deny,request}` — forwards to NAPI's
    plan-state endpoints + audits `APPROVAL_GRANTED` +
    `HUMAN_APPROVAL` (grant) or `APPROVAL_DENIED` (deny) + publishes
    `plan.approved` / `plan.denied` / `plan.proposed` on the bus.
    `src/agents/main.py` now boots the bus + bootstraps 7 agents in
    a custom lifespan (via the new `lifespan` param on
    `src.common.app_factory.create_app`). 11 new tests.
  - **6.8 SHACL safety helper bodies** —
    `src/napi/safety/functions.py` gains the 10 SR/FlexAlgo helpers
    Side A pre-staged signatures for in `constraints.yaml`:
    `all_sids_resolvable`, `sid_collision_detected`,
    `flex_algo_member_count`, `sr_policies_using_flex_algo`,
    `creates_alt_path_via_other_algo`,
    `sr_policy_carries_customer_service`,
    `sr_policy_is_last_path_for_service`,
    `revenue_at_risk_for_policy`, `sr_policy_candidate_path_count`,
    `sr_policy_backup_state`. Pattern matches existing helpers —
    reads from pre-bound context, fail-closed defaults. 17 new tests.
- Inherited from Iter 3 reaudit: real Situation promotion logic lands
  here — the stub in `src/ingest/state_machine.py` (primacy/count/age
  thresholds) gets replaced with Troubleshooting-Agent-driven
  enrichment + confidence-gated promotion per
  `06-confidence_numeric_scoring.md`. **Done** — state machine now
  exposes `on_agent_completed(situation, confidence, agent_name, run_id)`
  which transitions ENRICHING → PROMOTED (HIGH/MEDIUM) or ESCALATED
  (LOW). The threshold-based `_maybe_promote` remains as a fail-safe
  when agents are down.
- **Iter 10 backlog (Side B 2026-06-01 flagged)**: aggregate
  `/twin/topology/links` endpoint to replace the per-device fan-out
  the Map tab does today. Adds to Iter 10 backlog.
- **Iter 5 deep-work follow-up still pending** (Side A 2026-06-01
  delivered SR vendor grammar YAMLs in
  `src/sim/vendors/{cisco_iosxr,nokia_sros,juniper_junos}_sr_grammar.yaml`):
  wire those into the vendor `.py` classes' grammar registries during
  Iter 5 deep work. Touch point: `src/sim/vendors/<vendor>.py` grammar
  load function — extend to read the `*_sr_grammar.yaml` alongside the
  existing grammar table.
- Done — prompt layer (side chat, 2026-05-28):
  - `prompts/troubleshooting/{v1.md, v1_examples.md, v1_schema.json}`
  - `prompts/prediction/{v1.md, v1_examples.md, v1_schema.json}`
  - `prompts/capacity/{v1.md, v1_examples.md, v1_schema.json}`
  - `prompts/config_mgmt/{v1.md, v1_examples.md, v1_schema.json}`
  - `prompts/customer_ops/{v1.md, v1_examples.md, v1_schema.json}`
  - `prompts/planning/{v1.md, v1_examples.md, v1_schema.json}`
  - `prompts/wiki_maintainer/{v1.md, v1_examples.md, v1_schema.json}`
  - 7 agents × 3 files = 21 files total
- Blocked-on — runtime layer (main chat):
  - Iter 4 (twin tools) — **UNBLOCKED 2026-06-01** post-SR critical-path landing
  - Iter 5 NAPI runtime (tools) — **UNBLOCKED 2026-06-01** post-SR intent-schema landing
- Remaining (runtime):
  - `src/agents/orchestrator.py` — event bus, agent dispatch
  - `src/agents/llm/{client,tool_loop,schema}.py` — LiteLLM wrapper, JSON tool loop, schema validators
  - `src/agents/tools/{twin_tools,napi_tools,wiki_tools,rag_tools}.py`
  - `src/agents/<agent>/{agent,graph,nodes}.py` per LangGraph pipeline (7 agents)
  - `src/agents/audit/{chain,verifier,events}.py` — hash-chained writer + verifier
  - HITL approval gate wiring
- **NetoAI-parity cheap fold-ins (2026-06-01) — must land alongside Iter 6 runtime, NOT deferred to Iter 12.** Each one costs more if retrofitted later because it touches the agent + tool wrappers being written here for the first time. Item IDs from `Neto Ai_Demo/netoai_parity_gaps.md`.
  - **A5 service_class wiring** — side chat A delivered taxonomy doc + `data/service_classes.yaml` (7 classes, RFC 4594 / 3GPP TS 23.501 / ITU-T Y.1541 cited). Main chat to: (a) load the YAML in `src/sim/bss_generator.py` and assign each Service a `service_class` + `sensitivity_profile`; (b) extend Postgres `services` schema with the new column (new migration); (c) twin reads expose `service_class` on `/tmf638/...` + `/twin/services/*`; (d) include in Customer Ops + Planning agent prompt context.
  - **A6 service_path persistence** — store the ordered interface list a service traverses on every Service row; refresh on topology change. Used by Customer Ops Agent + the Iter 10 sellable-bandwidth solver.
  - **A9 impact_severity enum** — side chat A added `impacted_customers[*].impact_severity ∈ {high, medium, low}` to `prompts/customer_ops/v1_schema.json`. Main chat wires the runtime output structure in `src/agents/customer_ops/` to populate the enum from per-service-class rules (Iter 10 B6 — but the enum field must land here in Iter 6 schema-wise).
  - **D5 scope_devices through-line** — every agent input schema accepts `scope_devices: list[hostname]`; every twin/napi/wiki/rag tool call honours it as a hard filter. Adding later means refactoring every tool wrapper.
  - **D6 typo / device-name fuzzy match** — `src/agents/tools/twin_tools.py` Levenshtein ≤2 fuzzy match on hostname lookups; if unmatched, search neighbours within edit distance + suggest correction. Without this, agents 404 on user typos instead of guiding ("Did you mean edge-fra?").
  - **D7 Markdown response template + validator** — side chat A added the "Response shape (MANDATORY)" section to `prompts/{planning,customer_ops,troubleshooting}/v1.md` + a `markdown_response` field in each schema. Main chat wires `src/agents/llm/markdown_validator.py` — rejects responses missing the per-section drill-down → Key Observations → Recommendations → Final Verdict block.
  - **D11 sla_renegotiation_proposal** — side chat A added the schema in customer_ops. Main chat wires the runtime structure in `src/agents/customer_ops/` so the Customer Ops Agent emits structured renegotiation proposals (service_id, current_target, suggested_target, justification) when SLA risk is detected.
  - **routing_mode through twin tools** — `src/agents/tools/twin_tools.py:path_query` accepts `routing_mode ∈ {isis, sr_policy, flex_algo}` + `flex_algo_id` and passes through to `store.shortest_path()` / `store.alternate_paths()`. Required so agents can answer "what happens if we follow the SR-imposed path vs the natural IGP?"
  - **SHACL helper function bodies** — side chat A pre-staged 10 helper-function signatures in `src/napi/safety/constraints.yaml` for the SR intents (`customer_services_riding_policy`, `policy_has_alternate_path`, etc.). Main chat fills the bodies in `src/napi/safety/functions.py` as part of Iter 6 safety-gate wiring.
- **Iter 6 exit criterion (revised 2026-06-01)**: in addition to the original criterion ("Troubleshooting Agent produces a diagnosis within 180 s of Situation promotion"), the agent's diagnosis response **must validate against the D7 Markdown template** (per-block + Final Verdict present) and **must carry `scope_devices` through every tool call** (verifiable via audit-chain replay).

---

## Iter 7 — Wiki + Retrieval

- Owner: split (content done by side chat; runtime by main chat)
- Status: **complete 2026-06-01** — runtime landed end-to-end (33 new tests
  green + 141 Iter 6/7 regression sweep; all six process /health endpoints
  return 200)
- **Iter 7 runtime landings (main chat, 2026-06-01):**
  - **7.0 Postgres pgvector migration 0004** (`20260601_0004_wiki_and_rag_embeddings.py`)
    — `CREATE EXTENSION vector` + `wiki_embeddings` + `rag_documents`
    tables with 768-dim VECTOR + IVF-flat cosine indexes (`lists=100`)
    + CHECK constraints on page_kind / source_type enums. Applied
    cleanly against live Postgres; both tables + extension verified.
  - **7.1 `scripts/seed_wiki.py`** — initialises `wiki-repo/` (bare),
    `wiki/` (working clone), copies every file from `wiki/default/`,
    commits as `wiki-maintainer <agent@netgraph.local>`, then embeds
    every `.md` (except `default/`, `_TEMPLATE.md`, `.gitkeep`) into
    pgvector. First run: **21 files copied + 1 commit + 18 pages
    embedded**. Idempotent on re-run.
  - **7.2 `scripts/audit_rag_licenses.py`** — front-matter + license
    sanity-check across `data/rag_sources/`. First run flagged 24
    findings, which side chat A then resolved on 2026-06-01.
  - **7.3 `scripts/ingest_rag_docs.py`** — heading-first chunker
    (CHUNK_MAX_CHARS=1500, CHUNK_MIN_CHARS=100), paragraph-aware
    sub-split for oversize sections, prepended page title for
    embedding context. `(source_path, chunk_index)` UNIQUE +
    `content_hash` short-circuit for idempotent re-ingest. First
    run: **196 chunks across 34 files inserted**.
  - **7.4 T-VEC client wrapper** — `src/agents/embeddings/tvec.py`.
    Dual-backend: real `sentence-transformers` (NetoAI/T-VEC) when
    `EMBEDDING_BACKEND=tvec` env is set, otherwise a deterministic
    SHA-512-derived pseudo-embedder. Both produce 768-dim
    L2-normalised vectors so cosine works either way. Tests run
    on the pseudo backend; production lifts to real T-VEC via env.
    The early NaN-from-IEEE-754 pitfall fixed by mapping unsigned
    64-bit integers to [-1, 1) before normalising.
  - **7.5 `/wiki/retrieve` + `/rag/retrieve`** — `src/agents/wiki/
    {retrieval.py,routes.py}`. Cosine `<=>` over pgvector; SQL WHERE
    filters applied **before** vector ranking so the IVF index can
    still help. RAG content trimmed to 800 chars for the LLM context
    budget. `src/agents/tools/wiki_tools.py` + `rag_tools.py` stubs
    replaced with real in-process calls (no HTTP round-trip — same
    process as the route).
  - **7.6 Wiki Maintainer Agent body** —
    `src/agents/wiki_maintainer/{promotion.py,writer.py,agent.py}`.
    F7.3 promotion gate evaluator (status CLOSED + confidence HIGH +
    verdict ∈ {MATCH, HUMAN_APPROVED} + all NAPI actions VALID +
    twin reconverged + rollback_count == 0 + safety_override_count
    == 0). Tier transitions: `provisional → verified` at
    `reconfirmation_count ≥ 3`; golden = operator-only (never auto).
    Decay: [0.7, 0.9) → demote, ≥ 0.9 → archive; golden never decays.
    `prefetch` runs the gate; `post_validate` writes pages +
    `commit_pages` + audits `WIKI_COMMITTED` + `WIKI_PROMOTED` +
    `refresh_embeddings` (re-embed touched pages so retrieval
    reflects the new state without waiting for the weekly lint).
    16 tests cover the gate + tier matrix.
  - **7.7 Weekly lint pass** —
    `src/agents/wiki_maintainer/lint.py` implements all 8 rules from
    `07-wiki_spec.md § lint-rules.md` (contradictions, orphans,
    stale claims, schema violations, broken links, stale-pattern
    age check, duplicate situation_id, verified-under-threshold).
    Auto-remediation matrix: archive orphan situations > 180 days,
    rewrite front-matter tier on decay demotion / archive,
    findings-only for the other rules. Appends per-week findings to
    `wiki/meta/failures-log.md`. **Scheduler**:
    `src/agents/orchestrator/scheduler.py` emits `tick.5min` (every
    5 minutes — wakes Alarm Prediction + Capacity Mgmt + Config
    Mgmt) and `tick.weekly` (next Sunday 02:00 UTC — wakes Wiki
    Maintainer lint pass). Wired into the agents-process lifespan.
    Wiki Maintainer `topics` extended to `(situation.closed,
    tick.weekly)`; `run()` overload short-circuits the LLM on
    `tick.weekly` and runs the deterministic lint instead.
  - **7.8 agent-run + audit endpoints** —
    `src/agents/runs/routes.py` exposes `GET /agents/audit/verify`
    (F8.2 chain integrity check), `GET /agents/audit/events` (F8.3
    paginated timeline with situation_id/agent/event_type/actor
    filters + before_seq cursor), `GET /agents/runs` (per-run summary
    derived from audit chain GROUP BY run_id; ok/timeout/error/
    in_flight status), `GET /agents/runs/{run_id}` (full event
    timeline + token + tool-call rollup). **Unblocks Side B's
    Diagnostics + Audit + Trust panel live wiring.** 9 tests cover
    paginated reads + chain-tamper detection + status filtering.
- All retrieval is live: `/wiki/retrieve` returns hits from the 18
  embedded seed pages; `/rag/retrieve` returns from the 196 ingested
  reference chunks. Iter 7 exit criterion met.
- Done — content layer (side chat, 2026-05-28):
  - `wiki/default/` — 5 meta files + 10 runbooks + 6 empty subdirs with `.gitkeep`
  - `data/rag_sources/` — LICENSE.md, 10 runbooks, 7 RFC summaries, 6 vendor docs, 4 SOPs, 4 CVE advisories (count corrected 2026-06-01 — was "8 RFC summaries" per the AUDIT.md cross-check)
  - 47 markdown files total (4 + 7 + 10 + 4 + 6 + LICENSE + AUDIT under `data/rag_sources/` = 33; `wiki/default/` 5 meta + 10 runbooks + 3 v1 templates = 18; minus the `.gitkeep` placeholders; sum recomputed during the 2026-06-01 audit)
- Blocked-on — runtime layer (main chat):
  - Postgres pgvector migration `006_wiki_embeddings.py` (Iter 0 / Iter 7)
  - T-VEC client setup
  - `src/agents/wiki_maintainer/` — depends on Iter 6 audit chain + agent process scaffold
  - Situation closure event hooks (Iter 3)
- Remaining:
  - `scripts/seed_wiki.py` — copy `wiki/default/` → wiki submodule, initial commit
  - `scripts/ingest_rag_docs.py` — chunk + embed + upsert to pgvector
  - `scripts/audit_rag_licenses.py`
  - Wiki Maintainer Agent code
  - Promotion algorithm + pattern matching
  - Three-tier confidence flow
  - `/wiki/retrieve` endpoint
  - Weekly lint pass scheduler
- **NetoAI-parity fold-ins (2026-06-01) — light touches only:**
  - **SR runbooks** — side chat A delivered 3 new runbooks
    (`wiki/default/runbooks/sr_policy_outage_response.md`,
    `flex_algo_plane_recovery.md`, `sid_collision_diagnostic.md`). Main chat
    `scripts/seed_wiki.py` automatically picks these up — no extra wiring.
  - **Service-class taxonomy doc** — side chat A delivered
    `docs_netgraph/01-service_classes.md`. Cross-link from
    `wiki/default/meta/` index so retrieval can surface it.
  - No NetoAI parity work touches the promotion algorithm or three-tier
    confidence flow — those stay as designed.

---

## Iter 8 — Operator Console (port 3030)

- Owner: main chat
- Status: **complete 2026-06-01** — scaffold + all 8 functional tabs LIVE
  (Operations / Map / Agents / Predictive / Diagnostics / What-If / Audit /
  Customer Ops) + Health + chat-pane scaffold + persistent ApprovalBanner;
  HITL Approve/Deny flow LIVE against `/approval/{grant,deny}`;
  F6.10 Wiki browser embedded in Diagnostics; F6.11 session-cookie auth
  bridge in `src/common/auth.py` (WebSockets reachable from the browser);
  shared `ui/shared/topology/` package extracted (operator + future sim
  re-target from one source). Trust panel ships with 1 LIVE signal
  (audit-chain integrity via `/agents/audit/verify`) + 5 mocked until
  Iter 14. Side-B coordination flag on App.tsx resolved 2026-06-01.
- Done — scaffold layer (main chat, observed 2026-05-28):
  - `ui/` (flat layout — operator console lives at the root of `ui/`, not under `ui/operator/`; see "Layout divergence" note below)
  - `ui/package.json` — `netgraph-operator-ui`, dev port 3030
  - `ui/vite.config.ts`, `tsconfig.json`, `tsconfig.node.json`, `tailwind.config.ts`, `postcss.config.cjs`, `index.html`
  - `ui/src/main.tsx`, `ui/src/App.tsx` (React Router + 9 tabs)
  - `ui/src/routes/{Operations,Map,Agents,Predictive,Diagnostics,WhatIf,Audit,CustomerOps,Health}.tsx` — all 9 routes stubbed
  - `ui/src/lib/{api.ts, ws.ts, types.ts}` — typed clients for ingest/twin/napi/agents/verdict; reconnecting WS multiplex
  - `ui/src/styles/theme.css` — dark theme, telecom-blue accent
- Blocked-on (per-route content):
  - Operations: ✅ unblocked + landed 2026-06-01 (side chat B)
  - Map: ✅ unblocked + landed 2026-06-01 (side chat B — Track 1.1; twin topology HTTP poll, WS deferred)
  - Diagnostics: ✅ shell + LIVE HITL Approve/Deny landed 2026-06-01 (side chat B); diagnosis/plan/safety/audit panels fixture-backed until Iter 7 ships `/agents/situations/{id}/diagnosis`
  - Audit: ✅ skeleton + verifier button landed 2026-06-01 (side chat B); falls back to fixture chain until Iter 7 ships `/agents/audit/{events,verify}`
  - Predictive: ✅ landed 2026-06-01 (side chat B); `/forecast/capacity` LIVE; `/agents/predictions` fixture until Iter 7.8
  - What-If: ✅ landed 2026-06-01 (side chat B); `POST /twin/what-if` LIVE; narration fixture until Iter 11/12
  - Customer Ops: ✅ landed 2026-06-01 (side chat B); TMF-629 + TMF-638 LIVE; impact_severity + sla_renegotiation derived locally until Iter 7.8 `/agents/runs?agent=customer_ops`
  - Agents: ✅ landed 2026-06-01 (side chat B); `/agents/health` LIVE; per-agent runs fixture until Iter 7.8 `/agents/runs`
- HITL approval banner: ✅ landed 2026-06-01 (side chat B); reads `/situations?status=AWAITING_APPROVAL`, routes Review → `/diagnostics/:id`
- Trust panel audit-chain integrity: ✅ flipped to LIVE 2026-06-01 (side chat B); POSTs `/agents/audit/verify` on open; other five signals remain `MOCK_TRUST` until Iter 14
- Remaining:
  - Per-tab content + WebSocket subscriptions per [10-ui_component_contracts.md](10-ui_component_contracts.md)
  - Topology canvas (shared component) per [08-design_plan.md](08-design_plan.md) § Map tab
  - HITL approval banner + approval flow (Diagnostics tab)
  - Audit chain verifier UI
- **NetoAI-parity Decision 3 — hybrid chat-pane shape (2026-06-01):**
  - **Iter 8 tabs stay** (Operations, Map, Agents, Predictive, Diagnostics, What-If, Audit, Customer Ops, Health) — they are the workflow surface. **NOT** rewritten chat-first.
  - **Persistent right-side `<ChatPane />`** on every tab — landed by side chat B 2026-06-01 as empty shell (`ui/src/components/chat/{ChatPane,ScopeChips,MarkdownBubble,PromptTiles,ChatInput}.tsx` + `ui/src/lib/chat_scope_store.ts` + `App.tsx` wiring; mock echo until Iter 12). ⚠️ **App.tsx coordination flag still open** — main chat reviews before next App.tsx edit.
  - **Per-tab scope auto-population rules** (carry into the chat-pane scope store as the operator works):
    | Tab | Auto-scope source |
    |---|---|
    | Operations | clicked Situation → its impacted device + customer + site |
    | Map | clicked / box-selected devices |
    | Diagnostics | drill-down situation + evidence-chain devices |
    | What-If | scenario subjects |
    | Customer Ops | customer + services + carrying devices |
    | Upgrade Roadmap (new, Iter 13) | clicked link |
  - **E10 Backbone Health & Upgrade Roadmap tab** (Iter 13) — surfaces the Iter 10 B10 aggregator. Net-new tab; not part of original 8.
  - **E11 Trust panel** — landed by side chat B 2026-06-01 as slide-out drawer inside ChatPane (`ui/src/components/trust/TrustPanel.tsx`). Six real-network signals per Decision 1 (NAPI confirmation pass rate, override rate, rollback rate, customer-impact prediction calibration, audit-chain integrity, model card). Uses exported `MOCK_TRUST` until Iter 14 wires `/agents/trust-metrics`.
  - **Operations tab live** — landed by side chat B 2026-06-01 against Iter 3 `/situations` (HTTP poll every 5 s; WS deferred until Iter 8 cookie-auth → inter-service key wiring); row click auto-scopes per the table above.
  - **Iter 13 work for main chat + side chat B** (to bring chat pane alive): D8 model picker + E6 Markdown bubble renderer + E9 streaming + E4 prompt tiles (per-tab variants) + E10 Upgrade Roadmap tab + E12 What-if narration renderer + E13 sellable-bandwidth verdict + E15 customer-impact table. See § Iter 13 below.

---

## Iter 9 — Sim Console (port 3001)

- Owner: split (scaffold + runtime content done by side chat; main chat
  closed out the backend gaps 2026-06-01)
- Status: **complete 2026-06-01** — sim UI runtime (sim chat) +
  six backend gaps closed (main chat). **Iter 9 main-chat backend
  landings (2026-06-01):**
  - **9.1 multi-fault per device** — `src/sim/scenarios/engine.py`
    `_active` re-keyed to `(hostname, fault_id)`; `Device.
    _Device__active_fault` changed to `list[_ActiveFault]`; `clear()`
    accepts optional `fault_id` (clears one) or omitted (clears all);
    `FaultAlreadyActive` only raised on exact-duplicate `(host, fault_id)`.
    Two new tests verify distinct fault_ids coexist + specific clear
    leaves others intact.
  - **9.2 scenarios runner + REST** —
    `src/sim/scenarios/runner.py` (new) implements all 10 selector kinds
    + per-step `duration_seconds` auto-clear + deterministic per-run RNG;
    `src/sim/routes/scenario_runs.py` (new) exposes GET `/sim/scenarios`,
    GET `/sim/scenarios/{id}`, POST `/sim/scenarios/{id}/run`, GET
    `/sim/scenarios/runs`, GET `/sim/scenarios/runs/active`, GET
    `/sim/scenarios/runs/{run_id}`, POST
    `/sim/scenarios/runs/{run_id}/cancel`. Route order intentional —
    `/runs*` registered before `/{scenario_id}` so FastAPI doesn't
    capture "runs" as a scenario id.
  - **9.3 `/sim/faults/active` gating** — now requires
    `X-Inter-Service-Key` header (`Header(default=None)` → 403 on
    missing/mismatch). Sim Console UI keeps access via the same header
    it uses everywhere; Operator UI cannot read it.
  - **9.4 snapshot-on-connect frame** — `src/sim/internal_truth.py:
    internal_truth_stream` builds a `_snapshot_frames()` reply from
    `engine.active_faults()` and ships it before entering the live
    drain loop. Each replay frame carries `_replay: true` so UIs can
    distinguish history from live.
  - **9.5 `POST /sim/faults/preview`** — server-side render of
    per-vendor syslog + SNMP templates from the catalogue's
    `spec.syslog_templates` + `spec.snmp_oids`. Severity + template
    tables read off the parent `Fault` node (not `PrimaryAlarm`).
  - **9.6 `InjectRequest.duration_seconds`** — accepts an optional
    `float | None` field; when set, schedules an async auto-clear of
    the specific `(hostname, fault_id)` after `duration_seconds` via
    `_schedule_auto_clear`. Default `None` defers to the catalogue's
    `recovery_cascade` timing.
  - **Tests**: `tests/sim/test_iter9_routes.py` 11/11 green
    (multi-fault, 9.3 gating, preview, runner list/get/run, duration
    auto-clear via direct asyncio test). `tests/sim/
    test_scenario_engine.py` 14/14 green (3 multi-fault adaptations).
- Done — scaffold layer (side chat, 2026-05-28):
- Done — scaffold layer (side chat, 2026-05-28):
  - `ui/sim/package.json` — `netgraph-sim-ui`, dev port 3001; cytoscape +
    react-cytoscapejs added for the topology canvas
  - `ui/sim/vite.config.ts`, `tsconfig.json`, `tsconfig.node.json`, `tailwind.config.ts`, `postcss.config.cjs`, `index.html` (with `sim-watermark` body class)
  - `ui/sim/src/main.tsx`, `ui/sim/src/App.tsx` — React Router + 5 tabs + live SimHealthStrip
  - `ui/sim/src/routes/{Topology,Faults,Telemetry,Bss,Reset}.tsx` — wired routes
  - `ui/sim/src/lib/api.ts` — sim-only API client realigned to actual backend
    response envelopes; zero ingest/twin/napi/agents imports
  - `ui/sim/src/lib/ws.ts` — `subscribeInternalTruth` helper using
    `/sim/internal-truth/stream?key=…`
  - `ui/sim/src/lib/hooks.ts` — React Query hooks (sim info, fault catalogue,
    active faults with WS-driven invalidation, sites/devices/links, customers,
    customer services)
  - `ui/sim/src/styles/theme.css` — amber accent (`--accent-sim: #cc6600`), diagonal `SIM` watermark at 4% opacity
- Done — runtime content (side chat, 2026-05-28):
  - `components/canvas/TopologyCanvas.tsx` — Cytoscape geo-anchored graph
    (lat/lon projection + per-site fanout); fault-state border colouring;
    click → select; right-click → context menu; hover hooks; pan/zoom.
    Written to be portable to `ui/shared/` once layout divergence is resolved.
  - `components/canvas/ContextMenu.tsx` — right-click "Inject fault here" with
    applicability-filtered catalogue subset
  - `components/canvas/DeviceSidePanel.tsx` — raw sim state + active faults
    list + "Inject fault here" CTA
  - `components/faults/FaultInjectForm.tsx` — catalogue picker, applicability-
    filtered device dropdown, inline + modal modes; uses
    `POST /sim/faults/inject`
  - `components/faults/ActiveFaultsTable.tsx` — per-row Clear via
    `POST /sim/faults/clear` (clear-by-hostname)
  - `components/faults/ScenarioRunner.tsx` — client-side step runner using
    `setTimeout` + per-step `/sim/faults/inject` calls (no backend chained
    endpoint exists)
  - `routes/Topology.tsx` — canvas + side panel + right-click flow
  - `routes/Faults.tsx` — inline form + active-faults table + scenario runner
  - `routes/Telemetry.tsx` — virtualised live tail over
    `/sim/internal-truth/stream` (proxy until per-protocol tails ship)
  - `routes/Bss.tsx` — customers list + services side panel
  - `routes/Reset.tsx` — confirmation modals for clear-all + reset-sim;
    scenario replay; regenerate-topology-with-custom-seed slot disabled
  - `App.tsx` — health strip wired to `/sim/info` + active fault count
- Done — round-3 (side chat, 2026-05-28):
  - `lib/active_faults_store.ts` — HTTP bootstrap removed; the store is
    now **pure WS**. `getActiveFaults` deleted from `lib/api.ts`. The bar
    flashes "Active faults · 0" on connect and populates as
    `fault.injected` / `fault.cleared` frames arrive. Tradeoff: a UI
    opened while injections are already in flight will not see them
    until a snapshot-on-connect frame is added backend-side.
  - `routes/Reset.tsx` — "Clear all active faults" now reads the
    zustand store snapshot instead of refetching over HTTP. Sim Console
    no longer touches `/sim/faults/active` at all.
  - `data/scenarios/` — 8 seed scenarios per `02-scenarios_catalogue.md`:
    `fiber_cut_single`, `fiber_cut_then_bgp_flap`,
    `bgp_flap_then_dampening`, `weather_takes_site`,
    `amf_overload_with_n3_drops`, `mac_flap_storm_l2`,
    `mpls_tunnel_loss_with_backup_swap`, `regional_isp_outage_simulated`.
    All `fault_id`s validated against the existing catalogue; all targets
    use selectors (`by_self`, `by_random_in_site`, `by_role_in_region`,
    `by_random_global`) — zero hardcoded hostnames.
  - `src/sim/scenarios/scenario_schema.py` — Pydantic v2 models for
    `Selector`, `Step`, `DefaultTarget`, `Scenario`; scope-vs-selector
    legality enforced at validation; cross-step references (`by_neighbour`,
    `by_link_endpoint`) checked for ordering. `load_scenarios(Path)` reads
    every YAML under the dir, logs + skips bad files, returns
    `{id: Scenario}`. Data layer only — runner (engine + REST endpoints)
    remains an Iter 9 backend deliverable for main chat.
  - `components/faults/FaultPreview.tsx` + Preview button on the inject
    form — client-side preview from the catalogue entry's `primary_alarm`,
    severity, urgency, intent, applicability + description. Stops at
    catalogue metadata; full per-vendor syslog/SNMP rendering lands when
    backend ships `POST /sim/faults/preview`.
- Done — round-2 (side chat, 2026-05-28):
  - `lib/active_faults_store.ts` — zustand store driven by internal-truth WS;
    bootstrap snapshot via one-shot `/sim/faults/active` fetch, then
    pure WS deltas. Removes the 3-second REST polling loop. **(Round 3
    above replaces the bootstrap fetch with pure WS.)**
  - `components/faults/ActiveFaultsBar.tsx` — sim-only header bar showing
    every active fault (`fault_id @ device · interface · age`). Visible on
    every tab. Updates in real time without polling.
  - Pulse animation: cytoscape `setInterval` toggling `overlay-padding` +
    `overlay-opacity` on `node[fault_severity]` once per ~700 ms. Matches
    00-implementation_plan.md:238 "active faults pulse-ringed".
  - Telemetry tab list virtualised via `@tanstack/react-virtual`; cap raised
    from 500 to 5 000 frames.
  - `.eslintrc.cjs` — `no-restricted-syntax` on `lib/{api,ws,active_faults_store}.ts`
    banning operator-side host/path/constant literals. ESLint pinned to 8.x
    for legacy-config compatibility.
  - `vite.config.ts` + `scripts/check_sim_bundle.mjs` — `rollup-plugin-visualizer`
    emits `dist/bundle-report.html`; the check script greps `dist/` for
    forbidden ingest/twin/napi/agents/oracle references and exits non-zero
    on hit. `npm run verify` runs typecheck → lint → build → bundle check.
  - `docs_netgraph/02-scenarios_catalogue.md` — new authoritative doc for
    chained scenarios. Scope levels (`device` / `site` / `city` / `region` /
    `global`), selector vocabulary (no hardcoded hostnames), step shape,
    runner semantics, eight seed scenarios, Iter 1/2/3 impact analysis.
    Cross-referenced from `08-design_plan.md` and `09-api_reference.md`.
- Open contradictions vs spec (existing code wins; spec to be reconciled):
  1. **CLOSED** — `/sim/topology/manifest` references purged: the original
     scaffold's `getTopologyManifest()` was deleted from `lib/api.ts` in
     round 1, the UI uses `/sim/info` instead, and a project-wide grep
     confirms no other doc or source references the endpoint.
     `00-file_structure.md:348` and `01-topology_algorithms.md:326` refer
     to a generated `topology_manifest.json` artifact, which is unrelated.
  2. `InjectRequest` accepts only `{fault_id, target_hostname, target_interface}`;
     the `notes` field in the design-plan ASCII mock is **dropped** per user
     direction. `duration_seconds` is still missing from the backend
     `InjectRequest` shape; UI relies on the catalogue's `recovery_cascade`
     timing instead.
  3. **Multi-fault-per-device — design decision recorded (see § below).**
     Today's behaviour (single fault per device, 409 on duplicate) is the
     v1 limitation; the multi-fault model is the target. UI dedup in
     `active_faults_store.ts` reflects the current single-fault contract
     and carries an inline TODO for the stacked-fault rewrite.
  4. Telemetry tab is sim-side observability for the lab manager — **not** a
     mirror of any NetoAI / ViNG operator surface. Real per-protocol tails
     (syslog / SNMP / gNMI) need a backend fan-out endpoint that does not
     exist yet; UI subscribes to `/sim/internal-truth/stream` `alarm.emitted`
     frames as the visible proxy until then.
  5. BSS tickets (TMF-676) + notifications endpoints **deliberately
     deferred** — they are populated at runtime by the Customer Ops Agent
     in Iter 6 (per `01-bss_generator.md:253-254` and `04-data_model.md:136`).
     Until that agent runs, the underlying tables are empty. Sim BSS tab
     shows customers + services only; tickets/notifications panes land
     when Iter 6 ships and the read endpoints are exposed.
  6. Audit-chain write on destructive sim actions is deferred — audit
     chain lands in Iter 6. `routes/Reset.tsx` carries an `iter-6` TODO
     marker pointing at `00-implementation_plan.md:242`.
  7. Scenario chain runner is client-side only today. Backend endpoint
     `POST /sim/scenarios/{id}/run` is specified in
     `02-scenarios_catalogue.md`. Data layer landed in round 3:
     `data/scenarios/` carries 8 seed YAMLs + `README.md`, and
     `src/sim/scenarios/scenario_schema.py` validates them via Pydantic.
     Remaining backend work for main chat: `runner.py` (selector
     resolver + step scheduler) + REST endpoints under
     `src/sim/routes/scenarios.py`. Once it ships, the UI swaps
     `DEMO_SCENARIOS` for `GET /sim/scenarios` and the inline runner
     in `ScenarioRunner.tsx` becomes thin (one POST + WS watch).
  8. `/sim/faults/active` cheat-channel gating: the WS half
     (`/sim/internal-truth/stream` with `?key=`) is enforced; the REST
     half is **still unprotected**. Round 3 closes the **client** side
     of this — Sim Console no longer calls the REST endpoint at all
     (`getActiveFaults` deleted, Reset reads zustand store). Remaining
     backend work for main chat: either gate `/sim/faults/active`
     behind the inter-service key or delete the route entirely. User
     direction: this view must be available to sim only.
- Design decision — **multi-fault-per-device** (recorded 2026-05-28):
  - Target behaviour: real networks regularly carry overlapping incidents
    on the same device (fiber cut + BGP flap + interface buffer drop). The
    sim should model this. The ingest correlator already groups alarms by
    graph-proximity cluster, so multi-fault alarms on the same device
    naturally produce **one Situation** with multiple alarm rows — no
    correlator change needed.
  - Engine change: drop the `FaultAlreadyActive` guard at
    [src/sim/scenarios/engine.py:152](src/sim/scenarios/engine.py#L152);
    re-key `_active` from `hostname → FaultInjection` to
    `(hostname, fault_id) → FaultInjection`. Clear semantics evolve to
    accept either `target_hostname` (clear all on device) or
    `(target_hostname, fault_id)` (clear specific). HTTP 409 becomes
    obsolete.
  - Iter-by-Iter impact: **Iter 1** (engine + clear semantics, ~30 lines).
    **Iter 2** (no impact — catalogue is fault-keyed). **Iter 3** (no
    correlator change; add regression test pinning multi-fault → one
    Situation with multiple alarms).
  - Owner: main chat (engine is in `src/sim/`). Side chat will adjust
    `active_faults_store.ts` dedup once the contract changes.
- Blocked-on:
  - Resolving open contradictions above (small backend additions per item).
  - Iter 6 audit chain for destructive-action logging.
- Remaining (runtime):
  - `npm install` in `ui/sim/` to pull cytoscape + react-cytoscapejs +
    @tanstack/react-virtual + rollup-plugin-visualizer + @typescript-eslint/*
    (node_modules not committed).
  - Run `npm run verify` once node_modules is populated.
  - **`ui/shared/` extraction deferred.** `00-implementation_plan.md:237`
    lists this as an Iter 9 deliverable; not done in this round. Required
    once the operator Map tab adopts the same canvas. Touches main chat's
    `ui/` tree, so coordinate before extracting.
- Remaining (backend — for main chat):
  - **Scenarios runner** — `src/sim/scenarios/runner.py` (loads YAMLs via
    `scenario_schema.load_scenarios`, resolves selectors against the live
    registry, schedules per-step injects through `ScenarioEngine.inject`)
    + new `/sim/scenarios{,/active,/<id>/run}` routes under
    `src/sim/routes/scenarios.py`.
  - **Multi-fault-per-device engine change** — `~30 lines in
    src/sim/scenarios/engine.py` per the design decision section above.
  - **`/sim/faults/active` deprecation or key-gating** — UI no longer
    calls it; pick one.
  - **Snapshot-on-connect for `/sim/internal-truth/stream`** — broadcast
    the current active-fault set as the first frame on a new subscription
    so freshly-opened UIs are not blank.
  - **`POST /sim/faults/preview`** — render full per-vendor syslog /
    SNMP / gNMI templates server-side for the Preview pane.
  - **`InjectRequest.duration_seconds`** — accept on the inject route so
    the UI form can carry it through.
  - **BSS tickets / notifications read endpoints** — once Iter 6
    Customer Ops Agent populates the tables, expose `GET /bss/tickets`
    + `GET /bss/notifications`.

## Layout divergence — operator UI

[00-file_structure.md](00-file_structure.md) declares `ui/operator/` + `ui/sim/` + `ui/shared/`. The operator scaffold was instead built at `ui/` directly (flat). Sim scaffold sits at `ui/sim/` as planned. To reconcile:

- Option A: keep flat operator at `ui/`, sim at `ui/sim/`, drop the `ui/operator/` layer. Update file_structure.md.
- Option B: move operator content into `ui/operator/`. Touches main chat's files — coordinate first.

Recommend Option A unless a `ui/shared/` package is genuinely planned (operator + sim sharing the topology canvas would make Option B worthwhile).

---

## Iter 10 — NetoAI parity: data + algorithms

- Owner: main chat
- Status: not-started (planned 2026-06-01)
- Goal: close the data-model + algorithm gaps from
  `New folder/netoai_parity_gaps.md` Layer A + Layer B. Land everything that
  agent tools and the operator UI will downstream consume.
- Deliverables (item IDs from `netoai_parity_gaps.md`):
  - A1 `latency_ms` per-link attribute (cheap fold-in from SR retrofit)
  - A2 `interface_downtime_seconds_30d` / `_180d` counters
  - A3 `provisioning_class ∈ {bottleneck, healthy, over_provisioned}` per link
  - A4 `reliability_3m_pct` per link
  - A5 `service_class` enum + sensitivity profile on services (cheap fold-in into Iter 6)
  - A6 `service_path` (ordered interface list) persisted per service
  - A7 already in engine — UI consumption only
  - A8 `expected_failover_seconds` per backup path
  - A9 `impact_severity` enum on Customer Ops output (cheap fold-in into Iter 6)
  - A10/A11 SR/FlexAlgo link attrs (lands as part of SR retrofit)
  - B1 Yen's k-shortest with per-segment metrics rollup (replaces today's `allShortestPaths` LIMIT k)
  - B2 sellable-bandwidth solver with redundancy constraint
  - B3 overlap detection across k paths
  - B4 passive IGP routing knob (cheap fold-in from SR retrofit)
  - B5 `max_latency_ms` constraint on path queries (depends on A1)
  - B6 per-service-class impact rules
  - B7 `reroute_feasibility` structured mutation
  - B8 reliability worst-case projection
  - B9 `sla_breach_check` in service_provisioning
  - B10 global upgrade-roadmap aggregator
- Blocked-on: SR critical-path retrofit + Iter 6 (cheap fold-ins land alongside)
- Tests: `tests/twin/test_sellable_bandwidth.py::test_overlap_caps_at_10gbps`
  must reproduce the NetoAI demo's "10 Gbps because legs share bottleneck"
  verdict on a hand-built fixture; `tests/twin/test_k_shortest.py::
  test_yens_with_metrics` returns top-5 paths matching the demo's "Top 5 Paths
  Summary" table shape.

---

## Iter 11 — NetoAI parity: API surface

- Owner: Side D (chat-D) 2026-06-01
- Status: ✅ landed 2026-06-01
- Goal: thin REST wrappers over Iter 10 functions. No new logic.
- Deliverables (item IDs):
  - C1 `GET /twin/paths?src=&dst=&k=5&include=metrics,bottlenecks,downtime,segments` — [iter11_paths.py](../src/twin/routes/iter11_paths.py)
  - C2 `POST /twin/sellable-bandwidth` — [iter11_sellable_bw.py](../src/twin/routes/iter11_sellable_bw.py)
  - C3 `POST /twin/what-if/service` reshaped to NetoAI multi-section response — [iter11_what_if.py](../src/twin/routes/iter11_what_if.py)
  - C4 `POST /twin/what-if/degradation` — [iter11_what_if.py](../src/twin/routes/iter11_what_if.py)
  - C5 `POST /twin/what-if/customer-impact` — [iter11_what_if.py](../src/twin/routes/iter11_what_if.py)
  - C6 `GET /twin/upgrade-roadmap?region=&top_n=20` — [iter11_roadmap.py](../src/twin/routes/iter11_roadmap.py)
  - C7 `GET /twin/reliability/{a~b}` — [iter11_reliability.py](../src/twin/routes/iter11_reliability.py)
  - C8 `GET /twin/services/{id}/path` — [iter11_services.py](../src/twin/routes/iter11_services.py)
  - C9 `GET /twin/customer-impact/{service_id}?scenario=worst` — [iter11_services.py](../src/twin/routes/iter11_services.py)
  - C10 `/twin/what-if/narrate` un-503'd; deterministic Markdown skeleton (Iter 12 wires the real Planning Agent narration via /agents/chat) — [iter11_narrate.py](../src/twin/routes/iter11_narrate.py)
- Blocked-on: Iter 10 (✅ landed in parallel)
- Tests: `tests/twin/test_iter11_endpoints.py` — 14/14 pass; every endpoint asserts response shape against stubbed algorithm fixtures so the Iter 10 swap doesn't drift the wire format.
- Doc: every endpoint added to [09-api_reference.md § Twin](09-api_reference.md#twin-port-8003).

---

## Iter 12 — NetoAI parity: agent orchestration

- Owner: Side D (chat-D) 2026-06-01
- Status: ✅ landed 2026-06-01
- Goal: NL chat actually works end-to-end. Layer D from `netoai_parity_gaps.md`.
- Deliverables (item IDs):
  - **D1 NL-intent router** — [src/agents/orchestrator/nl_router.py](../src/agents/orchestrator/nl_router.py). Classifies prompt → `{path, sellable_bw, what_if, impact, planning, narration}` via LLM-first + keyword fallback. ✅
  - D2 PathAgent — [src/agents/path/agent.py](../src/agents/path/agent.py) subscribes to `chat.path`, binds `PATH_TOOLS` + `TWIN_TOOLS`, formats per `prompts/path/v1.md`. ✅
  - D3 SellableBandwidthAgent — [src/agents/sellable_bw/agent.py](../src/agents/sellable_bw/agent.py) subscribes to `chat.sellable_bw`, formats per `prompts/sellable_bandwidth/v1.md`. ✅
  - D4 ConversationSession — Postgres-backed, keyed by `(user_id, sha256(sorted(scope_devices)))`. [src/agents/orchestrator/sessions.py](../src/agents/orchestrator/sessions.py) + migration [20260601_0006_conversation_sessions.py](../migrations/postgres/versions/20260601_0006_conversation_sessions.py). ✅
  - D5 `scope_devices` through-line — already-landed in Iter 6 base agent + new path_tools enforce `_scope_check` + fuzzy. ✅
  - D6 typo / device-name fuzzy match — `_fuzzy_suggest` shared between `twin_tools` + `path_tools`. ✅
  - D7 NetoAI-shape Markdown validator — `BaseLLMAgent.run` runs `validate_markdown` on every response; gate on `## Final Verdict` + `## Key Findings`. Already landed in Iter 6; the two new specialists inherit it. ✅
  - D8 `reasoning_mode ∈ {concise, explainable}` — `_base_agent.py` now reads override from `state.session["reasoning_mode"]` then `state.trigger_payload["reasoning_mode"]`; LiteLLM proxy resolves the alias. `/agents/chat` accepts a `reasoning_mode` field. ✅
  - D9 background continuous mode — [src/agents/background/dashboard_writer.py](../src/agents/background/dashboard_writer.py) subscribes to `tick.5min`, reads SQLite audit chain, upserts `noc_ops_summary` rows. Migration [20260601_0007_noc_ops_summary.py](../migrations/postgres/versions/20260601_0007_noc_ops_summary.py). ✅
  - D10 service-class-aware reasoning — PathAgent + SellableBandwidthAgent `prefetch()` hooks attach the service_class rule (from `data/service_classes.yaml` / `impact_for`) for every scope device that hosts a customer service. ✅
  - D11 `sla_renegotiation_proposal` — already landed in Iter 6 customer_ops fold-in. ✅
  - **POST /agents/chat** — [src/agents/routes/chat.py](../src/agents/routes/chat.py). Classifies → resolves session → dispatches the matching specialist → appends both user + assistant messages → returns Markdown + `session_id` + `trace_id` + classifier metadata.
- Blocked-on: Iter 11 (✅ landed in parallel)
- Tests:
  - `tests/agents/test_nl_router.py::test_classifies_demo_prompts` — 6/6 NetoAI demo prompts route to the listed specialist (acceptance bar). 9 tests total.
  - `tests/agents/test_path_agent.py` — 2 tests; emits D7 Markdown + threads D8 reasoning_mode.
  - `tests/agents/test_sellable_bw_agent.py` — 2 tests; D7 shape with `### Sellable Bandwidth:` heading.
  - `tests/agents/test_conversation_session.py` — 3 tests; hash determinism + upsert + message round-trip (Postgres-dependent; skipped when unreachable).
  - `tests/agents/test_chat_route.py` — end-to-end POST `/agents/chat`; first POST routes to PathAgent + returns Markdown with `## Final Verdict` + per-path table; follow-up POST with the same `session_id` resumes the same conversation. ✅

---

### Iter 11 landing notes (2026-06-01)

- Touched files (new): 9 — `src/twin/routes/iter11_{paths,sellable_bw,what_if,roadmap,reliability,services,narrate}.py`, `tests/twin/test_iter11_endpoints.py`, `migrations/postgres/versions/20260601_000{6,7}_*`.
- Touched files (edited): `src/twin/main.py` (wire new routers), `src/twin/routes/__init__.py` (export), `src/twin/routes/whatif.py` (un-503 narrate), `docs_netgraph/09-api_reference.md` (document C1..C10).
- Touched files (Iter 12): `src/agents/{orchestrator/nl_router.py,orchestrator/sessions.py,path/{__init__,agent}.py,sellable_bw/{__init__,agent}.py,routes/{__init__,chat}.py,background/{__init__,dashboard_writer}.py,tools/path_tools.py,_base_agent.py,__init__.py,main.py,tools/__init__.py}`, `tests/agents/test_{nl_router,path_agent,sellable_bw_agent,conversation_session,chat_route}.py`, `tests/agents/test_pipelines.py` (count update for 2 new agents).
- Test count delta: +14 (Iter 11 endpoints), +9 (nl_router), +4 (path/sellable_bw agents), +1 (chat route), +3 (sessions; 2 skipped without PG). Pipelines counts updated from 7 → 9 agents.

---

---

## Iter 13 — Hybrid chat-pane UI (revised from chat-first per Decision 3)

- Owner: main chat (with side chat B in support for component scaffolds)
- Status: not-started (planned 2026-06-01)
- Goal: persistent right-side **chat pane** on every operator tab — NOT a
  chat-first homepage rewrite. Scope is auto-populated from whatever the
  operator is looking at on the current tab; manual widen via in-pane
  "Browse devices" tree.
- Deliverables (item IDs from Layer E, refined for hybrid):
  - E1 (revised) — chat pane lives on every operator tab as a persistent right
    drawer; collapsible; remembers state across tab switches
  - E2/E3 — device tree + scope chips live **inside the chat pane** (not as a
    homepage left rail); auto-populated from active tab context
  - E4 prompt tiles in empty-pane state, tab-specific ("Show me the worst
    link in this region" on Map; "Why did this situation promote?" on
    Diagnostics)
  - E5 multi-tab chat conversations live inside the pane
  - E6 Markdown bubble renderer with tables + collapsible sections +
    Final Verdict styling
  - E7 thumbs / share / copy footer per response
  - E8 model picker dropdown in pane input (depends on D8)
  - E9 streaming responses (WS token-by-token)
  - E10 new top-level tab: **Backbone Health & Upgrade Roadmap** (surfaces C6)
  - E11 trust panel — six real-network signals from Decision 1 (NOT Verdict
    Oracle); slide-out drawer from the chat pane
  - E12 what-if narration renderer (surfaces C10)
  - E13 sellable-bandwidth verdict surface (surfaces C2)
  - E14 scope panel — replaced by per-tab context auto-population
  - E15 customer-impact table renderer (surfaces C9 + D11)
- Tab context mapping (auto-scope-population rules):
  - Map → clicked / box-selected devices
  - Operations → clicked Situation (carries device + customer + site)
  - Diagnostics → drill-down situation + evidence-chain devices
  - What-If → scenario subjects
  - Customer Ops → customer + services + carrying devices
  - Upgrade Roadmap → clicked link
- Blocked-on: Iter 12
- Tests: Cypress / Playwright scenario — open Map, box-select 3 devices,
  click "Run impact analysis" tile in chat pane, assert response renders
  with Markdown sections + Final Verdict.

---

## Iter 14 — Cross-cutting polish

- Owner: main chat
- Status: not-started (planned 2026-06-01)
- Goal: trust narrative, scale story, governance metrics. Layer F5 + Layer G
  from `netoai_parity_gaps.md`.
- Deliverables (item IDs):
  - F5 lightweight agent-metrics tile in Health tab (total queries, avg
    latency, CSAT, sentiment, token usage, KG size, trending topics) — NOT
    the full NetoAI admin platform
  - G1 Neo4j scale benchmark: 10K-node fixture, p95 `alternate_paths` < 200 ms
  - G2 `scope_devices` enforcement audit — every twin tool call honours it as
    a hard filter
  - G3 trust narrative — wiki page + populate E11 panel content with the six
    real-network signals: NAPI confirmation pass rate, operator override rate,
    rollback rate, customer-impact prediction calibration, audit-chain
    integrity status, model card
  - G4 per-agent-class `agent_response_seconds_p95` SLO Prometheus metric
- Tests: scale benchmark passes; trust panel renders six signals; agent
  metrics tile shows live data.

---

## Parallel chat ledger

| Iteration | Side-chat pre-work | Status |
|---|---|---|
| Iter 7 content | wiki seed + RAG corpus markdown | ✅ done 2026-05-28 |
| Iter 5 static data | intent catalogue YAML, vendor templates, SHACL constraints, verdict aliases | ✅ done 2026-05-28 |
| Iter 6 prompts | agent prompts (system prompt + examples + JSON schema) × 7 agents | ✅ done 2026-05-28 |
| Iter 9 scaffold | `ui/sim/` Vite app — 5 routes stubbed, sim-only API client, amber accent | ✅ done 2026-05-28 |
| Iter 9 runtime content | topology canvas, fault inject form/table/scenario runner, telemetry proxy tail, BSS browser, Reset modals | ✅ done 2026-05-28 |
| Iter 8 scaffold | observed in `ui/` flat layout — built by main chat | n/a (not side-chat work) |
| SR deep retrofit (Iter 1/2/3/5) | per-vendor SR-MPLS/SRv6 grammars, 4-6 SR faults, SHACL constraints, parser regex | ✅ partial 2026-06-01 — see Side-A T4 + T5 rows below; vendor command templates + sim-grader + snapshot/restore extensions still pending |
| Iter 6 prompt update — D7 Markdown template + A9/D11 schemas + A5 service-class taxonomy + Iter 7 SR runbook content | data/content only, no code | ✅ all 6 tasks done 2026-06-01 — see Side-A T1..T6 rows below |
| Side-A task 1 — D11 + A9 customer_ops schema (impact_severity enum + sla_renegotiation_proposals) + v1.md + v1_examples.md | prompts/customer_ops/ | ✅ done 2026-06-01 |
| Side-A task 2 — D7 NetoAI Markdown response template (per-path/hypothesis/customer drill-down → Key Observations → Recommendations → Final Verdict) — planning + customer_ops + troubleshooting v1.md + v1_schema.json + v1_examples.md | prompts/{planning,customer_ops,troubleshooting}/ | ✅ done 2026-06-01 |
| Side-A task 3 — A5 service_class taxonomy (CDN, 5G_BACKHAUL, MPLS_L3VPN, INTERNET_TRANSIT, IOT_TELEMETRY, ENTERPRISE_DIA, BROADCAST_VIDEO) with sensitivity profiles cited to RFC 4594 / 3GPP TS 23.501 / ITU-T Y.1541 / SMPTE ST 2110 | docs_netgraph/01-service_classes.md + data/service_classes.yaml | ✅ done 2026-06-01 |
| Side-A task 4 — SR/FlexAlgo fault catalogue (5 faults: `sr_policy_down`, `sr_te_lsp_signalling_fail`, `flex_algo_plane_partition`, `sid_collision`, `sr_policy_path_miscompute`) with per-vendor IOS-XR/SR-OS/Junos syslog + SNMP OIDs + primacy table entries + new recovery alarms. Templates round-trip 15/15 against existing vendor parsers; existing 182 templates still 100% pass. Main chat to port from data/fault_catalogue.json → src/sim/scenarios/catalogue_mpls_perf.py during Iter 2 deep work. | data/fault_catalogue.json + docs_netgraph/02-fault_catalogue_seed.md + docs_netgraph/02-primacy_table.md | ✅ done 2026-06-01 |
| Side-A task 5 — SHACL safety constraints for 4 SR intents (`apply_sr_policy`, `change_flex_algo_membership`, `remove_sr_policy`, `re_signal_sr_path`) — preconditions + blocked_by + override_safety_class; 10 new helper-function signatures documented inline for main-chat wiring in `src/napi/safety/functions.py` | src/napi/safety/constraints.yaml | ✅ done 2026-06-01 |
| Side-A task 6 — Iter 7 SR runbooks: `sr_policy_outage_response.md` (160 lines), `flex_algo_plane_recovery.md` (168), `sid_collision_diagnostic.md` (169); follow existing runbook frontmatter + section format; cite Cisco IOS-XR / Nokia SR-OS / Juniper Junos SR Configuration Guides + RFC 8402 / 9256 / 9350 / 8667 / 8664 per CLAUDE.md "no fabricated data" rule | wiki/default/runbooks/ | ✅ done 2026-06-01 |
| Iter 8 per-tab content + hybrid chat-pane scaffold + `ui/shared/` extraction + trust panel component | `ui/src/` only | ⏳ assigned to side chat B 2026-06-01 |
| Side-B task 1 — Iter 13 chat-pane scaffold (empty shell) — `ui/src/components/chat/{ChatPane,ScopeChips,MarkdownBubble,PromptTiles,ChatInput}.tsx` + `ui/src/lib/chat_scope_store.ts` + `App.tsx` wiring (persistent right drawer beside route outlet; mock echo response until Iter 12) | `ui/src/` | ✅ landed 2026-06-01 |
| Side-B task 4 — Trust panel (E11 / Decision 1) — `ui/src/components/trust/TrustPanel.tsx` slide-out inside ChatPane; six real-network signals (model card, NAPI confirm rate, override rate, rollback rate, high-impact calibration, audit-chain status) with exported `MOCK_TRUST` until Iter 14 ships `/agents/trust-metrics`; takes `TrustMetrics` prop so swap-in is trivial | `ui/src/` | ✅ landed 2026-06-01 |
| Side-B task 3 (partial) — Operations tab wired to Iter 3 `/situations` (HTTP poll every 5s; WS deferred until Iter 8 cookie-auth → inter-service key wiring) — `components/operations/{OperationsPage,SituationsTable,SituationRow,OperationsToolbar}.tsx` + `hooks/useSituations.ts` + `ingestAPI.listSituations` in `lib/api.ts` + extended `Situation` type; row click auto-pushes `situation` + `device` chips into chat scope per Iter 13 rule | `ui/src/` | ✅ landed 2026-06-01 (Map/Diag/Predictive/What-If/Audit/CustomerOps still stubbed pending Iter 4/6) |
| Side-B task 1.1 — Map tab wired to Iter 4 twin topology (`GET /topology/devices` + `/topology/sites` + per-device `/topology/device/{hostname}` fan-out with client-side link dedupe; 30s HTTP poll; WS `/twin/events` deferred — gated by `?key=<INTER_SERVICE_KEY>`, blocked on cookie-auth → inter-service key wiring, same blocker as Operations). `components/map/{MapPage,TopologyCanvas,DeviceDetailPanel,types}.tsx` + `hooks/useTopology.ts` + `twinAPI` block in `lib/api.ts` + `Device`/`Link`/`Site` types. Node click → push `device` chip into chat scope per Iter 13 rule. Box-select multi-scope is a TODO once Cytoscape selection-box is wired. **Backend gap logged**: twin has no aggregate `/topology/links` endpoint, so the hook fans out per-device; replace with an aggregate read when Iter 10 lands. Operator `package.json` gains `cytoscape@^3.30.2` + `react-cytoscapejs@^2.0.0` + matching `@types/*` — `npm install` required before next dev run. | `ui/src/` | ✅ landed 2026-06-01 |
| Side-B task 1.5 — Predictive + What-If + Customer Ops + Agents tabs + TrustPanel audit-chain integrity flipped to LIVE. **Predictive** (`components/predictive/{PredictivePage,ForecastPanel,PredictionsList}.tsx` + `hooks/{useCapacityForecasts,useAlarmPredictions}.ts`): LIVE `GET /forecast/capacity` (slope + breach-ETA per `src/twin/forecast.py`); `/agents/predictions` fixture. **What-If** (`components/whatif/{WhatIfPage,MutationBuilder,ImpactReport}.tsx`): LIVE `POST /twin/what-if`; MutationBuilder emits `{kind, link_a, link_b, metric, routing_mode, flex_algo_id, …}` matching `src/twin/whatif/mutations.py:Mutation`; ImpactReport renders live shape; narration fixture until Iter 11/12. **Customer Ops** (`components/customer_ops/{CustomerOpsPage,CustomerList,ServiceTable,ImpactSeverityBadge,SlaRenegotiationPanel}.tsx` + `hooks/{useCustomers,useCustomerOpsRun}.ts`): LIVE TMF-629 + TMF-638 (`/tmf629/customerManagement/v4/customer`, `/tmf638/serviceInventoryManagement/v4/service?customer_id=`); impact_severity badges + sla_renegotiation_proposals derived locally against the live `prompts/customer_ops/v1_schema.json` shape until Iter 7.8 wires `/agents/runs?agent=customer_ops`. **Agents** (`components/agents/{AgentGrid,AgentCard}.tsx` + `hooks/useAgents.ts`): LIVE `GET /agents/health`; tries `/agents/runs` and degrades cleanly to a name-only grid until Iter 7.8. **TrustPanel** patch: POSTs `/agents/audit/verify` on open (Iter 7.8) and replaces the mocked audit-chain status + verified_at with the verifier verdict; other five signals stay `MOCK_TRUST`. `twinAPI` + `agentsAPI` extended in `lib/api.ts` (`forecastCapacity` / `whatIf` / `listCustomers` / `listServices` / `listAgents` / `listAgentRuns`); new types `CapacityForecast` / `AlarmPrediction` / `MutationRequest` / `ImpactReport` / `Customer` / `CustomerService` / `ImpactedCustomerRow` / `SlaRenegotiationProposal` / `CustomerOpsRun` / `AgentTile` / `MutationKind` / `RoutingMode`. **No App.tsx edits in this batch** (coordination flag from ApprovalBanner insertion still open). Doc divergence: `10-ui_component_contracts.md` § Agents tab referenced `GET /agents`; live shape is `GET /agents/health` returning `{agents: [name, …]}`. | `ui/src/` | ✅ landed 2026-06-01 |
| Side-B task 1.4 — HITL approval banner + Diagnostics tab shell + Audit tab skeleton. **LIVE Iter 6**: `<ApprovalActionBar>` POSTs against `/approval/grant` + `/approval/deny` (per `src/agents/approval/routes.py`); `<ApprovalBanner>` reads `/situations?status=AWAITING_APPROVAL` and routes Review → `/diagnostics/:id`. **Fixture-backed** until Iter 7 ships read endpoints: `useDiagnosis()` returns a schema-compliant Troubleshooting Agent `final_output` (≥1 `### Hypothesis` + `## Final Verdict` per `prompts/troubleshooting/v1_schema.json`); `useAudit()` tries `/agents/audit/events` live and falls back to a fixture chain. Files: `components/shell/ApprovalBanner.tsx`, `components/diagnostics/{DiagnosticsPage,SituationHeader,EvidenceChainPanel,DiagnosisPanel,PlanPanel,SafetyChecksPanel,ApprovalActionBar,AuditTrailPanel,MarkdownResponsePanel,SituationPicker}.tsx`, `components/audit/{AuditPage,AuditTable,AuditEventPanel,AuditFilters,VerifyChainButton}.tsx`, `components/shared/MarkdownResponse.tsx`, `hooks/{useDiagnosis,usePendingApprovals,useAudit}.ts`, `agentsAPI` block in `lib/api.ts`, `routes/{Diagnostics,Audit}.tsx` thin wrappers. **App.tsx coordination flag re-opened**: ApprovalBanner inserted between `<HealthStrip>` and the route row. `package.json` gains `react-markdown@^9` + `remark-gfm@^4` — `npm install` required. **Doc divergence noted**: `10-ui_component_contracts.md` § ApprovalActionBar referenced `POST /approval/{plan_id}/approve`; LIVE backend uses `/approval/grant` + `/approval/deny` with plan_id in the body — UI follows live backend. | `ui/src/` | ✅ landed 2026-06-01 |
| Side-B task 2 — `ui/shared/` extraction of `TopologyCanvas` from `ui/sim/src/components/canvas/` | needs coordination with sim chat per ownership map (`ui/sim/*` off-limits to side chat B) | ⏸ still deferred — Track 1.1 above ships a **duplicate** at `ui/src/components/map/TopologyCanvas.tsx` (sim copy stripped of `ContextMenu` callback) so operator Map can render without touching sim. Extraction to `ui/shared/topology/` + sim import-rewrite still awaits sim-chat sign-off |
| ADRs 0020 (SR/FlexAlgo), 0021 (trust signals), 0022 (hybrid chat-pane) + `01-sr_policy_design.md` + `08-design_plan.md` addendum | docs only | ✅ side chat C 2026-06-01 — all 5 docs landed: `adr/0020-sr-flexalgo-in-scope.md`, `adr/0021-trust-signals-real-network.md`, `adr/0022-hybrid-chat-pane.md`, `01-sr_policy_design.md` (Neo4j schema + sim-generator design + per-vendor commands + routing_mode integration), `08-design_plan.md` Chat-pane (Iter 13) appendix (component tree + scope mapping + WS frame schema + conversation_session SQL + Markdown rules) |
| Main-chat SR critical-path retrofit (Iter 0 migration + Iter 1 generator overlay + Iter 4 routing_mode + Iter 5 intent schema) | blocks Iter 6 runtime | ✅ main chat 2026-06-01 — migration 002 applied + `src/sim/topology/sr_overlay.py` synthesises SR policies + latency + FlexAlgo plane (8 tests, 196 sim suite green) + `RoutingMode` literal threaded through `shortest_path` / `alternate_paths` / what-if `_service_provisioning` (subgraph-view filter) + 4 SR intents in `intent_catalogue.yaml` (test pinned-20 → pinned-24); 17/17 Neo4j-dependent tests green post-apply |
| Side-A track 1.1 — per-vendor SR-MPLS/SRv6 command grammar (Cisco IOS-XR + Nokia SR-OS + Juniper Junos) as new sibling YAMLs under `src/sim/vendors/` (data-only; no `.py` edits). 26 (IOS-XR) + 24 (SR-OS) + 22 (Junos) commands covering SR-MPLS base, SR Policy / SR-TE (RFC 9256), FlexAlgo (RFC 9350), SRv6 (RFC 8986 / 9352), re-signalling, and show; every entry cites the matching vendor SR User Guide chapter + RFC. Main chat wires into `VendorModel.command_grammar` during Iter 6 deep-SR. | `src/sim/vendors/{cisco_iosxr,nokia_sros,juniper_junos}_sr_grammar.yaml` | ✅ done 2026-06-01 |
| Side-A track 1.2 — verify 5 SR/FlexAlgo faults (`sr_policy_down`, `sr_te_lsp_signalling_fail`, `flex_algo_plane_partition`, `sid_collision`, `sr_policy_path_miscompute`) present in seed narrative + primacy table; all 5 found at sections 55–59 with full JSON + cascade + recovery + per-vendor syslog templates; primacy table has 5 primary entries (60/55/55/60/35) + 5 recovery entries (`sr_policy_up`, `sr_te_lsp_signalled`, `flex_algo_plane_converged`, `sid_resolved`, `sr_policy_path_correct`, all primacy 5); corrected stale "54 entries" / "All 54 fault IDs" references in seed doc title + script section + validation-gate 1 to read 59 (54 baseline + 5 SR/FlexAlgo). | `docs_netgraph/02-fault_catalogue_seed.md` (title + script + gate 1) | ✅ done 2026-06-01 |
| Side-A track 1.3 — per-vendor render templates for the 4 SR intents (`apply_sr_policy`, `remove_sr_policy`, `change_flex_algo_membership`, `re_signal_sr_path`) across the 3 SR vendors. IOS-XR uses `segment-routing traffic-eng policy` + `clear ... reoptimize`; SR-OS uses `/configure router segment-routing sr-policies static` + `tools perform ... re-signal`; Junos uses `protocols source-packet-routing source-routing-path` + `clear path-computation-client lsp`. Jinja blocks handle optional `binding_sid` + optional per-interface FlexAlgo. Every block cites the matching vendor SR User Guide chapter + RFC 9256/9350. | `src/napi/templates/{cisco_iosxr,nokia_sros,juniper_junos}.yaml` | ✅ done 2026-06-01 |
| Side-A Iter 12 specialist prompt bundles — PathAgent (D2) + SellableBandwidthAgent (D3) + NarrationAgent (C10) — `v1.md` + `v1_examples.md` + `v1_schema.json` each, matching the 7-agent format; D7 Markdown response shape mandated on all three; D6 fuzzy-name correction documented on PathAgent + SellableBandwidthAgent (Path also carries `routing_mode` literal end-to-end per ADR-0023); 9 files total | `prompts/{path,sellable_bandwidth,narration}/` | ✅ done 2026-06-01 |
| Side-A ADR-0023 — Iter 6 agent runtime choices (BaseLLMAgent post-validate hook pattern, D5 scope-vs-D6 fuzzy-match ordering rule, routing_mode verbatim pass-through across 4 layers, HITL audit double-write in single Postgres transaction) | `docs_netgraph/adr/0023-iter6-agent-runtime-choices.md` | ✅ done 2026-06-01 |
| Side-A `data/rag_sources/*` front-matter + license-header audit for Iter 7 pgvector ingest readiness — 31 files audited across 5 categories. Found: 10 runbooks missing `source_type`, duplicate slug `maintenance-window-creation` across runbooks/+sops/, 5 of 6 vendor_docs missing machine-extractable license attribution (`references:` array), 4 CVEs missing `applicable_vendors`, plus retrieval-quality gaps documented in the report. Also surfaced a "7 RFC summaries" vs "8" string drift in iter status. | `data/rag_sources/AUDIT.md` | ✅ done 2026-06-01 |
| Side-B task 5 — Iter 13 chat-pane build-out (E4..E15 minus E11 already-landed). **E1/E2/E3** preserved (existing scaffold). **E4** PromptTiles gain `/upgrade-roadmap` per-tab variants + extra `/customer-ops` tile. **E5** new `useChatSession` hook shards messages per (route, scope-hash) via sessionStorage so drilling across tabs preserves each tab's chat. **E6** MarkdownBubble rewritten: reuses `MarkdownResponse` (react-markdown + remark-gfm), splits off `## Final Verdict` to a pinned accent-border block (`data-testid="final-verdict"`), and turns H2 sections into collapsible <details>-style toggles without rehype-raw. **E7** new `MessageFooter` — thumbs/copy/share, feedback persists in-message until Iter 14 `/agents/feedback`. **E8** new `ModelPicker` extracted, ChatInput uses it, options `concise`/`explainable` carry through to ChatRequest. **E9** `agentsAPI.chatStream()` reads NDJSON line-by-line from `/agents/chat/stream` in live mode; mock yields token-shaped events from fixtures so the streaming UI exercises the same path. **E10** new `UpgradeRoadmap` tab (`components/upgrade/UpgradeRoadmapTab.tsx` + `routes/UpgradeRoadmap.tsx` + nav entry) — best-effort GET `/twin/upgrade-roadmap`, falls back to fixture; click pushes both endpoints into chat scope. **E12** new `WhatIfNarrationCard` renders `ImpactReport` summary + collapsible narration sections from the `whatif` payload. **E13** new `SellableBandwidthCard` renders headline + per-class breakdown + bottleneck. **E14** new `useResolvedChatScope` hook composes `(route, items)` → `ChatScopeRef` + stable `key` used by `useChatSession`. **E15** new `CustomerImpactCard` — sortable client-side; SLA renegotiation proposals list. **Fixture switch**: `ui/src/lib/chat_mock.ts` + 4 JSON fixtures under `ui/src/lib/fixtures/agent_responses/`; `isMockMode()` reads `VITE_AGENTS_MOCK` (default on); flip to `0` once Iter 12 ships `/agents/chat` + `/agents/chat/stream` — single env-var change, no other code path moves. **Types**: new `ui/src/types/chat.ts` (`ChatRequest`/`ChatAssistantPayload`/`ChatMessage`/`ChatSession`/`StreamEvent`/`ChatModel`/`ChatIntent`). **Pre-existing bug fixed inline**: `ui/src/lib/api.ts` had a duplicate `export const twinAPI = {` at line 350 that would have failed `tsc -b`; removed the orphan declaration so the new `agentsAPI.chat`/`chatStream` additions compile. **App.tsx coordination flag**: edited (added Roadmap nav entry + route) — flag from Side-B 1.4 ApprovalBanner insertion is still pending main-chat review; this commit adds two more lines that need the same sign-off. **Tests**: 3 pure-logic Vitest specs landed (`chat_mock.test.ts`, `chat_scope_store.test.ts`, `markdown_split.test.ts`); component DOM specs + Playwright spec (`ui/tests/e2e/chat-pane.spec.ts`) deferred — `@testing-library/react` + `jsdom` + `@playwright/test` not added per brief's "ask before adding any new npm dependency" rule. **Not run**: `npm run typecheck` / `npm test` — `ui/node_modules` not installed in this environment; main chat or whoever has node deps should run before merge. | `ui/src/`, `ui/tests/` | ✅ landed 2026-06-01 |
| Side-A follow-up batch (T1..T6) — (T1) fixed AUDIT.md blocking findings: `source_type: runbook` added to all 10 runbook files, `sops/maintenance_window_creation.md` → `sops/change_window_creation.md` (resolves duplicate-slug; broadened content to cover all four change-window kinds), 5 vendor_docs gained `references:` arrays citing real vendor Configuration Guides (Cisco IOS XE / IOS XR, Huawei VRP, Junos OS, Nokia 7750 SR OS), 4 CVEs gained `applicable_vendors`. (T2) `wiki/default/{situations,patterns,golden}/_TEMPLATE.md` v1 templates per 07-wiki_spec.md (Hypothesis + Symptoms + Resolution + Verdict, with promotion-gate + decay + audit-trail sections matching the Wiki Maintainer Agent's writer expectations). (T3) `prompts/planning/v1.md` § Algorithm context — 4 fenced blocks (Yen's k-shortest / sellable-bandwidth solver / overlap detection / upgrade roadmap) + when-to-call-which table + routing_mode pass-through reminder. (T4) `data/ui_copy.yaml` — 9 tabs + chat-pane + trust-panel + change-window dialog + common errors; plain-language style per CLAUDE.md. (T5) `docs_netgraph/00-changelog.md` — Iter 6 (agents + safety + 9 cheap fold-ins + 4 ADRs + 3 specialist prompts) + Iter 7 (content layer + AUDIT findings + wiki templates) entries; Pending list re-keyed against actual landed work. (T6) "8 RFC summaries" → "7" in Iter 7 § Done line + total-file recount. | `data/rag_sources/**` (15 file edits + 1 rename), `wiki/default/{situations,patterns,golden}/_TEMPLATE.md`, `prompts/planning/v1.md`, `data/ui_copy.yaml`, `docs_netgraph/00-changelog.md`, `docs_netgraph/00-iteration_status.md` § Iter 7 Done | ✅ done 2026-06-01 |
| Side-C T1 — fix `10-ui_component_contracts.md` § ApprovalActionBar approve-click step references (`/approval/{plan_id}/approve` → live `/approval/grant` + `/approval/deny` + `/approval/request`, bodies per `src/agents/approval/routes.py:42-56`) | `docs_netgraph/10-ui_component_contracts.md` | ✅ side chat C 2026-06-01 — single targeted edit at `10-ui_component_contracts.md:589-595` replacing the bogus `/approval/{plan_id}/approve` + `/napi/execute` two-step with the live agents-process `/approval/grant` + `/approval/deny` shape (and noting the agent-internal `/approval/request` for completeness). Matches what Side-B's `<ApprovalActionBar>` already POSTs against. |
| Side-C T2 — ADR 0024 pgvector + T-VEC retrieval stack (768-dim, IVF-flat cosine `lists=100`, heading-first then paragraph-aware chunker `CHUNK_MAX_CHARS=1500`/`MIN=100`, `(source_path, chunk_index)` UNIQUE + `content_hash` short-circuit, pseudo-backend SHA-512 fallback selectable via `EMBEDDING_BACKEND`, dual-auth posture X-Inter-Service-Key today + RFC 6750 Bearer for Iter 14 operator UI). Cites pgvector docs, sentence-transformers, Sentence-BERT (Reimers 2019), RAG (Lewis 2020), RFC 6750, OWASP cookie-to-bearer pattern. | `docs_netgraph/adr/0024-pgvector-tvec-retrieval.md` | ✅ side chat C 2026-06-01 |
| Side-C T3 — ADR 0025 agent-run + audit-chain UI exposure (`GET /agents/audit/events`, `/agents/audit/verify`, `/agents/runs`, `/agents/runs/{run_id}`; ties verify endpoint to NF5.4 tamper-evidence + Decision 1 trust signals; argues why the surface respects ADR-0019 zero-cheat boundary because the audit ledger holds only events + hashes + actors, no fault-truth fields) | `docs_netgraph/adr/0025-audit-chain-ui-exposure.md` | ✅ side chat C 2026-06-01 — cites Schneier *Applied Cryptography* ch. 7 + Haber-Stornetta 1991 + RFC 9162 for hash-chain verify-by-recompute pattern; walks the CLAUDE.md three-question zero-cheat checklist and shows all three pass; pins response-shape stability rules so Side-B's hooks can drop the fixture fallback when the routes land. |
| Side-C T4 — `07-rag_retrieval_design.md` new design doc (corpus structure under `data/rag_sources/{runbooks,rfc_summaries,vendor_docs,sops,cve_advisories}/`; front-matter convention; chunking + embedding pipeline citing `scripts/ingest_rag_docs.py` `chunk_markdown` + `CHUNK_MAX_CHARS=1500`; retrieval surface `POST /rag/retrieve`; how Troubleshooting + Customer Ops + Planning + Config Mgmt + Wiki Maintainer bind to `rag_tools.rag_retrieve`; licensing reminders pointing at `data/rag_sources/LICENSE.md`; weekly lint pass refresh policy) | `docs_netgraph/07-rag_retrieval_design.md` | ✅ side chat C 2026-06-01 — pipeline diagram + chunker pass description + retrieval SQL + per-agent usage table (broader than the brief — actual `RAG_TOOLS` binding covers all 7 agents incl. Capacity + Prediction, surfaced in § 5 with code refs); operational-gotchas § 8 captures rename orphans, pseudo-backend semantic-vs-shape distinction, cosine-direction convention; cites Lewis 2020 + Reimers-Gurevych 2019 + pgvector docs + RFC 6750. |

---

## How to update this file

When you finish work on an iteration:

1. Update the relevant **Status** line.
2. Add to **Done** the files/components landed.
3. Move items from **Remaining** as they ship.
4. Update **Last update** date at top.
5. If a parallel pre-work item lands, mark ✅ in the ledger.

Keep entries terse. This is a coordination scratchpad, not a design doc.
