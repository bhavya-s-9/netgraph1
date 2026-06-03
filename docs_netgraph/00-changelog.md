# Changelog

Version history and what changed. Newest entries on top.

Format inspired by Keep a Changelog (https://keepachangelog.com/).

---

## Unreleased

### Added — Iter 7 (Wiki + Retrieval, content layer) (2026-06-01)

Content / seed layer landed (runtime layer pending — see `00-iteration_status.md` § Iter 7).

- Wiki seed content under `wiki/default/` — 5 meta files + 10 runbooks + 6 empty subdirs with `.gitkeep`; populated by side chat A 2026-05-28.
- RAG corpus under `data/rag_sources/` — 31 markdown sources across 5 categories (4 CVE advisories, 7 RFC summaries, 10 runbooks, 4 SOPs, 6 vendor docs) + `LICENSE.md`. 48 markdown files total counting `wiki/default/`.
- 3 SR/FlexAlgo runbooks added by side chat A (2026-06-01): `wiki/default/runbooks/{sr_policy_outage_response, flex_algo_plane_recovery, sid_collision_diagnostic}.md`. Cite Cisco IOS-XR / Nokia SR-OS / Juniper Junos SR Configuration Guides + RFC 8402 / 9256 / 9350 / 8667 / 8664 per CLAUDE.md "no fabricated data" rule.
- `data/rag_sources/AUDIT.md` — front-matter + license-header readiness audit for the Iter 7 pgvector ingest pipeline; 31 files audited across 5 categories with blocking / quality gaps enumerated.
- `data/rag_sources/AUDIT.md` § 1.1 / § 1.2 / § 2 follow-up landings: `source_type: runbook` field added to all 10 runbook files; `sops/maintenance_window_creation.md` renamed to `sops/change_window_creation.md` (resolves duplicate-slug collision); 5 vendor_docs gained machine-extractable `references:` arrays citing real vendor Configuration Guides; 4 CVE advisories gained `applicable_vendors`.
- Wiki page templates: `wiki/default/{situations,patterns,golden}/_TEMPLATE.md` — v1 page shape (Hypothesis + Symptoms + Resolution + Verdict) per `07-wiki_spec.md` for the Wiki Maintainer Agent's promotion writer.

### Pending — Iter 7 runtime (main chat)
- Postgres pgvector migration `006_wiki_embeddings.py`
- T-VEC client + `scripts/seed_wiki.py` + `scripts/ingest_rag_docs.py` + `scripts/audit_rag_licenses.py`
- Wiki Maintainer Agent code + promotion algorithm + three-tier confidence flow
- `/wiki/retrieve` endpoint + weekly lint scheduler

---

### Added — Iter 6 (Agents + Safety) (2026-06-01)

Agent runtime landed end-to-end. Closes the dependency chain between Iter 4 (twin tools) + Iter 5 (NAPI tools) and unlocks Iter 7 runtime + Iter 12 NL chat.

- LiteLLM client + tool loop + the seven LangGraph agent pipelines (`src/agents/orchestrator/` + per-agent dirs).
- Audit hash-chain (`src/agents/audit/{chain,verifier,events}.py`) — `WIKI_COMMITTED`, `HITL_APPROVED`, `HITL_DENIED`, `WIKI_PATTERN_PROMOTED_GOLDEN`, `CHANGE_WINDOW_SCHEDULED` event types.
- HITL approval gate wiring — same-transaction double-write between plan state machine (Postgres) and audit chain. See ADR-0023 § 4.
- BaseLLMAgent post-validate hook pattern (schema validation + cross-field invariants). See ADR-0023 § 1.

### Added — Iter 6 NetoAI-parity cheap fold-ins (2026-06-01)

Per `netoai_parity_gaps.md` — must land alongside Iter 6 runtime, not deferred to Iter 12. Each fold-in costs more if retrofitted later.

- **A5 service_class wiring** — taxonomy doc + `data/service_classes.yaml` (7 classes; RFC 4594, 3GPP TS 23.501, ITU-T Y.1541, SMPTE ST 2110 cited). BSS generator + Postgres `services` schema + TMF638 reads now carry `service_class` + `sensitivity_profile`.
- **A6 service_path persistence** — ordered interface list per Service row; refreshed on topology change. Consumed by Customer Ops Agent + the Iter 10 sellable-bandwidth solver.
- **A9 impact_severity enum** — `impacted_customers[*].impact_severity ∈ {high, medium, low}` in `prompts/customer_ops/v1_schema.json`. Runtime in `src/agents/customer_ops/` populates from per-service-class rules.
- **D5 scope_devices through-line** — every agent input schema accepts `scope_devices: list[hostname]`; every twin/napi/wiki/rag tool call honours it as a hard filter. See ADR-0023 § 2.
- **D6 typo / device-name fuzzy match** — Levenshtein-≤2 hostname suggestion in `src/agents/tools/twin_tools.py`; surfaces correction to operator before any action. Ordering rule (D6 runs first, D5 enforces after confirmation) pinned in ADR-0023 § 2.
- **D7 Markdown response template + validator** — "Response shape (MANDATORY)" section in `prompts/{planning,customer_ops,troubleshooting}/v1.md` + `src/agents/llm/markdown_validator.py`. Rejects responses missing the per-section drill-down → Key Observations → Recommendations → Final Verdict block.
- **D11 sla_renegotiation_proposal** — structured output schema in customer_ops; runtime emits realistic suggested targets when worst-case projection breaches the contract.
- **routing_mode through twin tools** — `path_query` accepts `routing_mode ∈ {isis, sr_policy, flex_algo}` + `flex_algo_id`; passes verbatim into `store.shortest_path()` / `store.alternate_paths()`. Pass-through convention pinned in ADR-0023 § 3.
- **SHACL helper function bodies** — 10 helper functions (`customer_services_riding_policy`, `policy_has_alternate_path`, etc.) wired in `src/napi/safety/functions.py` for the 4 SR intents.

### Added — Iter 12 specialist prompts (Iter 6 deliverable spillover) (2026-06-01)

Prompt bundles for the three Iter 12 specialists, written ahead of runtime so the D1 NL-router has interfaces to dispatch to.

- `prompts/path/{v1.md, v1_examples.md, v1_schema.json}` — PathAgent (D2). Carries `routing_mode` literal; D6 fuzzy correction with confirm-before-search.
- `prompts/sellable_bandwidth/{v1.md, v1_examples.md, v1_schema.json}` — SellableBandwidthAgent (D3 / C2 / B2). Surfaces binding constraint + marginal upgrade.
- `prompts/narration/{v1.md, v1_examples.md, v1_schema.json}` — NarrationAgent (C10 / E12). Backs `/twin/what-if/narrate`; LLM narrates, twin computes (per G3 trust story).

### Added — Iter 6 ADRs (2026-06-01)
- **ADR-0020** — SR Policy + FlexAlgo in scope.
- **ADR-0021** — Trust signals from real-network sources, not Verdict Oracle.
- **ADR-0022** — Hybrid chat-pane (not chat-first rewrite).
- **ADR-0023** — Iter 6 agent-runtime patterns: BaseLLMAgent post-validate hook, D5/D6 ordering rule, `routing_mode` verbatim pass-through, HITL audit double-write.

### Added — Iter 10 readiness (2026-06-01)

- Algorithm-context block appended to `prompts/planning/v1.md` covering Yen's k-shortest (B1), sellable-bandwidth solver (B2), overlap detection (B3), upgrade roadmap (B10). Gives the Planning Agent reasoning context for the new tools before Iter 11 routes ship.

### Added — UI copy bank (2026-06-01)

- `data/ui_copy.yaml` — per-tab helper text + empty-state copy + error messages for the 9 operator-console tabs, chat pane, trust panel, and change-window dialog. Plain-language style per CLAUDE.md § User profile.

### Changed (2026-05-28)
- Split the single React UI into two apps: **Operator Console** (`ui/operator/`, port **3030**) and **Sim Console** (`ui/sim/`, port **3001**). The Sim Console is the only client allowed to call `/sim/faults/*`; CORS on the sim backend enforces this at the network layer.
- Added Iteration 9 (Sim Console) to `implementation_plan.md`. Iteration 8 renamed to Operator Console.
- Architecture diagram updated to seven-process layout. See `architecture_overview.md` and `08-design_plan.md`.

### Added
- Initial planning documents under `docs/`:
  - `implementation_plan.md`
  - `design_plan.md`
  - `network_plan.md`
  - `architecture_overview.md`
  - `project_requirements.md`
  - `data_model.md`
  - `api_reference.md`
  - `algorithm_notes.md`
  - `tech_stack.md`
  - `file_structure.md`
  - `network_protocols.md`
  - `failure_scenarios.md`
  - `topology_types.md`
  - `simulation_logic.md`
  - `setup_guide.md`
  - `debugging_guide.md`
  - `testing_strategy.md`
  - `decisions_log.md`
  - `changelog.md` (this file)

### Pending (updated 2026-06-01)

Promoted to landed (cross-iter SR retrofit on Iter 0–5 covered above):
- ~~Iteration 0 — Project Scaffold~~ ✅ landed (Windows event-loop fix 2026-05-28; SR migration 002 applied 2026-06-01)
- ~~Iteration 1 — Sim Foundation~~ ✅ landed (SR overlay + FlexAlgo plane 2026-06-01)
- ~~Iteration 2 — Fault Catalogue~~ ✅ landed (55→59 faults — 5 SR/FlexAlgo added 2026-06-01)
- ~~Iteration 3 — Ingest Pipeline~~ ✅ landed (2026-05-28)
- ~~Iteration 4 — Twin + Enrichment~~ ✅ landed (routing_mode through what-if 2026-06-01)
- ~~Iteration 5 — NAPI~~ ✅ landed (4 SR intents added 2026-06-01)
- ~~Iteration 6 — Agents + Safety~~ ✅ landed (2026-06-01)
- Iteration 7 — Wiki + Retrieval — **partial**: content layer ✅, runtime layer pending
- Iteration 8 — Operator Console — **in-progress**: scaffold ✅, Operations + Map tabs ✅, chat-pane + trust-panel scaffolds ✅; remaining tabs blocked on Iter 6 runtime
- Iteration 9 — Sim Console — **partial**: runtime content ✅, backend gaps tracked separately

Net-new iterations (planning landed 2026-06-01 per NetoAI-parity work):
- Iteration 10 — Layer A finish + Layer B algorithms (Yen's k-shortest, sellable-bandwidth solver, upgrade roadmap)
- Iteration 11 — API surface (`/twin/sellable-bandwidth`, `/twin/upgrade-roadmap`, `/twin/what-if/narrate`)
- Iteration 12 — NL router + sessions + specialist agents (PathAgent, SellableBandwidthAgent, NarrationAgent — prompts already landed)
- Iteration 13 — Chat pane wired + Markdown render + streaming + per-tab scope (revised from chat-first per ADR-0022)
- Iteration 14 — Trust panel real data + scale benchmark + per-agent SLO metric

---

## Future template

When iterations land, follow this format:

### vX.Y.Z

#### Added
- New features

#### Changed
- Modified behavior

#### Fixed
- Bug fixes

#### Removed
- Deprecated/removed features

#### Security
- Security-relevant changes

#### Migration notes
- Steps required for users upgrading from the previous version
