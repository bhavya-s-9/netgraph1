# Audit Findings — MEDIUM + LOW (Full Enumeration)

Companion to `00-audit_2026-06-02.md` + `00-audit_fixes_2026-06-02.md`.

CRITICAL + HIGH already enumerated. This doc lists every MEDIUM + LOW per domain so nothing decays into transcript-only memory.

Per-finding format: **ID** — `file:line` — problem — fix direction.

---

## Sim backend (`src/sim/`)

### MEDIUM

- **SIM-M01** — `routes/scenarios.py:189-205` — `_require_inter_service_key` uses `!=` not `compare_digest`. Timing oracle. Fix: `secrets.compare_digest(x or "", settings.inter_service_key)`.
- **SIM-M02** — `internal_truth.py:236` — `ws.close(code=4401)` called before `accept()`; the WS code is ignored, becomes HTTP 403. Cosmetic but misleading. Accept first or document.
- **SIM-M03** — `scenarios/runner.py:347` — `active_runs()` filter inconsistent with cancel-path; failed-default-target run can't be cancelled (returns False with no clearer error). Add error code `"run_already_terminated"`.
- **SIM-M04** — `routes/scenarios.py:128` — `KeyError fault_by_id` mapped to 404 only on `inject`; unknown device + unknown fault returns `unknown_fault_id` masking the device problem. Validate device first.
- **SIM-M05** — `scenarios/engine.py:155` — `get_active` lex-sorts by `fault_id` — non-deterministic semantics if called by legacy paths. Remove or document as "first-by-insertion".
- **SIM-M06** — `telemetry/emitter.py:101` — `registry.all()` returns fresh copy each tick; `device.counters` mutated under no lock; concurrent `public_view()` may see partial counter state. Hold registry lock during counter step.
- **SIM-M07** — `scenarios/cascade_resolver.py:213` — `UnknownSelectorError` raised at runtime for typos in catalogue cascade YAML; not caught at load-time lints. Add catalogue lint for known selector vocabulary.
- **SIM-M08** — `scenarios/grader.py:215` — operator precedence in `idx if idx < n else n - 1 if n > 0 else 0`; optional-cardinality misses return n-1 not idx. Rewrite as explicit if/else.
- **SIM-M09** — `telemetry/snmp_emitter.py:170` — default varbinds set `ifIndex=0` when interface is None; ingest treats 0 as system-level. Skip the varbind when interface unknown.
- **SIM-M10** — `topology/builder.py:36,37` — `roles.py` import after `sr_overlay.py` (which imports `roles`). Works by accident. Reorder.
- **SIM-M11** — `scenarios/runner.py:386` — `if run.task.done(): return False` reads task state without lock; cancel race possible. Hold engine lock.
- **SIM-M12** — `scenarios/scenario_schema.py:166-170` validator allows `ref == i` edge case; would index current row mid-build. Tighten to `ref < i`.
- **SIM-M13** — `internal_truth.py:71` — queue maxsize 1000 per subscriber; drop-oldest warning log has no rate limit → log spam under load. Per-subscriber 1-Hz warn.
- **SIM-M14** — `telemetry/syslog_emitter.py:90` — `strftime("%e")` is glibc extension; raises on Windows. Use `%d` + strip leading zero.
- **SIM-M15** — `scenarios/loader.py:113` — `@lru_cache(maxsize=1)` catalogue cached forever; tests can't bust it via `_aggregate_raw` mutation. Add a `_invalidate_catalogue_cache()` test helper.
- **SIM-M16** — `scenarios/engine.py:357` — `asyncio.get_event_loop()` inside sync helper invoked from async-locked path; Py 3.12 deprecation + fails with no current loop. Use `asyncio.get_running_loop()`.

### LOW

- **SIM-L01** — `scenarios/runner.py:106-117` — `by_random_global` with `role` re-uses `by_role_global` path but ignores `sel.region`. Confusing dual semantics. Document or wire region filter.
- **SIM-L02** — `routes/scenarios.py:155` — response echoes raw `auto_clear_seconds` (max 86400 = 1 day) with no warning. Cap or log.
- **SIM-L03** — `internal_truth.py:147` — `cleared_by` schema drift between dataclass (Optional) and public emitter signature (str). Align.
- **SIM-L04** — `telemetry/syslog_emitter.py:216` — `_vendor_process_pid` uses Python `hash()` which is PYTHONHASHSEED-randomized; PID varies across restarts. Use blake2b like topology builder.
- **SIM-L05** — `verdict_emitter.py` — `emit_ticket` exists but has no caller in `src/sim/`. Dead code or missing wire-up.
- **SIM-L06** — `scenarios/runner.py:267` — `started_mono` ok, but offset=0 still calls `asyncio.sleep(0)`. Skip when offset is zero.
- **SIM-L07** — `scenarios/scenario_schema.py:97` — `duration_seconds: int` in step schema but `float` in inject route (`scenarios.py:40`). Inconsistency — can't express sub-second auto-clear in scenarios. Pick one.
- **SIM-L08** — `topology/builder.py:37,38` — Local imports of `roles` referenced earlier at `sr_overlay`. Reorder.
- **SIM-L09** — `routes/topology.py:108` — `device in (l.device_a, l.device_b)` linear scan per request; O(L) hot path. Build adjacency index in state.
- **SIM-L10** — `main.py:42` — `TelemetryEmitter(sink=None, …)` always created even when `SIM_EMITTER_ENABLED=0`. Dead object. Gate construction.
- **SIM-L11** — `tests/sim/test_iter9_routes.py:191` — Test awaits `_schedule_auto_clear` directly; production path uses `create_task`. Masks GC bug. Use `create_task` in test.
- **SIM-L12** — No test covers `by_link_endpoint` selector. Add.
- **SIM-L13** — No test covers `_revert_state_mutations` clearing one fault while another active. Add.
- **SIM-L14** — No test covers `by_neighbour` runner selector. Add.
- **SIM-L15** — `scenarios/cascade_resolver.py:54` — `MAX_TOTAL_TARGETS=1000` enforced only in `resolve_all`, not in `_schedule_cascade`. Per-step `_cap` truncates at 200 indirectly. Document.
- **SIM-L16** — `state.py:31` — `get_state` returns `SimState` while holding `_lock`; immediately releases; external mutation sidesteps the lock. Lock is theatre. Either deep-copy or document immutability contract.
- **SIM-L17** — `docs_netgraph/02-scenarios_catalogue.md` documents `by_link_endpoint` but selector not implemented. Doc drift.
- **SIM-L18** — Catalogue `agent_fixable` field exists in schema but no sim-side code reads it. Dead schema field or missing filter.

---

## Agents backend (`src/agents/`)

### MEDIUM

- **AGT-M01** — `_base_agent.py:50-61` — `_load_prompt_pack` reads disk every constructor call. Cache in module dict.
- **AGT-M02** — `llm/loop.py:191-195` — `UnknownToolError` aborts the round with no recovery. Return tool-error into next round (soft "did you mean…?").
- **AGT-M03** — `dispatcher.py:82-98` — `_safe_summary` replaces list/dict with `<dict keys=…>` placeholder, losing audit structure. Trim to first N items, keep shape.
- **AGT-M04** — `dispatcher.py:130-143` — `AGENT_STARTED` has no `started_at` separate from `recorded_at`. Add explicit `started_at`.
- **AGT-M05** — `sessions.py:32-41` — `scope_devices_hash` hashes empty list to a constant; combined with default `user_id="operator"` (chat.py:90-91) all unauthenticated traffic shares one session. Require auth before session creation.
- **AGT-M06** — `routes/chat.py:135-218` — `/agents/chat` doesn't authenticate; `user_id` defaults to `"operator"`. Require auth header.
- **AGT-M07** — `routes/chat.py:189-191` — `BusEvent(topic="chat.dispatch")` dispatched but `chat.dispatch` isn't in any agent's `topics`. Only direct-dispatch path makes this work. Factor `dispatch_direct(agent, payload)` helper.
- **AGT-M08** — `path/agent.py:45`, `sellable_bw/agent.py:41` — silent `state.scope_devices[:10]` cap; LLM produces incomplete answers when scope > 10. Surface cap in prompt or paginate.
- **AGT-M09** — `routes/chat.py:221-241` — fallback markdown interpolates `req.scope_devices` directly into rendered text — markdown injection vector for operator-controlled scope. Escape.
- **AGT-M10** — `tools/napi_tools.py:38,62,84` — scope check fires only when key is exactly `"device"`. Catalogue uses `target`/`hostname`/`node_id` for many intents. Check aliases.
- **AGT-M11** — `tools/twin_tools.py:214-237` + `scope_enforcement_audit.py:88-96` — `twin_what_if` sets `body["scope_devices"]` but doesn't validate per-mutation device against scope. Validate before send.
- **AGT-M12** — `audit/chain.py:117-120` — `_bootstrap_schema` runs on every `AuditWriter` init. Harmless but wasteful in tests. Move to lifespan.
- **AGT-M13** — `orchestrator/scheduler.py:49` — `get_bus()` captured at construction; `reset_bus()` (test helper) leaves stale reference. Lazy-resolve per tick.
- **AGT-M14** — `scheduler.py:_next_weekly_iso` — uses `<=` not `<`; boot at exactly Sunday 02:00:00 UTC skips a week. Use `<`.
- **AGT-M15** — `wiki_maintainer/lint.py:127-131` — `_rule_contradictions` first-branch condition is impossible (`path.name.startswith("situations/")`). Dead first branch. Drop or fix.
- **AGT-M16** — `lint.py:357-358` — `_rule_orphans` archives pages by rename, breaking inbound links. Rewrite linkers or use archive-suffix mapping.
- **AGT-M17** — `lint.py:212` — `findings[-1].action = "archived"` reassignment dead; `sev` already implies archive path.
- **AGT-M18** — `promotion.py:33-42` — `PromotionDecision.gate` Literal type covers more values than the function actually returns. Tighten or document.
- **AGT-M19** — `wiki_maintainer/writer.py:101` — `refresh_embeddings` opens new pg connection per call; bypasses twin's shared pool. Use `get_pg()`.
- **AGT-M20** — `wiki_maintainer/writer.py:74-79` — git author env from constants; validate if ever sourced from settings.
- **AGT-M21** — `approval/routes.py:64-80` — no retry on `_napi_set_plan_state`; one transient 502 fails the approval. Add idempotency header + retry.
- **AGT-M22** — `approval/routes.py:51-57` — `PlanProposalRequest.agent_name` is public field; spoofable in audit. Verify against registered agents.

### LOW

- **AGT-L01** — `runs/routes.py:198` — status `in_flight` vs spec `RUNNING`. Cosmetic.
- **AGT-L02** — `agent_base.py:32` — `AgentResultStatus.ESCALATED` defined but never set; only dispatcher emits `SITUATION_ESCALATED` separately. Either wire or remove.
- **AGT-L03** — `_base_agent.py:243-246` — `_extract_confidence` accepts only uppercase `HIGH/MEDIUM/LOW`; some prompts emit `High`/`Med`. Normalise.
- **AGT-L04** — `__init__.py:48` — `bootstrap_agents` comment claims swallow-on-duplicate but `Registry.register` actually raises. Comment misleading.
- **AGT-L05** — `path/agent.py:23`, `sellable_bw/agent.py:23` — `topics` declared but chat-route bypasses bus; never published. Delete or wire.
- **AGT-L06** — `embeddings/tvec.py:64-65` — `_PseudoEncoder` is deterministic fallback; silent quality regression if load fails. Surface to `/agents/trust-metrics`.
- **AGT-L07** — `loop.py:180-184` — `ToolLoopExhausted` raised when LLM returns truthy `{}` final_output. Document.
- **AGT-L08** — `scope_enforcement_audit.py` lives in `src/agents/` tree; move under `tests/agents/`.
- **AGT-L09** — `nl_router.py:152` — catches only `LLMError`; `httpx.ReadTimeout` propagates and kills chat. Catch `Exception`.
- **AGT-L10** — `trust/metrics.py:261` — TODO Brier calibration stub; always returns `status="stale"`. Misleading.
- **AGT-L11** — `customer_ops/agent.py:64` — `escalate_on_error = False`; SLA renegotiation silently dropped on LLM failure. Re-evaluate.
- **AGT-L12** — `path/agent.py:39`, `sellable_bw/agent.py:36` — `prefetch` does in-hot-path import with `defensive ImportError`; module-level import would surface boot-time failure.
- **AGT-L13** — Test gaps: zero-cheat `fault_id` regression, multi-worker scheduler dedup, EventBus FIFO contract under drop-oldest, HITL token replay, tool-call schema mismatch, ReasoningMode override invalid values. Add before next iteration.

---

## Twin + Ingest (`src/twin/`, `src/ingest/`)

### MEDIUM

- **TWN-M01** — `twin/store/neo4j_client.py:164` — `except (Neo4jError, OSError, Exception)`; redundant + swallows broad. Just `except Exception`.
- **TWN-M02** — `ingest/telemetry_pg.py:51,57-60` — `_seen_dates` cache never invalidated; long-running process accumulates; partition drop externally breaks inserts silently. TTL or drop-on-error.
- **TWN-M03** — `ingest/pipeline.py:161-162` — `record_state_event` is sync psycopg called from async handler; blocks event loop. `asyncio.to_thread`.
- **TWN-M04** — `ingest/link_state_events.py:107-122` — Same blocking issue + new connection per alarm.
- **TWN-M05** — `twin/whatif/engine.py:117` — silently drops links whose peer not in device list (tenant mismatch). Map view undercounts. Log + metric.
- **TWN-M06** — `twin/store/postgres_client.py:138` — `WHERE %s = ANY(primary_path) OR %s = ANY(backup_path)` no GIN index; full table scan per call. Add index.
- **TWN-M07** — `twin/historian.py:127-131` — `_post_batches` catches `httpx.HTTPError` and continues; partial 4xx leaves gaps in synthetic backfill. Surface partial.
- **TWN-M08** — `twin/forecast.py:52-67` — `linregress` returns `(0,0,0)` for n<2; caller at 116-122 returns result with `r²=0` and slope=0 — looks fitted. Surface `insufficient_data`.
- **TWN-M09** — `twin/forecast.py:90-96` — `project_breach` for current_value≥threshold + slope≤0 returns ETA=0; should be reverse case. Handle explicitly.
- **TWN-M10** — `ingest/correlator.py:144` — `PRIMACY_TABLE.get(headline.alarm_type, headline.primacy)` redundant fallback; masks stored-vs-canonical disagreement. Log mismatch.
- **TWN-M11** — `ingest/state_machine.py:268` — `_recovery_matches_headline` doesn't account for headline migration mid-cluster. Document or handle.
- **TWN-M12** — `twin/routes/whatif.py:32` — `_SCENARIOS` module dict; multi-worker uvicorn sees different lists per worker. Postgres or warn `--workers 1`.
- **TWN-M13** — `twin/routes/topology.py:55-69` — `/topology/impact/{h}` issues `await pg.get_customer(cid)` per customer in series. Single `WHERE id = ANY(%s)` query.
- **TWN-M14** — `twin/store/neo4j_client.py:177-197` — `get_device` doesn't accept `links` flag; route issues second query. Combine.
- **TWN-M15** — `twin/store/neo4j_client.py:264-273` — `links_of` returns both directions; UI sees duplicate links. `WHERE startNode(r) = d` or canonical lex sort.
- **TWN-M16** — `twin/sync.py:46-47` — `unknown_device` returns 200 with status; Ingest counts it as posted. Return 404 + dead-letter path.
- **TWN-M17** — `twin/historian.py:127` — catches `asyncio.CancelledError` and swallows; should re-raise. Cancellation bypassed at shutdown.

### LOW

- **TWN-L01** — `twin/ws_hub.py:79-81` — `reset_hub()` doesn't drain subscribers; in-flight generators dangle. Drain on reset.
- **TWN-L02** — `ingest/store.py:81-93` — `list_situations` Python-side sort per call; O(N log N) at the situations cap. Server-side ORDER BY.
- **TWN-L03** — `ingest/dedup.py:30-41` — `_DEFAULT_OVERRIDES` MappingProxyType vs dict copy semantics. Cosmetic.
- **TWN-L04** — `twin/historian.py:163-164` — `_parse_iso` uses `.replace("Z", "+00:00")`; fails for sub-second precision with "Z". Use `datetime.fromisoformat` once Py 3.11+ baseline confirmed.
- **TWN-L05** — `twin/main.py:51,56-61` — `_READY` mutable-bool hack; never refreshes after first true. Live readiness check.
- **TWN-L06** — `ingest/main.py:26` — `"iteration": "3"` hardcoded; codebase on Iter 10+. Drop or read from manifest.
- **TWN-L07** — `twin/main.py:48` — Same hardcoded iteration string.
- **TWN-L08** — `ingest/normalizers/syslog.py:178` — `on\s+([A-Za-z][\w/\-]+)` matches "on FRIDAY". Tighten anchor or use vendor-specific patterns.
- **TWN-L09** — `ingest/normalizers/snmp.py:107` — `isinstance(interface, str | type(None))` unusual. `interface is None or isinstance(interface, str)`.
- **TWN-L10** — `twin/store/neo4j_client.py:81-87` — `Neo4jHealth` dataclass `slots=True` blocks debugger introspection. Cosmetic.
- **TWN-L11** — `ingest/pipeline.py:184-185` — `_push_twin_sync` only on first PROMOTED transition; subsequent property changes don't push. Document or expand.
- **TWN-L12** — `ingest/routes/situations.py:65-75` — `_serialize` omits `evidence`/`member_alarm_ids`/`promotion_history` on list view; detail-only addition undocumented.
- **TWN-L13** — `twin/routes/topology.py:23-26` — `count` vs `/topology/links` `total` + `count` schema drift. Pick one shape.
- **TWN-L14** — Test gap: `set_link_property` / `set_device_property` rejection of unsafe property names.
- **TWN-L15** — Test gap: `WhatIfEngine` `routing_mode="sr_policy"` with no SR edges.
- **TWN-L16** — Test gap: `record_state_event` blocking event loop when Postgres unreachable.
- **TWN-L17** — Test gap: dedup `_purge_oldest` LRU semantics regression.
- **TWN-L18** — `migrations/neo4j/002_sr_flexalgo_and_latency.cypher` no rollback; `migrations/neo4j/apply.py` no `down()`. Document as one-way.

---

## NAPI + Verdict + Common (`src/napi/`, `src/verdict_oracle/`, `src/common/`)

### MEDIUM

- **NAP-M01** — `napi/main.py:66` — `app.router.lifespan_context = _lifespan` overwrites factory lifespan after wiring. Pass `lifespan=_lifespan` into `create_app`.
- **NAP-M02** — `common/auth.py:69-81` — `_resolve_tenant` returns tuple on error vs str on success. Sentinel or raise.
- **NAP-M03** — `napi/plans/store.py:19-59` — `_ensure_table` runs every call. Move to lifespan.
- **NAP-M04** — `napi/plans/store.py:182-198` — `expire_due_plans` defined but never scheduled. Plans pile up in AWAITING_APPROVAL.
- **NAP-M05** — `verdict_oracle/store.py:67-71` — `_pending` deque drops oldest at 10k but `_tickets` dict unbounded. Memory leak.
- **NAP-M06** — `verdict_oracle/canonicalisation.py:94-95` — `intents_equivalent(None, None)` returns True; misuse risk in scorer.
- **NAP-M07** — `verdict_oracle/scorer.py:46-54` — `cleared_by == "operator_clear"` magic string; no shared enum.
- **NAP-M08** — `verdict_oracle/scorer.py:99-105` — threshold `ratio >= 0.66`; 2-of-3 PARTIAL_MATCH but 2-of-4 MISMATCH. Verify spec.
- **NAP-M09** — `napi/renderer.py:30-37` — `_ENV.globals["enumerate"] = enumerate` injects Python builtin into sandboxed Jinja. Document.
- **NAP-M10** — `napi/renderer.py:81-110` — `render` catches every Exception as RenderError hiding cause. Structured log before re-raise.
- **NAP-M11** — `napi/safety/expr.py:165` — `_resolve("None")` dead branch (Python AST constants `None` to `ast.Constant`). Remove.
- **NAP-M12** — `common/idempotency.py` — module is docstring-only despite Iter-3 promise. Wire DB plumbing.
- **NAP-M13** — `common/tmf_models.py:115-117` — `"shuttingdown"` should be `"shuttingDown"` per TMF spec.
- **NAP-M14** — `common/tmf_models.py:167-170` — `"cancelled"` not in TMF-638 v4. Verify state list.
- **NAP-M15** — `common/http_client.py:25` — default `read=10.0s` shorter than NAPI default_sla; long ops timeout 3× then raise. Raise default to 30s.
- **NAP-M16** — `napi/snapshots/store.py:101-113` — bare `except httpx.HTTPError: …={}` masks unreachable Twin/Sim; rollback restores empty state later. Raise or mark snapshot degraded.
- **NAP-M17** — `napi/executor.py:70-73` — self-transition `EXECUTING → EXECUTING` to attach `snapshot_id` defeats race protection.
- **NAP-M18** — `napi/routes/plans.py:100-155` — Approval endpoint doesn't require `X-Approver-User-Id`; NULL approver_user_id allowed. Required per spec.
- **NAP-M19** — `napi/plans/store.py:201-236` — `_row_to_plan` doesn't preserve tzinfo; naive vs aware comparison raises TypeError in `is_expired`. Force `replace(tzinfo=UTC)`.
- **NAP-M20** — `napi/main.py:31-40` — `_readiness` mutates module dict not safe under concurrent calls. asyncio.Lock or atomic flag.
- **NAP-M21** — `common/auth.py:103-115` — OPTIONS preflight bypass sets default tenant; non-OPTIONS paths using `request.state.tenant_id` get default. Breaks NR3 multi-tenant.

### LOW

- **NAP-L01** — `napi/catalogue.py:42` — `Intent` model `extra="forbid"` but `IntentParam` `extra="allow"`. Inconsistent.
- **NAP-L02** — `common/config.py:69` — `inter_service_key` default `"local-dev-shared-key"`; no startup check refuses default in prod.
- **NAP-L03** — `napi/safety/expr.py:107-115` — Chained comparison `_h_compare` evaluates right-hand even after False. Functional but wasteful.
- **NAP-L04** — `napi/plans/token.py:24` — `bcrypt.gensalt(rounds=12)` fine; document 72-byte input limit so nobody bumps to 128-char tokens.
- **NAP-L05** — `verdict_oracle/store.py:73-76` — `add_ticket` silently overwrites duplicates. Reject or log.
- **NAP-L06** — `napi/routes/snapshots.py:20-23` — no tenant header forwarding; inherits default.
- **NAP-L07** — `napi/routes/tmf640.py:42-65` — Stub returns 202 with no queue. Misleading TMF behavior.
- **NAP-L08** — `napi/safety/functions.py:42-46` — `creates_loop` hard-coded False — universal precondition bypass. Mark `NotImplementedError` or document placeholder.
- **NAP-L09** — `napi/safety/functions.py:60-64` — `now()` lazy-imports `time`. Hoist.
- **NAP-L10** — `napi/templates/__init__.py:17-26` — `lru_cache(maxsize=8)` caches mutable dicts; caller mutation poisons cache. Make immutable.
- **NAP-L11** — `napi/snapshots/store.py:317` — `_ = psycopg` dead suppress. Remove.
- **NAP-L12** — `common/http_client.py:108-110` — `_ = asyncio` dead import. Remove.
- **NAP-L13** — `napi/safety/expr.py:192-193` — `_FUNC_RE` regex defined but never used. Dead.
- **NAP-L14** — `napi/routes/intents.py:113` — `_ = get_driver` dead alias. Remove.
- **NAP-L15** — Test gaps: `transition_atomic` race, `restore` partial failure, executor dual-failure, session-cookie validation, Verdict Oracle auth bypass via inter-service key, schema drift for `change_flex_algo_membership`, OVERRIDE_REQUIRED path through approval.
- **NAP-L16** — `napi/main.py:47-52` — Startup catches Exception and continues; Postgres-down boot still serves but every plan endpoint 500s. Fail-fast or gate behind readiness.

---

## Operator UI (`ui/src/`, `ui/shared/`)

### MEDIUM

- **OPU-M01** — `components/operations/SituationRow.tsx:33-44` — `<tr>` with `tabIndex={0}` + onClick/onKeyDown but not a button; screen readers announce "row". Use `role="button"` + `aria-pressed`.
- **OPU-M02** — `components/map/MapPage.tsx:47-60` — Builds three new arrays per render → canvas useMemo always recomputes. Memoize.
- **OPU-M03** — `hooks/useChatSession.ts:99` — `session_id: scope.key` collides with server UUIDs. Let server mint.
- **OPU-M04** — `lib/api.ts:339-345` — chat-stream 404 fallback sends `{session_id, route}` to `/agents/chat` which doesn't accept; Pydantic strict would 422. Strip UI-only fields.
- **OPU-M05** — `components/diagnostics/DiagnosticsPage.tsx:40-44` — `evidenceDevices` regex matches UUIDs/hashes/session ids. Tighten or use a hostname format check.
- **OPU-M06** — `hooks/useChatSession.ts:41-45` — Module-scoped counter for id; collides under microtask race. `crypto.randomUUID()`.
- **OPU-M07** — `hooks/useChatSession.ts:115-122` — On error event the for-await continues; late events overwrite error message. `break`.
- **OPU-M08** — `components/diagnostics/ApprovalActionBar.tsx:34-36` — `MIN_REASON=20` client-side only; server accepts empty. Move to server.
- **OPU-M09** — `components/shell/ApprovalBanner.tsx:28` — `role="alert"` announces every poll cycle even unchanged. Mount only on transitions.
- **OPU-M10** — `lib/api.ts:255-258` + `hooks/useAudit.ts:170-180` — Verify error silently swaps in synthetic OK verdict. Distinguish UNKNOWN.
- **OPU-M11** — `components/audit/AuditPage.tsx:38-46` — Filter forces uppercase prefix; future lowercase event types break silently.
- **OPU-M12** — `components/audit/AuditFilters.tsx:24-26` — No debounce on filter input; thunder requests if server-side filter ships later.
- **OPU-M13** — `components/whatif/MutationBuilder.tsx:76,78,82,84,86` — `Number(d.metric)` on empty string → `NaN` silently submitted. Validate.
- **OPU-M14** — `hooks/useTopology.ts:89-92` — Polling has no error backoff; failed endpoint hammered every 30s.
- **OPU-M15** — `hooks/useSituations.ts:51-54` — Same: 5s poll no backoff.
- **OPU-M16** — `components/chat/ChatPane.tsx:24-28` — `localStorage` read in render throws in private windows. Try/catch.
- **OPU-M17** — `components/chat/ChatPane.tsx:41-45` — Auto-scroll on every messages change overrides user scrolling. Only scroll if near bottom.
- **OPU-M18** — `lib/api.ts:482-493` — `whatIf` POST no timeout. AbortController + 60s.
- **OPU-M19** — `components/predictive/PredictivePage.tsx:13-14` — Stale fetch may overwrite new fetch (no request-id guard).
- **OPU-M20** — `components/diagnostics/DiagnosisPanel.tsx:31` — `<code>` shows raw `reference` URI; React escapes but no `href`. Document.
- **OPU-M21** — `components/diagnostics/WikiRelatedPanel.tsx:121` — `href={#${hit.page_path}}` just anchor jump, not wiki navigation. Wire to real route or disable.
- **OPU-M22** — `hooks/useAudit.ts:178` — Synthetic OK uses `events.length` from previous fetch; misleading.
- **OPU-M23** — `ui/shared/topology/TopologyCanvas.tsx:46-48` — `project(lat, lon)` ignores Earth curvature. Acceptable for demo; document.

### LOW

- **OPU-L01** — `lib/api.ts:62-66` — `local-dev-shared-key` fallback committed. Dev-only but flagged.
- **OPU-L02** — `components/chat/MarkdownBubble.tsx:69-89` — `CollapsibleSection` defaults open; no collapse benefit on first view.
- **OPU-L03** — `routes/Health.tsx:31` — `String(e)` returns useless "TypeError: Failed to fetch". Use `.message`.
- **OPU-L04** — `routes/Health.tsx:62-65` — Tailwind classes `text-status-closedOk` / `text-status-escalated` not defined in `theme.css`. Render default.
- **OPU-L05** — `components/audit/AuditTable.tsx:32-46` — `<li>` with `role="button"` no `aria-selected`. Add.
- **OPU-L06** — `components/predictive/PredictionsList.tsx:42-53` — `li` role=button with inner `<button>` for Acknowledge — confusing tab order.
- **OPU-L07** — `components/whatif/ImpactReport.tsx:24-29` — JSON-encoded inline objects break narrow chat layout.
- **OPU-L08** — `components/agents/AgentGrid.tsx:39-42` — `AgentCard` key on `agent.name`; duplicates would warn + drop. Stable index suffix.
- **OPU-L09** — `hooks/useAlarmPredictions.ts:55-65` — Fixture hardcodes three predictions; acknowledge doesn't persist.
- **OPU-L10** — `components/operations/SituationRow.tsx:42-44` — `awaiting ? "animate-pulse"` pulses entire row. Use a pill.
- **OPU-L11** — `components/diagnostics/EvidenceChainPanel.tsx:21-23` — `JSON.stringify` values overflow grid cells. Truncate.
- **OPU-L12** — `lib/types.ts:266-287` — `MutationRequest` doesn't enforce `flex_algo_id` required for flex_algo mode. UI-level validate.
- **OPU-L13** — Test gaps: `useSituations` polling, `useTopology` fan-out, `WikiRelatedPanel` (broken), `useAudit` verifier mapping (broken), approvals POST, zero-cheat boundary assertion.
- **OPU-L14** — `ui/shared/topology/types.ts:32-37` — `FaultBadge.fault_id` type-level leak even though operator passes empty list. Split `OperatorFaultBadge` (covered in CRITICAL plan).
- **OPU-L15** — `lib/ws.ts` — `subscribe` dead code; no caller. Delete or mark stub.
- **OPU-L16** — `lib/types.ts:218-230` — `ForecastAction` Literal vs `ACTION_VAR` map drift would render undefined. Static assertion.
- **OPU-L17** — `components/chat/MarkdownBubble.tsx:91-130` — Plain markdown bubble no max-height; long responses push composer offscreen.

---

## Sim UI (`ui/sim/src/`)

### MEDIUM

- **SUI-M01** — `components/faults/FaultPreview.tsx:107-109` — `entry.description` rendered via text node (safe). Flag for future preview wiring: ensure no `dangerouslySetInnerHTML` regression.
- **SUI-M02** — `components/canvas/ContextMenu.tsx:75-128`, `components/faults/FaultInjectForm.tsx:340-350`, `routes/Reset.tsx:32-66` — Modals lack `role="dialog"`, `aria-labelledby`, focus trap, focus return.
- **SUI-M03** — `components/faults/FaultInjectForm.tsx:344-346` — Backdrop click closes mid-mutation. Block close while pending.
- **SUI-M04** — `components/canvas/FloatingDeviceCard.tsx:40-41`, `ContextMenu.tsx:72-73` — `window.innerWidth` not recomputed on resize. ResizeObserver or `position: fixed` clamp.
- **SUI-M05** — `lib/active_faults_store.ts:67-78` — `markReady()` before WS opens. Move into `onopen`.
- **SUI-M06** — `components/canvas/TopologyCanvas.tsx:362-405` — `setInterval` keeps firing when tab backgrounded. Gate on `visibilityState === "hidden"`.
- **SUI-M07** — `components/canvas/TopologyCanvas.tsx:46`, `routes/Topology.tsx:141-158`, `routes/Faults.tsx:122-134` — `onSelectLink` declared but never wired. Wire or remove.
- **SUI-M08** — `routes/Topology.tsx:46`, `Faults.tsx:43`, `Dashboard.tsx:163`, `FaultInjectForm.tsx:89` — Each creates fresh `{limit:3000}` literal; React Query queryKey hashes deep so cache works, but Dashboard distributes ungrouped on every render.
- **SUI-M09** — `routes/Dashboard.tsx:170-173` — `byVendor`/`byRole`/`byLinkType` distribute on every render. `useMemo`.
- **SUI-M10** — `routes/Telemetry.tsx:36-61` — `paused` dep on effect reopens WS on every toggle. Move to ref.
- **SUI-M11** — `routes/Telemetry.tsx:53` — `list.slice(0, MAX_FRAMES)` on every event. Ring buffer or chunked truncation.
- **SUI-M12** — `routes/Telemetry.tsx:63-72` — `filtered` computed during render; virtualizer relayouts every frame. Memoize.
- **SUI-M13** — `components/faults/ActiveFaultsTable.tsx:33` — `invalidateQueries({queryKey:["sim","faults","active"]})` no-op; active faults are WS-only. Remove.
- **SUI-M14** — `routes/Reset.tsx:101` — `qc.invalidateQueries()` invalidates everything including catalogue. Restrict.
- **SUI-M15** — `routes/Topology.tsx:115` — `error = sites.error ?? devices.error ?? …` works on Error|null but fails on `Error("")`. Acceptable.
- **SUI-M16** — `routes/Bss.tsx:22-26` — `regions` dropdown derived from current paginated page; chicken-and-egg. Fetch independently.
- **SUI-M17** — `components/faults/ActiveFaultsTable.tsx:62` — Row key `f.primary_device` only; multi-fault per device breaks React keys. `${f.primary_device}-${f.fault_id}`.
- **SUI-M18** — `routes/Topology.tsx:111` — `useEffect dep [hoverDevice]` no debounce; rapid hover → N concurrent fetches. Debounce 150ms.
- **SUI-M19** — `lib/api.ts` — None of the helpers accept `AbortSignal`; React Query signal unused. Pass through `simFetch`.

### LOW

- **SUI-L01** — `components/canvas/TopologyCanvas.tsx:157,206` vs `ui/shared/topology/TopologyCanvas.tsx:149,198` — DOWN colour + selection ring drift. Pick one.
- **SUI-L02** — `components/canvas/types.ts:9` `site: string` vs shared `site: string|null`. Type drift.
- **SUI-L03** — `lib/active_faults_store.ts:6-11` — Docstring says "WS does not replay history" but backend now sends snapshot. Update.
- **SUI-L04** — `routes/Reset.tsx:133` — Comment "Iterates `/sim/faults/active`" but actually iterates in-memory store. Fix copy.
- **SUI-L05** — `routes/Dashboard.tsx:227` — `info.devices/customers/services` vs `customers.data?.total` — verify backend `services` field.
- **SUI-L06** — `routes/Telemetry.tsx:11` — Zero tests in `ui/sim/`.
- **SUI-L07** — `components/faults/ScenarioRunner.tsx:60` — `setTimeout` cannot be cancelled mid-run.
- **SUI-L08** — `routes/Reset.tsx:107-110` — TODO for audit-chain integration.
- **SUI-L09** — `routes/Telemetry.tsx:168` — `Frame.alarm_type` rendered raw text (React-safe). Server must sanitise vendor templates.
- **SUI-L10** — `lib/ws.ts:61-78` — `subscribe()` generic helper dead today; no caller. Finish or remove.
- **SUI-L11** — `routes/Topology.tsx:188` — Link right-click defaults to `device_a` unconditionally. Pick by applicable role.

---

## Totals

- Sim backend: 16 MED + 18 LOW = 34
- Agents backend: 22 MED + 13 LOW = 35
- Twin + Ingest: 17 MED + 18 LOW = 35
- NAPI + Verdict + Common: 21 MED + 16 LOW = 37
- Operator UI: 23 MED + 17 LOW = 40
- Sim UI: 19 MED + 11 LOW = 30

**MED total: 118. LOW total: 93. Combined: 211.**

Combined with 37 CRITICAL + 95 HIGH in the main audit doc = **343** specific findings on disk (vs. ~329 headline from raw outputs — variance is per-domain rounding + a handful of cross-domain duplicates separated out here).
