# Decisions Log

Key architectural and design decisions, with the reasoning that made them.

Format per entry:
- **Decision**: what was chosen
- **Alternatives considered**: what was rejected
- **Reason**: why this won
- **Reversible?**: how hard to change later

---

## D-001 — NetoAI architecture as the blueprint

**Decision**: Build a beat-for-beat clone of NetoAI's product shape (NAPI + DigiTwin + ViNG agents + G-SPEC safety + audit), scaled down to a single-laptop simulator environment.

**Alternatives considered**:
- Generic AIOps platform with custom shape
- Cisco Crosswork-shaped architecture
- Pure research sandbox with no productisation reference

**Reason**: NetoAI is the closest documented commercial product. Their architecture is operator-validated. Cloning the shape de-risks the design — we know it works in real deployments. Differentiation comes from quality of execution, not novelty of architecture.

**Reversible?**: Hard. Architecture choices propagate everywhere. Pivoting later costs months.

---

## D-002 — Seven processes instead of monolith

**Decision**: Seven independent processes — five FastAPI backends (Sim, Ingest, Twin, NAPI, Agents) and two React + Vite frontends (Operator Console, Sim Console). See D-026 for the UI split rationale.

**Alternatives considered**:
- Monolithic single process
- Three processes (sim, backend, UI)
- Microservices with message broker

**Reason**: Matches NetoAI's logical product split. Each process restarts independently. Clear API boundaries enforce separation of concerns. Splitting the UIs adds the zero-cheat enforcement at build/network layer (see D-026). The five backend split is the right granularity — fewer hides coupling, more adds operational overhead.

**Reversible?**: Medium. Process boundaries can be merged or split with refactor cost roughly proportional to API surface.

---

## D-003 — Simulator-only, no real network

**Decision**: All network behavior simulated. No real device CLI execution.

**Alternatives considered**:
- Containerlab + free vendor images
- Hybrid (mostly sim, optional Containerlab subset)
- Real hardware lab access

**Reason**: RAM-limited laptop excludes container-based vendor images at 3000-device scale. Real hardware unavailable. Pure sim is the only feasible path. Driver abstraction in NAPI keeps the real-network swap cheap if hardware ever becomes available.

**Reversible?**: Easy. Driver abstraction means swapping in Netmiko or ncclient is a configuration change, not a rewrite.

---

## D-004 — Sim-as-grader for command validation

**Decision**: When NAPI generates real vendor CLI commands, the simulator validates grammar + intent before applying state changes. Invalid commands are rejected with structured 422 responses.

**Alternatives considered**:
- Sim just flips state flags without command validation
- Use Containerlab for real CLI execution
- Generate CLI but don't validate (trust LLM output)

**Reason**: Forces the system to produce production-quality commands. Audit captures real CLI. Swapping to real hardware requires no code change. Validates that LLM and NAPI templates produce syntactically correct vendor syntax.

**Reversible?**: Easy.

---

## D-005 — Six vendors

**Decision**: Cisco IOS-XE, Cisco IOS-XR, Nokia SR-OS, Juniper Junos, Huawei VRP, Ericsson.

**Alternatives considered**:
- All 18 vendors from prior scoping
- Two vendors (Cisco + Nokia only)
- Twelve vendors

**Reason**: Six covers the dominant vendor share in real telcos. Two would feel toy; twelve is solo-dev infeasible. Six produces realistic multi-vendor scenarios without overwhelming template work.

**Reversible?**: Easy to add more vendors later via YAML templates. Removing vendors after build is also straightforward.

---

## D-006 — 5G only, skip 4G

**Decision**: Model 5G core (3GPP TS 23.501 service-based architecture). No 4G/LTE/EPC.

**Alternatives considered**:
- Both 4G and 5G domains
- 4G only
- No mobile core at all

**Reason**: 5G is the conversation in modern telco AIOps. 4G is legacy. Modelling both adds ~5 more node types and significant fault catalogue without proportional value. Skipping 4G is honest scoping.

**Reversible?**: Medium. Adding 4G later means new role types, new vendor templates, new fault types — not impossible but real work.

---

## D-007 — ~50 faults matching NetoAI's documented scope

**Decision**: ~50 fault types across Physical, L2, L3 routing, MPLS/TE, capacity, security, VNF, 5G core, config, optical.

**Alternatives considered**:
- 10–15 faults (lighter scope)
- 100+ faults (encyclopedic coverage)

**Reason**: 50 is the threshold where the system can claim to handle real telco operational diversity. Below that, demos look thin. Above that, content quality suffers per fault. Matches what NetoAI publicly documents handling.

**Reversible?**: Easy to add faults; harder to maintain quality at 100+.

---

## D-008 — Six operational agents + Wiki Maintainer utility = seven total

**Decision**: Six ViNG-equivalent operational agents — Troubleshooting, Alarm Prediction, Capacity Management, Config Management, Customer Ops, Network Planning. Plus the **Wiki Maintainer** as a 7th utility agent. Skip Competitor Analysis (out of ops scope).

**Alternatives considered**:
- Single monolithic agent
- 10+ specialised agents
- ViNG's exact named agents including Competitor
- Inline wiki maintenance inside Troubleshooting Agent (no separate maintainer)

**Reason**: Six is NetoAI's documented operator-facing agent count. Each has a distinct purpose. Competitor Analysis is sales/marketing, not network ops. The Wiki Maintainer is split out because its trigger (`situation.closed` + `tick.weekly`) and its tooling (git commits to wiki, embedding refresh, lint passes) are orthogonal to the operational six — bundling it inside Troubleshooting muddies the agent's responsibility model. The Wiki Maintainer is the **7th process-registered agent** and counts in health-strip dots, agent metrics, and `/agents` listings.

**Reversible?**: Easy. New agents drop in via the agent interface.

---

## D-009 — GPT-OSS-120b as the only LLM

**Decision**: GPT-OSS-120b via LiteLLM. No Groq, no NVIDIA NIM, no local TSLAM-4B inference.

**Alternatives considered**:
- Local TSLAM-4B (NetoAI's open-sourced telecom model)
- Groq Llama 3.3 70B with NIM fallback
- Multi-tier (small for triage, large for hard cases)

**Reason**: GPT-OSS-120b available with unlimited usage. Cloud LLM is faster than local 4B model on RAM-limited laptop. Single LLM avoids tier-routing complexity. TSLAM-4B path stays open for future edge-deployment story.

**Reversible?**: Easy. LiteLLM is a swappable proxy — change one config to switch LLMs.

---

## D-010 — T-VEC embeddings for retrieval

**Decision**: NetoAI's open-sourced T-VEC telecom-tuned embedding model (HuggingFace). CPU inference.

**Alternatives considered**:
- General-purpose `all-MiniLM-L6-v2`
- OpenAI embeddings via API
- Cohere embed v3

**Reason**: Telecom acronyms tokenise badly under general models. T-VEC scores 0.938 on telecom benchmarks. Free, open-sourced, runs on CPU. NetoAI parity — they literally use this.

**Reversible?**: Easy. Swap embedding model behind a single function.

---

## D-011 — pgvector as vector store

**Decision**: pgvector extension on Postgres for all embedding storage.

**Alternatives considered**:
- Qdrant standalone
- Chroma
- sqlite-vss
- FAISS without server
- Milvus

**Reason**: One database for relational + vectors. Native joins between vector matches and metadata (vendor, region, layer, recency). Postgres already required for telemetry and BSS. No additional ops surface.

**Reversible?**: Medium. Migrating embedding storage requires re-embedding all wiki pages.

---

## D-012 — Wiki-shaped case-based learning

**Decision**: LLM-maintained markdown wiki as the canonical brain. pgvector retrieves wiki pages for prompt context. Wiki is hint, never authority.

**Alternatives considered**:
- Pure vector DB (cases as opaque rows)
- Per-fault runbooks only (no learning)
- Symbolic rule engine learned from cases

**Reason**: Markdown wiki is human-readable, operator-editable, git-versioned, naturally graph-shaped via links. Vector DB alone is opaque — operators can't inspect the brain. Telco operators already trust documentation; auto-maintained runbook is culturally correct.

**Reversible?**: Medium. Wiki content can be exported; structure can be re-shaped.

---

## D-013 — Strict promotion gates for wiki

**Decision**: Wiki entries written only when ALL pass: CLOSED + confidence HIGH + verdict MATCH + commands graded VALID + twin reconverged + zero rollbacks + zero safety overrides.

**Alternatives considered**:
- Write everything to wiki, mark quality after
- Write on close regardless of outcome
- Human review per promotion

**Reason**: Garbage diagnoses → garbage brain → confidently wrong system. Strict gates prevent confirmation-bias loop. The cost is slow learning. The cost of permissive promotion is catastrophic over time.

**Reversible?**: Easy to relax gates; impossible to retroactively un-learn bad cases.

---

## D-014 — Cycle always runs (wiki never bypasses diagnosis)

**Decision**: Even when wiki retrieves a high-confidence past case, the full diagnosis cycle runs. Wiki is prompt context, never an answer.

**Alternatives considered**:
- Fast path: high-confidence retrieval skips diagnosis
- Hybrid: shortcut on golden-tier patterns only

**Reason**: Past symptoms can match present situations with different root causes. Skipping the cycle means committing wrong fixes at scale. Wiki provides faster, more confident reasoning — not bypassed reasoning.

**Reversible?**: Easy in theory; dangerous in practice. The "always run cycle" invariant is the foundation of safety.

---

## D-015 — HITL approval gate non-bypassable

**Decision**: Every NAPI execution requires explicit operator approval click in the UI. No auto-execution.

**Alternatives considered**:
- Auto-execute when confidence HIGH
- Approval only for low-confidence plans
- Configurable threshold

**Reason**: Telcos do not buy auto-execute systems. Regulators demand human accountability. SLA penalties for AI-caused outages are catastrophic. The 80% time saving comes from triage + planning, not from removing the human.

**Reversible?**: Easy to disable in code; the gate is a single check. Should never be disabled in real deployments.

---

## D-016 — Postgres + Neo4j + SQLite trio

**Decision**: Postgres for relational + vectors. Neo4j for graph. SQLite for audit.

**Alternatives considered**:
- All-Postgres (graph via recursive CTEs)
- All-Neo4j (relational via labelled nodes)
- All-SQLite (everything in one file)

**Reason**: Each database is best at one thing. Topology queries are vastly faster on Neo4j. Vector + relational joins are clean on Postgres+pgvector. SQLite audit is single-writer, easy to verify, file-based.

**Reversible?**: Hard. Schema migrations across databases are expensive.

---

## D-017 — Audit hash-chained

**Decision**: Each audit row contains hash of previous row. Tamper-evident. Daily root hash optional for external archiving.

**Alternatives considered**:
- Plain append-only log
- Merkle tree
- Blockchain
- WORM filesystem

**Reason**: Hash chain gives tamper evidence at minimal cost. Merkle tree is overkill at this scale. Blockchain irrelevant. WORM requires special infrastructure. Hash chain in SQLite is ~50 lines of code.

**Reversible?**: Easy to upgrade to Merkle later.

---

## D-018 — React + Vite for UI

**Decision**: React with Vite dev server. Direct calls to backend processes via CORS. No BFF.

**Alternatives considered**:
- Streamlit
- Next.js with server components
- React + dedicated BFF
- Vue or Svelte

**Reason**: React has the largest ecosystem for ops dashboards. Vite is fast for development. No BFF avoids one more process. CORS handled per backend. Streamlit is too opinionated for operator UIs. Next.js/SSR adds complexity for an internal tool.

**Reversible?**: Medium. UI rewrites are expensive but contained.

---

## D-019 — Prometheus + loguru, no OpenTelemetry, no Grafana

**Decision**: Prometheus metrics endpoint per process. Structured JSON logs via loguru. No OpenTelemetry. No Grafana. Operator UI Health tab summarises key metrics.

**Alternatives considered**:
- Full observability stack (OTel + Prom + Jaeger + Grafana)
- No observability — print statements
- Datadog or similar SaaS

**Reason**: OTel without a viewer is wasted work. Grafana adds a process for visualisation we can build into the operator UI instead. Prometheus metrics + structured logs cover the ops needs at this scale. Solo-dev simplicity.

**Reversible?**: Easy to add OTel later — SDK instrumentation can be retrofitted.

---

## D-020 — No OIDC, mTLS, Vault

**Decision**: Skip enterprise auth, mutual TLS, secret management.

**Alternatives considered**:
- Full OIDC via Keycloak
- mTLS between processes
- Vault for secrets

**Reason**: Single-user laptop deployment. Localhost-only services. `.env` for secrets is fine. These are production hardening concerns, not architecture concerns. Production path remains open via standard tooling.

**Reversible?**: Easy.

---

## D-021 — TMF compliance scope

**Decision**: Implement TMF-638 (Service Inventory), TMF-639 (Resource Inventory), TMF-640 (Service Activation), TMF-642 (Alarm), TMF-629 (Customer Inventory), TMF-676 (Trouble Ticket).

**Alternatives considered**:
- Only TMF-642 (minimum)
- All ~30 TMF Open APIs
- Just three (638/639/640) matching NetoAI's marketed claim

**Reason**: Six matches NetoAI's documented compliance plus adds Customer Inventory and Trouble Ticket which Customer Ops Agent needs. Realistic operator surface; not exhaustive.

**Reversible?**: Easy to add more APIs.

---

## D-022 — Markdown wiki commits to git

**Decision**: The wiki itself is a git repo. Every promotion is a commit.

**Alternatives considered**:
- Wiki in Postgres rows
- Wiki in object storage with versioning
- Plain filesystem, no versioning

**Reason**: Git gives version history, branching, diff, blame — for free. Operators can browse wiki history naturally. Rollback of wrong wiki edits is one git command.

**Reversible?**: Medium.

---

## D-023 — Pre-commit hooks always, GitHub Actions when second dev joins

**Decision**: Pre-commit runs ruff + mypy + fast pytest on every commit. GitHub Actions wired when another developer joins.

**Alternatives considered**:
- GitHub Actions from day one
- No pre-commit, only CI
- No automated checks

**Reason**: Pre-commit catches most issues locally. GitHub Actions is overhead for a solo developer. When a second contributor joins, Actions becomes the safety net for "you forgot pre-commit."

**Reversible?**: Easy.

---

## D-024 — Trunk-based development

**Decision**: Short-lived feature branches merged to main. No long-running release branches.

**Alternatives considered**:
- Git flow with develop + release branches
- Feature branches that live for weeks
- Direct commits to main

**Reason**: Solo or small team; trunk-based avoids merge hell. Short feature branches stay close to main. Main is always shippable in spirit.

**Reversible?**: Easy.

---

## D-025 — ADRs in `docs/adr/`

**Decision**: Every non-obvious architectural decision recorded as a numbered ADR.

**Alternatives considered**:
- Document decisions in code comments
- Inline in this decisions_log only
- No formal records

**Reason**: ADRs survive longer than this file. Future contributors (including future self) need the context. Each ADR is short — title, status, context, decision, consequences.

**Reversible?**: N/A — meta-process.

---

## D-026 — Two separate UIs (Operator Console + Sim Console)

**Decision**: Ship two independent React + Vite apps instead of one with a hidden "sim" tab. Operator Console on port 3030 (`ui/operator/`); Sim Console on port 3001 (`ui/sim/`). Shared utilities live in `ui/shared/`. CORS on the sim backend rejects the operator origin and vice versa.

**Alternatives considered**:
- Single app with a role-gated "Sim" tab
- Single app with build-time feature flag
- CLI-only fault injection (no sim UI at all)

**Reason**: The zero-cheat boundary is a load-bearing property of the project — the operator under test must not be able to see what fault was injected. A single bundle, even with a feature flag, ships the inject-client code somewhere where a misconfiguration or a curious browser devtools session could reach it. Splitting at build time means the operator's JS bundle literally does not contain a fault-injection client. Network-layer CORS adds defence-in-depth. Cost is small: a second `vite.config.ts` and a shared package extraction. The sim UI also unlocks demo ergonomics (topology graph, scenario chaining, telemetry tail) that would have bloated the operator console if bolted on.

**Reversible?**: Medium. Merging back to one app is mechanical but loses the bundle-level isolation; would require revisiting the zero-cheat enforcement story.
