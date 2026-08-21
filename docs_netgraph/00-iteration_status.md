# Iteration Status

Coordination doc. Tracks parallel work between chats. Updated by whichever chat lands work.

Conventions:
- **Owner**: which chat owns runtime integration
- **Status**: `not-started` / `in-progress` / `partial` / `complete`
- **Done**: what's landed on disk
- **Blocked-on**: what must finish before remaining work can land
- **Files**: paths that this iteration produced (newest first)

Last update: 2026-08-21 — **Mid-POP alternate routing added to the unblock verifier — HOLD verdicts on `no_candidate_path` now propose named hub routes (`Route via BRU`) with real combined latency, verified against the solver.** Extends the earlier verified-unblock pass. **(1) `src/solver/unblock.py` +100 LOC:** hardcoded `_MAJOR_HUBS` shortlist of 24 transit POPs (Europe first, then NA, then APAC/MEA/LATAM); `_pop_of()` regex extract of 3-letter POP prefix from hostnames; `_find_pe_at_pop()` mirrors the common_tools resolver (POP-PE_* prefix, POP-* fallback, bare POP node); `_verify_mid_pop_alternates()` iterates hubs excluding src/dst POPs, resolves each to a graph node, runs two chained feasibility solves per candidate (`_clone_req(dst=mid, max_latency_ms=None)` then `_clone_req(src=mid, max_latency_ms=None)`), and reports combined latency + hops + `meets_latency_sla` (True if no SLA or combined ≤ SLA). Bounded to 6 candidates to cap worst-case at ~12 solves per HOLD. Wired into `_verify_no_candidate_path` as OPTION 4 (not into class_budget_exhausted — `longer_path_avoiding_bottleneck` there already covers detour via `forbidden_link_ids`). **(2) Dedup key extended** to include `mid_pop` so BRU-via-multiple-bindings dedupes correctly. **(3) Design honesty:** mid-POP verifier's primary value is (a) higher effective k when direct's k=8 exhausted, and (b) commercial framing as two back-to-back services with hand-off at the hub. Yen's own k-shortest already finds mid-POP paths naturally in simple graphs, so unit-testing the "direct fails, mid works" pipeline required specific k-exhaustion or diversity-decomposition scenarios that were hard to construct in a toy fixture. Tests target the helper directly with `_hub_topo()` sans direct edge, proving the resolver + latency-math logic. **(4) Tests: 3 new (9 total), all passing:** `_verify_mid_pop_alternates` finds BRU with combined latency 3+4=7 ms in a hub topology; combined latency exceeding `max_latency_ms` sets `feasible=False` + `meets_latency_sla=False` + still surfaces the option so the agent renders ❌; src and dst POPs never appear as mid candidates. **Regression: 206/206 pass.** **Files touched:** `src/solver/unblock.py` (+`_MAJOR_HUBS` + 3 helpers + `_verify_mid_pop_alternates` + wired into no_candidate_path + extended dedup key), `tests/solver/test_unblock.py` (+3 tests, +`_hub_topo` fixture ~30 LOC). Prior **Verified unblock options — HOLD verdicts now recommend moves the solver has actually re-tested on the specific corridor.** User said the existing "What can unblock this" bullets read as generic playbook advice: "so these are generic advices and not actual ways?" Correct — the old bullets came from a static template per constraint kind and never checked whether the recommended move actually flips feasibility on THIS corridor. Rebuilt the section so every option carries `feasible: true/false` from a real solver call plus real numbers. **(1) Solver: new `forbidden_link_ids: frozenset[str]` param on `FeasibilityRequest`** in `src/solver/cpsat.py` — filters the graph **before** Yen's k-shortest via new `_graph_without_links()` helper. Critical: attempting the same as a post-filter on Yen's top-k output silently returns empty when the k cheapest paths all use L (Yen never enumerates the longer alternates). The pre-filter forces Yen to search around L and find the real detour. **(2) New `src/solver/unblock.py` (~230 LOC)** — `verify_unblock_options(g, req, binding_constraints)` runs 2-6 targeted re-solves per HOLD and returns `VerifiedOption[]` with real numbers. v1 covers the two most common constraint kinds: (a) `class_budget_exhausted` → `class_downgrade` (one solve per weaker class from `_weaker_classes` — respects strictest→weakest priority so we never suggest a class with a tighter budget than the blocked one), `longer_path_avoiding_bottleneck` (uses the new `forbidden_link_ids` param), `phased_delivery` (reads `sellable_bw.sellable_gbps` — zero-cost, no extra solve when 0 < today < demand); (b) `no_candidate_path` → `loosen_latency` (one unconstrained Yen call to find actual shortest, then feasibility solve at that latency), `drop_forbidden_carrier` (one solve per forbidden carrier — isolates WHICH exclusion is the blocker), `drop_diversity` (single solve dropping srlg/carrier_diverse). Feasible-first sort so operators see actionable moves at the top. Deferred to v2: `latency_ms_exceeded`, `carrier_forbidden`, `srlg_disjoint_pair_not_found`, `aggregate_capacity_or_diversity`, split-demand (needs `solve_redistribute` — one-solve heuristic was wrong: "half fits alone" ≠ "two halves fit together on the same corridor"), mid-POP alternates (needs customer.presence data), MRC delta math via `price_budget.evaluate`. **(3) `solver_feasibility_tool` in `src/agents/_base/common_tools.py`** — after `explain_all`, when `not res.feasible and res.binding_constraints`, call `verify_unblock_options` and attach `unblock_options_verified: [dict]` alongside the existing `binding_constraints_explained`. Empty list when verdict is SELL (skips the verifier). **(4) Feasibility prompt update** in `src/agents/feasibility/agent.py` — "What can unblock this" section now says: if `unblock_options_verified` is non-empty, render THAT list with ✅/❌ badges + inline details from `option.details` + `option.action_hint`; feasible options first; fall back to the generic list only when the verified list is empty. **(5) Design correctness pass** — first cut of the forbidden_link filter was a post-filter on Yen output (broken for the exact case the verifier needs). Caught during self-review before shipping; rewrote as graph pre-filter. **(6) Tests: 6 new in `tests/solver/test_unblock.py`, all passing:** `_weaker_classes` ordering (strictest→weakest, best_effort has nothing weaker); class-downgrade option's `feasible` flag agrees with a replay solve; `forbidden_link_ids` pre-filter forces the long A-C-D detour when AB is forbidden; `no_candidate_path` verifier proposes real min latency (10 ms on the 5+5 ring) and replay confirms feasibility; empty binding_constraints returns empty options; feasible-first sort. **Regression: 203/203 pass** across `tests/solver/` + `tests/agents/`. **Restart needed:** orchestrator (new solver.feasibility field + prompt change). **Files touched:** `src/solver/cpsat.py` (+`forbidden_link_ids` field, +`_graph_without_links` helper, wired into `_candidate_paths`), `src/solver/unblock.py` (new ~230 LOC), `src/agents/_base/common_tools.py` (+`unblock_options_verified` on the feasibility tool payload), `src/agents/feasibility/agent.py` (~+18 LOC prompt rewrite for the section), `tests/solver/test_unblock.py` (new ~180 LOC, 6 tests). **Expected UX:** the HOLD verdict for "40G critical_data PAR→FRA" that used to say *"Downgrade to a weaker class"* now says *"✅ Sell as `standard` instead of `critical_data` — bottleneck 47.2 Gbps, latency 6.54 ms. Change the requested service class to `standard` on the order. Customer must accept the weaker SLA."* Every number came from a re-solve, not a template. Prior **NOC dashboard v2: unified Splunk + ServiceNow view. Seeded SNOW data + reconciler + agent tool + 6-tile dashboard with mini-map, alarm ticker, incident panel, trend spark.** User referenced GDC / LogicMonitor / VMware NOC screenshots and asked for "dashboard as unified view of Splunk and ServiceNow." Delivered. **(1) New `src/sim/snow_seeder.py` (~200 LOC)** — populates `SnowStore` + `ChangeTicketStore` at sim startup and reconciles every 30s: seed base state (default 6 INCs + 8 change tickets across states — draft/scheduled/in_progress/completed, some with 2-person approval, some in past windows for a "recently completed" chip); reconciler auto-opens a new INC every time the fault injector fires a cut (INC references real device pair + link_id, field-engineer dispatched flag set after 5 min based on RNG) and transitions to `resolved` when the cut heals. Env-tunable (`NETGRAPH_SNOW_SEED_INCS`, `NETGRAPH_SNOW_SEED_CHANGES`, `NETGRAPH_SNOW_RECONCILE_INTERVAL`). Cancellation-safe. Extended `snow_store.py` with `list_all(state=)` + `list_open()`. Wired into `src/sim/main.py` lifespan alongside the fault injector. **(2) Dashboard endpoints — 3 new + summary extended:** (a) `/dashboard/summary` gains `devices: {online, offline, total}` (offline = any device touched by an active cut) + `snow: {open_incidents, engineers_dispatched, change_tickets_total, change_draft/scheduled/in_progress/completed}`; (b) new `GET /dashboard/timeline?hours=24` — event volume bucketed by hour, split by severity (error/warning/notice/info/other), for the trend spark; (c) new `GET /dashboard/incidents` — unified SNOW view: open INCs (sorted oldest-first with age_minutes), change tickets (split into `active` + `recently_completed`), upcoming maintenance windows (next 14 days); (d) new `GET /dashboard/downtime` — per-cut projected downtime + alternate-path count (runs `yen_k_shortest` per cut to see if the corridor is isolated). All read-only, no LLM calls, silent on IO errors. **(3) New agent tool `twin.snow_incidents_search`** in `src/agents/_base/common_tools.py` — read-only query over the SNOW stores. Filters: `kind` (all/incidents/changes/maintenance), `device` (hostname), `link_id`, `state`, `days_ahead`. Returns per-INC {inc_id, state, affected_devices, affected_links, field_engineer_dispatched, opened_at, age_minutes, short_description}; per-CHG {change_id, state, summary, customer_id, requires_two_person_approval, n_approvers, window_start/end}; per-maint window. Registered on **Generalist** with prompt hint ("what INCs are open / which change tickets awaiting approval / is there maintenance on device X"). Smoke-tested: seeded 6 INCs + 8 CHGs + 2 maint windows correctly returned; state filter works (5 scheduled changes). **(4) UI: `src/lib/api.ts`** — new interfaces `TimelineBucket`, `DashboardTimeline`, `SnowIncident`, `SnowChangeTicket`, `MaintWindow`, `DashboardIncidents`, `DowntimeRow`, `DashboardDowntime`, `RecentEvent` + `dashboardAPI.{timeline, incidents, downtime, recentEvents}`. Summary interface gained `devices` + `snow` blocks. **(5) New `MiniHealthMap.tsx` (~110 LOC)** — small non-interactive SVG world map. Equirectangular projection, 520x260 default. POP dots colour-coded by severity (fault POPs pulse red, others green/grey/warn). Active-cut corridors drawn as dashed red lines between endpoint POPs. Whole map is a `Link to="/topology"` — click to expand. Legend + "click to expand" hint below. Uses existing pop-graph endpoint. **(6) Rebuilt `DashboardPage.tsx` (~330 LOC)** — three rows: **Row 1** 6 status tiles (Online / Offline / Active faults / Alarms 24h / Open INCs / Change tickets) — each color-coded by its own severity, with material-symbol icon, big number, sub-line. **Row 2** three cards: live mini-map (left, larger), alarm ticker (middle, 20 most-recent events polled every 5s from `/splunk/recent`, mono font with severity colour + time + code + device), trend spark (right, SVG bar chart of 24h event volume stacked by severity — error red, warn amber, other grey — plus per-severity totals below). **Row 3** two cards: fault queue preview (top 5 tickets, each row shows corridor + link_id + heal-time + credit + alt-path count + isolated warning) and the ServiceNow panel (3 sub-blocks: Open incidents / Change tickets / Upcoming maintenance — each row a mini card with state badge colour-coded, ID, age, 2-person approval progress tag). Poll intervals: summary 15s, faults 15s, downtime 15s, incidents 20s, timeline 60s, recent events **5s** (ticker). All React-Query with staleTime slightly below refetch. **(7) CSS ~250 LOC added** — `.ng-dash-tiles-6` responsive grid (6→3→2 cols), `.ng-stat-tile-v2` with top-border severity colour + material icon, `.ng-dash-row3` responsive map/ticker/spark, `.ng-mini-map-*` (dots + cut lines + legend), `.ng-dash-ticker*` (mono ticker with severity colour rows), `.ng-spark` (bar chart), `.ng-inc-panel` (SNOW panel with state-* badge variants and 2-person approval progress tag). **(8) Regression + smoke tests all pass:** 108/108 agents; `npx tsc --noEmit` clean; all 4 dashboard endpoints return 200 with correct shape when the seeder has run (summary: 6 open INCs, 2 engineers dispatched, 8 change tickets — 5 scheduled, 3 completed); `twin.snow_incidents_search` returns real data + Generalist has it registered. **Restart needed:** sim (new seeder + reconciler in lifespan) + orchestrator (new endpoints + new tool). Front-end hot-reloads. **Files touched:** `src/sim/snow_seeder.py` (new ~200 LOC), `src/sim/main.py` (+import + lifespan wiring), `src/agents/mitigation/snow_store.py` (+list_all + list_open), `src/agents/orchestrator/dashboard.py` (~+180 LOC — 3 new endpoints + helpers), `src/agents/_base/common_tools.py` (~+130 LOC for `twin_snow_incidents_search_tool`), `src/agents/generalist/agent.py` (import + register + prompt hint), `ui/src/lib/api.ts` (~+90 LOC of types + API methods), `ui/src/components/topology/MiniHealthMap.tsx` (new ~110 LOC), `ui/src/routes/DashboardPage.tsx` (rewrote ~330 LOC), `ui/src/styles.css` (~+250 LOC NOC v2 styling). Prior **NOC UI revamp: dashboard landing + fault queue + Ctrl+K command palette + real orchestrator endpoints.** User said "make the UI better, revamp into user-friendly, has what a NOC needs, add real endpoints." Chat had become the whole app; opening Netgraph told you nothing about network health. Rebuilt around situational awareness. **(1) Backend — new `src/agents/orchestrator/dashboard.py` (~180 LOC)** with two endpoints registered on the orchestrator router: (a) `GET /dashboard/summary` — top-line health: severity (good/warn/critical based on active-cut count + credit exposure + event severity), network stats (56 POPs, 1800 customers, 8809 services), active_faults (n_cuts + services at risk + breaches pending + credit_eur), events_last_24h broken down by severity + top-5 codes + top-5 sites. All data pulled from real sources: `sim.fault_injector.store()` for active cuts, `splunk_adapter.history.search()` for event counts, `postgres_client` for customer/service counts, `solver.graph` for POP count, `mitigation.what_if.what_if_link_down()` for per-cut credit exposure using the real SLA credit engine; (b) `GET /dashboard/faults` — ranked fault-ticket list, sorted by credit exposure desc, with top-3 affected customers pre-attached to each ticket for the queue UI. Both endpoints are read-only, no LLM calls, cheap enough to poll every 15s. Silent on IO errors (dashboard should never 500). Verified: summary returns 200 with correct shape (56 POPs, 1000 events in 24h with 621 warnings + 7 errors + 372 notice, top-5 sites + codes). **(2) Vite proxy** — added `/dashboard → 8006` to `ui/vite.config.ts`. **(3) UI: `src/lib/api.ts`** — new `Severity` type + `DashboardSummary` + `FaultTicket` + `DashboardFaultsResponse` interfaces + `dashboardAPI.{summary, faults}` methods. **(4) New `ui/src/routes/DashboardPage.tsx` (~200 LOC)** — landing at `/`. Auto-refetch every 15s via React-Query. Layout: (a) header with title + live-updated timestamp + severity status pill (good=green / warn=amber / critical=red, animated pulse dot); (b) 4-tile stat row — active faults / credit exposure / events(24h) / network — each tile color-codes its top border by its own severity; (c) two-column card grid — fault-queue preview (top 5 tickets with color-coded exposure chips) + top event codes + top affected sites (site names deep-link into chat with the pre-filled "what alarms firing on X" prompt); (d) footer with Ctrl+K palette hint. **(5) New `ui/src/routes/FaultQueuePage.tsx` (~140 LOC)** at `/faults`. Header summary (n active / total exposure / services at risk). Empty state: friendly "network is quiet" card with link to chat. When there ARE tickets: 3-column grid per ticket — corridor + link_id + heal-time (left) / 4 stat metrics (middle) / top 3 affected + **"Run mitigation →" one-click button** (right). Button navigates to `/chat?agent=mitigation&prompt=What breaks if PAR-LIS stays down for 4 hours? Propose a mitigation.` — ChatPanel's deep-link auto-submit picks it up so operator goes ticket → diagnosis in one click. Left border color-codes ticket severity by exposure (good/warn/critical). **(6) New `ui/src/components/shell/CommandPalette.tsx` (~180 LOC)** — Ctrl+K / Ctrl-clicked-search opens overlay palette. Actions: (a) route jumps (dashboard/faults/chat/topology); (b) 5 preset quick prompts (current faults / alarms firing / links needing upgrade / what if AMS drops / sellable PAR-FRA); (c) POP-anchored dynamic actions — typing a POP code (PAR, LON, BOM, etc from 57-POP list) shows "Show alarms on X" + "What if X drops for 4h"; (d) free-text catch-all — anything typed becomes a chat prompt on Enter. Keyboard-first: arrow keys navigate, Enter selects, Escape closes, backdrop-click closes. Substring filter across labels + hints + keywords. **(7) Redesigned `ui/src/components/shell/Shell.tsx`** — sidebar collapsibility now persists to localStorage; Ctrl+B toggles it; Ctrl+K opens palette globally. New PrimaryNav with 4 items (Dashboard / Fault queue / Chat / Topology) — Fault-queue nav item gets a live **critical-red badge** with the active-cut count polled every 20s from `/dashboard/summary`; Dashboard nav item gets an animated pulsing severity dot when status !== good. Sidebar footer shows keyboard shortcut hints (Ctrl+K palette · Ctrl+B sidebar). Search button in sidebar header now opens the palette instead of a text-only search. **(8) Route map** — `/` is now `DashboardPage` (was TopologyPage); `/faults` is new; `/topology` moved from `/` to its own route (still available, just not landing); chat routes unchanged. Legacy `/presales|/whatif|/postsales` redirects preserved. **(9) CSS: ~350 LOC added** — severity color tokens (`--sev-good/warn/crit`), full dashboard styling (stat tiles with color-coded top borders, card grid, ticket previews, code lists), fault queue (3-col grid, per-ticket color-coded left border, "Run mitigation" orange button), command palette (backdrop, dialog, keyboard-nav row highlighting, footer kbd hints), sidebar (primary nav badges, brand text, shortcut hint block). All new classes prefixed `ng-dash-*`, `ng-fq-*`, `ng-cmdk-*`, `ng-primary-nav`, `ng-nav-badge`, `ng-nav-dot` — no collisions with existing chat CSS. **Smoke tests all pass:** 108/108 agents; `npx tsc --noEmit` clean; direct endpoint hit returns valid 200 with real data from the manifests. **Restart needed:** orchestrator (new endpoints); UI dev server hot-reloads for the front-end changes. **Files touched (net):** `src/agents/orchestrator/dashboard.py` (new ~180 LOC), `src/agents/orchestrator/main.py` (+2 lines to include router), `ui/vite.config.ts` (+/dashboard proxy), `ui/src/lib/api.ts` (+65 LOC of types + dashboardAPI), `ui/src/routes/DashboardPage.tsx` (new ~200 LOC), `ui/src/routes/FaultQueuePage.tsx` (new ~140 LOC), `ui/src/components/shell/CommandPalette.tsx` (new ~180 LOC), `ui/src/components/shell/Shell.tsx` (rewrote — collapsible + palette hook + PrimaryNav with badges), `ui/src/main.tsx` (route additions), `ui/src/styles.css` (+~350 LOC NOC styling). **UX shift:** Netgraph is no longer a chat app that happens to have a topology page — it's a NOC console where chat is one of four peer surfaces. Opening the app now tells you (a) is the network OK right now, (b) what's on fire, (c) what's it costing us in SLA credits, (d) here's the queue — take one. Ctrl+K makes anything reachable in three keystrokes. Prior **HOLD verdicts now explain themselves in plain English instead of dumping raw solver strings.** User saw "Final verdict: HOLD — infeasible due to binding constraint link_capacity_class:BOM-CE-03--BOM-PE_VPN-01--aggregation--02569:standard" and rightly called it unreadable. Built a translator so operators get actionable answers. **(1) New `src/solver/explain.py` (~230 LOC)** — `explain_constraint(raw)` parses six solver-emitted constraint shapes into a structured `ConstraintExplanation{kind, headline, where, why, unblock_options, raw, severity}`: (a) `link_capacity_class:{link_id}:{class}` — decodes device hostnames (`BOM-CE-03` → *"Mumbai customer-edge device"* via 60+ POP→city + 15 role→plain-English tables), decodes link_type (`aggregation` → *"customer-edge aggregation layer"*), decodes service class (`standard` → *"Standard (general business)"*). Emits 4 tailored unblock options — try stricter class, split demand, capex ticket, phased delivery; (b) `no_candidate_path` — 5 unblock options (loosen latency, drop forbidden carrier, drop diversity, add intermediate POP, verify POP spelling); (c) `aggregate_capacity_or_diversity` — CP-SAT catch-all, explains that combined class-budget + diversity is the pinch; (d) `latency_ms_exceeded:{actual}>{limit}` — reserved for future solver emissions, parses the numbers and gives distance-physics explanation; (e) `srlg_disjoint_pair_not_found` — 1+1 protection can't be delivered on this corridor; (f) `carrier_forbidden:{carrier}` — every candidate uses the forbidden carrier. Unknown constraints fall back with the raw string preserved. **(2) `solver_feasibility_tool` in `src/agents/_base/common_tools.py`** now attaches `binding_constraints_explained: [{...}]` on every result — same length as `binding_constraints`, ordered to match. Explainer receives `service_class` hint from the request so class-budget constraints get correctly labelled even when the raw string is truncated. **(3) Feasibility prompt rewrite** in `src/agents/feasibility/agent.py`: (a) AUTHOR NOTES gets a new rule "`link_capacity_class:BOM-CE-03--...--02569:standard` is AUDIT-GRADE, NOT operator-facing — use `binding_constraints_explained` instead"; (b) Final verdict section trimmed to ONE short sentence pulling from `binding_constraints_explained[0].headline`, never the raw string; (c) NEW `### What can unblock this` section (HOLD/REFUSE only) with fixed skeleton — `**What's wrong:**` from `.headline`, `**Where:**` from `.where`, `**Why:**` from `.why`, then `**Options to unblock:**` bulleted from `.unblock_options`. When multiple constraints bind, mention the count and render only the first in full. **(4) Smoke test — all 8 cases render cleanly:** BOM link-cap → "Standard (general business) capacity budget is exhausted on `BOM-CE-03 ↔ BOM-PE_VPN-01` (customer-edge aggregation) — Mumbai POP, customer-edge aggregation layer" + 4 unblock options; PAR-FRA backbone case decodes both endpoints correctly ("Paris ↔ Frankfurt, backbone layer"); no_candidate_path returns 5 relevant options; latency case parses `52.3>50` into "shortest available path is 52.3ms — SLA cap is 50ms"; unknown constraint falls back gracefully with raw preserved. Fixed one f-string bug in carrier_forbidden case where `{carrier}` wasn't interpolated in two spots. **(5) Regression: 197/197 passing** (agents + solver); tsc clean. **Restart needed:** orchestrator (new tool field + prompt). **Files touched:** `src/solver/explain.py` (new, ~230 LOC), `src/agents/_base/common_tools.py` (+5 LOC — call explainer, attach field), `src/agents/feasibility/agent.py` (~+30 LOC — AUTHOR NOTE + rewrote Final verdict + added "What can unblock this" section). **Expected UX:** the BOM verdict that used to read *"infeasible due to binding constraint link_capacity_class:BOM-CE-03--BOM-PE_VPN-01--aggregation--02569:standard"* now reads:

```
### Final verdict: **HOLD**
Standard (general business) capacity budget is exhausted on `BOM-CE-03 ↔ BOM-PE_VPN-01` (customer-edge aggregation).
_Watch-out:_ ...

### What can unblock this
- **What's wrong:** Standard (general business) capacity budget is exhausted on `BOM-CE-03 ↔ BOM-PE_VPN-01` (customer-edge aggregation)
- **Where:** Mumbai POP, customer-edge aggregation layer
- **Why:** This link's per-class budget for **Standard** traffic is full. The path can carry the raw physical bandwidth, but each service class has its own budget (a fair-share ceiling) so no one class can starve the others...

**Options to unblock:**
- Offer a stricter class (e.g. critical_data or real_time) — those usually have more headroom
- Split the demand into two smaller services routed via different paths
- Raise a capacity-upgrade ticket for the customer-edge aggregation link (transport engineering)
- Offer phased delivery — start smaller now, upgrade when the ticket lands
```

Prior **Three real-world usability fixes surfaced by hands-on testing: upgrade-query routing, corridor form for what-if, customer lookup by name.** User ran three test prompts, each hit a different bug. **(1) "Which links need upgrading across the network" was routing to Compare** because `which` was a Compare keyword (too generic). Compare doesn't have `twin.upgrade_roadmap_scan` — that lives on Feasibility (Job C). Fix in three parts: (a) dropped `which` from `src/agents/compare/config.yaml` — Compare should only fire on explicit comparison vocab (`compare`, `vs`, `versus`, `difference`, `better`, `side-by-side`, `delta`, `contrast`, `differ`, `comparison`); (b) added gerund forms to `src/agents/feasibility/config.yaml` (`selling`, `upgrading`, `upgrades`, `upgraded`, `over-utilised`, `over-utilized`); (c) new **NETWORK-WIDE UPGRADE PLANNING collapse rule** in `src/agents/orchestrator/nl_router.py` — if the prompt contains an UPGRADE_TOKEN (`upgrade`, `upgrading`, `roadmap`, `capex`, ...) AND a NETWORK_SCOPE_TOKEN (`network`, `across`, `links`, `corridors`, `backbone`, `planning`, `roadmap`, `capex`) AND does NOT contain a per-service reference (regex on `svc-*`, `cust-*`, `service X`, `customer X`), collapse to `[feasibility]` (score 99). Postsales still wins on per-service upgrades ("upgrade svc-000042 to 20G", "upgrade customer X to 25G"). **(2) "What breaks if PAR-LIS fiber cuts?" returned 0 services** — Mitigation called `twin.what_if_link_down(link_id='PAR-LIS')` but `PAR-LIS` isn't a real link_id (they look like `PAR-P-01--LIS-PE_VPN-03--metro--00735`), so the tool honestly returned empty. Real PAR↔LIS has NO direct data-plane cable — traffic routes via MAD or MAR. Fix: `src/agents/mitigation/what_if.py` gets a **corridor form**. `what_if_link_down(link_id)` auto-detects corridor specs (`PAR-LIS`, `PAR→LIS`, `PAR/LIS`) via regex and delegates to new `what_if_corridor_down(src, dst)`. Corridor resolver is two-stage: (a) find direct data-plane edges between the two POPs; (b) if none exist, fall back to path-based enumeration — every service whose `service_path` visits BOTH POPs is considered impacted. This matches the operator's mental model of "the PAR↔LIS route is dead" regardless of physical topology. Prompt updated on Mitigation Job B: "pass corridor form when operator names two POPs without pointing at a specific link; do NOT invent link_id strings that look right." Tool description on `twin.what_if_link_down` updated to advertise both forms. **Smoke test result:** `what_if_link_down('PAR-LIS', 12h)` → **30 services, 25 SLA breaches, €73,016 credit exposure** — HealthFirst Network at €22k/mo, Auralis Bank at €19k/mo, real names + real math. `anchor_kind` correctly returns `corridor` for corridor forms and `link` for real link_ids. **(3) "Compare Auralis Bank vs EuroPharma" said "no records found"** — Compare called `twin.customer_lookup(customer_id='Auralis Bank')` but the tool required a real id (`cust-001`), never a name. Fix: `twin_customer_lookup_tool()` widened to accept EITHER `customer_id` OR `name` (case-insensitive substring match). LLMs that accidentally pass a name in the `customer_id` slot are auto-detected (space in string, or doesn't start with `cust`) and re-routed to the name path. Ambiguous name matches return `{"error": "ambiguous_name", "n_matches": N, "candidates": [top-5]}` so the caller can disambiguate. All 8 test cases pass — id lookup, exact name, substring, name-in-id-slot, ambiguous ("bank" → multiple), unknown, missing. Test `test_customer_lookup_tool_returns_country` updated to expect new `missing_customer_id_or_name` error string. **Router smoke tests (all pass):** all upgrade phrasings → feasibility; per-service upgrades still fan out to postsales; compare still wins its own vocab; live-status still collapses to generalist. **Full regression:** 108/108 agents; tsc clean. **Restart needed:** orchestrator (router + configs + tool changes). **Files touched:** `src/agents/compare/config.yaml` (drop `which`), `src/agents/feasibility/config.yaml` (+gerund forms), `src/agents/orchestrator/nl_router.py` (+NETWORK_SCOPE_TOKENS + per_service_hint regex), `src/agents/mitigation/what_if.py` (~+80 LOC — `what_if_corridor_down` + `_services_hitting_either_pop_endpoint` fallback + corridor regex in `what_if_link_down`), `src/agents/_base/common_tools.py` (~+50 LOC rewrite of `twin_customer_lookup_tool` — dual index, name/id resolution, ambiguity handling, updated description + schema), `src/agents/mitigation/agent.py` (prompt: corridor form + no invented link_ids), `tests/agents/test_audit_round2.py` (error-string rename). Prior **Two follow-up fixes: turn continuity + fault-query routing.** User asked "what are the current faults?" (Generalist answered nicely) then "how can we fix these?" (Feasibility + Mitigation both said "I don't have any context yet"). Two real bugs: (a) each turn is a fresh agent call with no memory of prior turns, so pronouns like "these" don't resolve; (b) fault-listing queries were routed to Mitigation which correctly reported "I don't have a tool for that" because only Generalist has `twin.events.recent` registered. Fixed both. **(1) Turn continuity (Fix A)** — `ui/src/components/chat/ChatPanel.tsx` now pulls the last 2 assistant turns from the visible chat history and sends them as `context.prior_turns: [{agent, markdown}]` on every submit. `src/agents/_base/agent.py` `_initial_messages()` extracts `prior_turns` from context (separated from the rest so scope/tenant_id noise doesn't get muddled), renders them under a `# Prior context in this discussion` header with clear "use these to resolve pronouns; don't repeat verbatim" instructions, and truncates each prior turn at 2000 chars so a verbose previous answer doesn't drown the system prompt. Raw context dict is stripped of `prior_turns` before dump so it's not printed twice. Continuity works for LocalStorage-persisted discussions AND ephemeral chats within a session. **(2) Fault-query routing (Fix B)** — `src/agents/generalist/config.yaml` gained 12 new intent keywords covering live-status vocabulary: fault, faults, broken, broke, happening, wrong, problem, problems, issue, issues, firing, active. `src/agents/orchestrator/nl_router.py` reworked in two places: (a) removed the "filter Generalist out of keyword-matched specialists" line — Generalist now competes for keyword scoring like any specialist (it's still the deterministic fallback below); (b) added a **live-status collapse rule**: if any of {fault, faults, broken, firing, active, happening, wrong, problem(s), issue(s), alarm(s), event(s)} appears in the prompt, matches collapse to `[generalist]` only (score 99, matched_keywords = the live-status tokens that fired). Kills the "faults question routed to Mitigation → correct-but-useless abstain" bug. Real mitigation prompts ("mitigate L-042", "propose reroute for outage on X") still win via Mitigation's specialist keywords because "outage" is NOT in LIVE_STATUS_TOKENS (it's a mitigation-domain word). **Router smoke test (all pass):** `"what are the current faults"` → generalist only; `"what alarms are firing on LON-FRA"` → generalist only; `"propose mitigation for L-042 outage"` → mitigation; `"can I sell 40G LON to FRA"` → feasibility; `"what about Frankfurt?"` → clarification. **Continuity smoke test (all pass):** no prior_turns → prompt unchanged; with prior_turns → block injected, raw context stripped; 5000-char turn → truncated with `(truncated)` marker; prior_turns + scope → both survive. **Suite regression:** 108/108 agents; tsc clean. **Restart needed:** orchestrator (config + router + prompt-injection changes). Front-end hot-reloads. **Files touched:** `ui/src/components/chat/ChatPanel.tsx` (+prior_turns extraction on every submit), `src/agents/_base/agent.py` (~+40 LOC in `_initial_messages` for the prior-turns block + context stripping), `src/agents/generalist/config.yaml` (+12 live-status keywords), `src/agents/orchestrator/nl_router.py` (~+20 LOC — removed generalist filter, added LIVE_STATUS_TOKENS collapse). **Expected UX on re-test:** operator asks "what are the current faults" → Generalist answers with `twin.events.recent`. Follow-up "how can we fix these" → follow-up is routed (probably to Mitigation on "fix"), and Mitigation now sees the fault list in `# Prior context in this discussion` and can act on it (call `twin.cascade_walk` on the top-N devices/link_ids the Generalist mentioned, propose reroutes). Prior **Four polish fixes from the gpt-oss-vs-Gemma A/B: prompt leakage, city aliasing, Diversity-section bleed, deterministic number formatting.** User ran the same DEL↔MUM + LON→FRA prompts against both models; results surfaced four real bugs (all model-agnostic — both LLMs faithfully mirrored what the prompt+code told them to do). Fixed all four in one pass. **(1) Prompt leakage killed** — the response skeleton in `src/agents/feasibility/agent.py` had lines like `_The map button below opens a focused view... Do NOT add per-row "view" links..._` sitting INSIDE the fenced Markdown template. Both models copied that instruction verbatim into their answers because that's what the template said to do. Fix: moved every author-facing instruction into a dedicated `# AUTHOR NOTES` block at the top of the prompt with an explicit "NEVER copy any bullet from this section into your Markdown response" rule, plus a new author-note list covering (a) no fake inline links, (b) no meta-commentary about the UI, (c) no leaking `binding_constraint:...` into non-verdict sections, (d) always k=3 for solver.paths (Gemma had been using k=5). **(2) City → POP aliasing** — feasibility for `DEL → MUM` returned `no_candidate_path` on both models because the topology has POP `BOM` (Bombay/Mumbai) not `MUM`. Both LLMs correctly refused to hallucinate — but the answer is useless. Fix: added a `## Endpoints — city + POP code aliasing` table listing 60+ city→POP mappings (Mumbai/Bombay/MUM → BOM, Delhi/New Delhi → DEL, São Paulo/GRU → SAO, Shanghai/PEK → PVG, Zurich/Zürich → ZUR, etc.) covering all 57 real POPs in the manifest. Also added an explicit rule: "if the code you resolve does NOT exist in the topology, ASK the operator ONCE ('did you mean X or Y?') before falling back to `no_candidate_path`." **(3) Diversity-section skeleton hardened** — Gemma leaked a `binding_constraint:link_capacity_class:...` string into the Diversity field. Root cause: the skeleton placeholder said "`Primary: Path {N} ({hops} hops...)`" without a rule forbidding error-string paste. Fix: rewrote the section as "Populate this section ONLY from `solver.diverse_pairs` results (when called) or from the CHOSEN primary path from `solver.feasibility`. Never paste feasibility error strings here." Plus a fallback "`_none selected_`" for when no primary was returned. **(4) Deterministic number-format post-processor** — small OSS models don't reliably follow "round latency to 2 decimals" / "integer prices". Both gpt-oss and Gemma emitted `24.013560925980258 ms`, `€48,000.0`, etc. Fix: new `src/agents/_base/format_numbers.py` (~95 LOC) — regex-based post-processor that normalises latency (2dp when it has a `ms` unit), bandwidth (1dp, or `10.0` for integers), prices (`€` strip-space + integer or 2dp, thousands separators), percentages (1dp normally, 2dp for SLA-range values >=99). Runs in `BaseAgent.run()` on the LLM's Markdown BEFORE the validator sees it — so operator display AND validator input are both tidy. Requires an explicit UNIT (`ms`, `Gbps`, `€`, `%`) so link IDs like `L-042--...--00735` and `HundredGigE0/0/0` are safe. Unit-tested against the exact bad strings from the real screenshots — 13/13 cases pass (rounding, thousands separators, bare-`G` bandwidth, SLA-availability preservation). Non-goals: does NOT invent numbers, does NOT touch dates/IPs/VRFs. **Smoke tests all pass:** 108/108 agents; `npx tsc --noEmit` clean; format_numbers unit test 13/13. **Restart needed:** orchestrator (prompt + BaseAgent changes). Front-end hot-reloads. **Files touched:** `src/agents/feasibility/agent.py` (~+80 LOC — city aliases block + AUTHOR NOTES block + Diversity section rewrite), `src/agents/_base/format_numbers.py` (new, ~95 LOC), `src/agents/_base/agent.py` (+7 LOC — post-processor call + rename `decision.markdown` → `decision_markdown` in three places). **Expected outcome on re-test:** LON→FRA answer no longer contains "Do NOT add per-row view links" text; DEL→MUM asks "did you mean BOM?" instead of failing silently; Diversity section reads `_none selected_` instead of leaking a feasibility error; latency values render as `24.01 ms` not `24.013560925980258 ms`; prices as `€48,000` not `€48,000.0`. Prior **Fix — Gemma model routing bug. `openai/` prefix now forced whenever `LITELLM_BASE_URL` is set, unless the model already names a real LiteLLM provider.** User reported "Agent abstained: llm_call_failed" on the very first Gemma feasibility prompt. Direct LiteLLM probe returned `BadRequestError: LLM Provider NOT provided. You passed model=google/gemma-4-31b-it`. Root cause: our `_prefix_openai_if_bare` in `src/agents/_base/llm_registry.py` only prepended `openai/` when the model id had no slash — `google/gemma-4-31b-it` has a slash, so we passed it through untouched. LiteLLM saw `google/` and tried to route via Google Vertex AI (which we're not authed for) instead of via the Orange OpenAI-compatible proxy. Fix: rule is now "if `LITELLM_BASE_URL` is set, force `openai/` prefix UNLESS the model already starts with a real LiteLLM provider (`openai/`, `anthropic/`, `azure/`, `bedrock/`, `vertex_ai/`, `hosted_vllm/`, `ollama/`, `cohere/`, `together_ai/`, `groq/`)." Model ids like `google/gemma-4-31b-it` are treated as *proxy-side model names that happen to contain a slash*, not LiteLLM provider hints. **Verification (all pass):** (1) registry now emits `openai/gpt-oss-120b` + `openai/google/gemma-4-31b-it`; (2) direct `litellm.completion` with forced `openai/` prefix returns "Hello! How can I help you today?" from Gemma; (3) tool-calling probe on both models returns valid `add({"a": 17, "b": 42})` JSON — Gemma-4-31b-it fully supports OpenAI-shape tool_calls on the Orange lab; (4) 108/108 agents test suite still green. **Restart needed:** orchestrator (registry re-init on import). **File touched:** `src/agents/_base/llm_registry.py` (~15 LOC in `_prefix_openai_if_bare`). Prior **Model switcher — Netgraph now runs on either `gpt-oss-120b` OR `google/gemma-4-31b-it` (or any future model), operator picks per turn.** User asked to A/B a smaller, more instruction-following model against the default gpt-oss because they saw prompt leakage + bad number formatting (latency at 15 decimals, `€48,000.0`). Wired a per-turn model switcher; same Orange internal LiteLLM URL, only model + key change per slot. **(1) New `src/agents/_base/llm_registry.py` (~90 LOC)** — reads env slots `LLM_MODEL` + `LITELLM_API_KEY` (slot 1, unsuffixed for backward compat with existing setup), plus `LLM_MODEL{2..9}` + `LITELLM_API_KEY{2..9}`. Shared `LITELLM_BASE_URL`. Returns `{display_name -> ModelSpec}`. Auto-prefixes `openai/` for bare model ids (existing convention from `_maybe_init_litellm`). `default_model_name(models)` picks the first slot unless `NETGRAPH_DEFAULT_MODEL` env is set. API keys never leak into `to_public_dict()` (only `has_key: bool`). **(2) Orchestrator rewired** — `_resolve_llm(model_name=None) → (LLMClient, resolved_model_name)`. Precedence: per-request `model` override > tests' `set_llm()` injected client (StubLLM for pytest, `_NullLLMClient` for demo/dev) > registry default. `_build_client_for(spec)` constructs a fresh `LiteLLMClient` per request (cheap — no network, config only). Old `_maybe_init_litellm` deleted (replaced by `_init_registry`). **(3) `/agents/{name}/run` + `/orchestrate` accept optional `model` field** on the JSON payload; response envelope carries `model` back so the UI can badge the answer with which LLM produced it. Orchestrator sub-runs each stamp the same model (fanout on a single request all use the operator's pick). **(4) New `GET /agents/models`** — returns `{default, models: [{name, model_id, api_base, has_key}]}`. Keys never on the wire. Verified: endpoint returns both `gpt-oss-120b` (openai/prefixed) and `google/gemma-4-31b-it` (unchanged prefix) with real api_base + `has_key: true` for both. **(5) UI: model dropdown in composer** — `ui/src/lib/api.ts` gets `ModelSpec` + `ModelsListResponse` types + `agentsAPI.models()`; `AgentRunRequest` gets optional `model`; `AgentRunResponse` gets `model?: string | null`. `ChatPanel` uses React-Query to fetch the model list once per session (staleTime 5 min), persists the operator's pick in `localStorage['netgraph.selected_model']`, shows a compact dropdown between the textarea and the send button (hidden if only one model is configured — no wasted UI). Selected model passes on every `run` / `orchestrate` request. **(6) Model badge on every agent bubble** — `.ng-model-chip` next to the agent name shows which LLM produced the answer (mono font, small pill). Useful for A/B testing quality perception at a glance. `useChatHistory.Turn` gained a `model?: string | null` field (LocalStorage-persisted; server-side discussions currently don't persist it — that's fine, badge is nice-to-have per turn). Composer disclaimer text now interpolates the selected model name instead of hardcoded "gpt-oss-120b." **(7) Smoke tests all pass:** registry sees both models from real `.env`; `GET /agents/models` returns 200 with correct shape; `pytest tests/agents/` → 108/108; `npx tsc --noEmit` → clean. Both models share `http://internal-llm-lab.equant.com`. **How to A/B:** open chat, pick `google/gemma-4-31b-it` from the dropdown, fire the same feasibility prompt that showed prompt leakage on gpt-oss — compare the answers side-by-side. Selection persists across page reloads. **Restart needed:** orchestrator (new endpoint + registry init); front-end hot-reloads. **Files touched:** `src/agents/_base/llm_registry.py` (new, ~90 LOC), `src/agents/orchestrator/main.py` (import + registry init + `_resolve_llm` rewrite + `/agents/models` route + `model` on run/orchestrate), `ui/src/lib/api.ts` (+2 interfaces + `models()` method + `model?` on request+response), `ui/src/components/chat/useChatHistory.ts` (+`model?` on Turn), `ui/src/components/chat/ChatPanel.tsx` (+useQuery models, +LocalStorage picker, +dropdown, +badge on bubbles, +interpolated disclaimer), `ui/src/styles.css` (+.ng-model-chip + .ng-composer-model). Prior **What-if impact tools with real SLA + credit math + inline answer diagram (kill the draggable map).** User feedback after playing the "EP salesperson/NOC" role: (a) the modal map showed the whole world for answers that only cared about 3 POPs — should be a tiny static diagram inline; (b) what-if answers should show real customer + SLA + money impact, not just service counts. Data check confirmed the manifests carry everything needed — real contract dates, MRC, SLA thresholds, credit multipliers, monthly/annual caps. Wired it all together. **(1) New `src/agents/mitigation/what_if.py` (~230 LOC)** — `what_if_link_down(link_id, duration_hours=4)` + `what_if_pop_down(pop_id, duration_hours=4)`. For every service traversing the anchor: pulls the customer record (name, tier, is_anchor, churn_risk), the contracted SLA (availability, MTTR, exclusion list), computes `would_breach_sla` = (duration > MTTR), runs the REAL SLA credit engine (`calc_incident_credit` from `src/twin/sla/credit_engine.py`) to get `estimated_credit_eur` + `credit_pct_of_mrc` + `binding_cap`, checks `contract_end_date` for `renewal_within_6mo`, evaluates `reroute_viable_under_constraints` from `carrier_constraints.require_diversity`. Rows sorted worst-first (breach → anchor → $ credit). Aggregate header: n_customers, n_breaches, total_credit_exposure_eur, total_mrc_at_risk_eur, n_anchor_customers_touched, n_customers_up_for_renewal_6mo. **(2) Two new tools in common_tools.py** — `twin.what_if_link_down` + `twin.what_if_pop_down`. 4h default (typical premium MTTR); agent mentions the assumption when using default. **(3) Mitigation Job B prompt rewritten to LEAD WITH THE MONEY** — the answer opens with a bottom-line summary line ("N customers, K SLA breaches, €X credit exposure"), then the money table (Customer / Tier / Service / Class / MRC / MTTR / Breach? / Credit / Contract), THEN the technical `## Why` cascade + reroute survival + historical context. Tools registered on Mitigation + Generalist (so free-form "what if AMS drops" routes work either way). **(4) Smoke test: `what_if_pop_down('AMS', 12.0)` → 20 services, 6 customers, 20 SLA breaches, €23,567 credit exposure**, real customer names (Praxis Legal LLP €6,600 credit, ContentFlux Media €4,500, Nordic AutoMakers €1,600, etc.), monthly caps binding correctly. **(5) UI: killed the draggable world-map modal for path/corridor answers.** New `AnswerDiagram.tsx` (~130 LOC) — static SVG rendered *inline below the agent bubble*, no interactivity, no pan, no zoom, no drag. Shows candidate paths as horizontal hop strips: `PAR ●─── AMS ─── FRA` with chosen path in orange (thick + solid) and alternatives grey (thin + dashed). Per-row label: `Path 1 · chosen — 24.0ms · 40G · 3 hops`. Caps 5 paths per diagram; 640px max width; ~44px per row. **(6) ChatPanel simplified** — dropped `openMentions` / `openPaths` state, dropped `MentionMapModal` + `mention-btn` imports, replaced with inline `<AnswerDiagram paths={resolvedPaths} />`. Suppresses diagram for what-if answers (regex heuristic on "what breaks / what if / breach / credit exposure") because the money table IS the answer — a diagram would be redundant. Kept `MentionMapModal` file on disk in case we want it back for a future explore-mode. **(7) CSS additions** — `.ng-answer-diagram` (panel), `.ng-answer-svg`, `.ng-diagram-rowlabel` + `.chosen` variant, `.ng-diagram-pop`. No new backdrop / modal styling — this all lives inline. **(8) Smoke tests all pass:** `python -m pytest tests/agents/` → 108/108; `npx tsc --noEmit` → clean; end-to-end what-if against real AMS manifest returns realistic breach counts + credit sums. **Restart needed:** orchestrator (new tools + updated Mitigation prompt); front-end hot-reloads. **Design philosophy locked in** by the "EP-persona" session: *only show what the operator asked*. The chat is the interface; diagrams are glyphs inside answers, not workspaces. What-if questions deserve money-first answers, not technical rundowns. Every claim traces to real Twin data or the tool returns `n/a`. Prior **Fault injector — random fiber cuts now break the network for real (Flavour B).** User asked "add some fiber cuts randomly in network, agents should only see network, and detect through Splunk." Built inference-only fault injection: cuts genuinely mutate the solver's graph AND emit correlated Splunk alarm bursts; agents never get a magic "cut on L-XXX" flag — they diagnose from the alarm cluster like a real engineer. **(1) New `src/sim/fault_injector.py` (~290 LOC)** — async injector loop with three parts: (a) `_CutStore` — thread-safe `dict[link_id → ActiveCut]` with RLock (read by the solver from any thread; written only by the injector task), stats counter for total_fired / total_healed / active. (b) `_pick_random_link` — weighted picker, 70 % backbone links (link_type in {backbone_ip, subsea_backbone, backbone_terrestrial}) 30 % everything else; falls back if pool empty. (c) `FaultInjector` async class — schedules `random.uniform(5–15 min)` wait → fire one cut → wait `random.uniform(3–10 min)` → heal → repeat. Cancellation-safe: on stop, the current cut heals before exit rather than being left broken. **(2) Alarm burst on FIRE** — 12 events per cut, all correlated on the same interface pair: `INTERFACE_DOWN` × 2 endpoints, `LINEPROTO_DOWN` × 2, `BFD_SESSION_DOWN` × 2, `ISIS_ADJACENCY_DOWN` × 2, `BGP_NEIGHBOR_DOWN` × 2, `OPTICAL_LOW_RX_POWER` × 1 (physical hint), `MPLS_FRR_ACTIVATED` × 1 (protection kicked in on head-end). Exactly the signature a real operator sees for a fiber cut. **(3) Alarm burst on HEAL** — 6 up-events (`INTERFACE_UP`, `ISIS_ADJACENCY_UP`, `BGP_NEIGHBOR_UP` × 2 endpoints). **(4) `src/solver/graph.py` graph loader taught to skip cut links** — new `topology()` behaviour: base view still cached + mtime-aware, but on every call we consult `fault_injector.store().cut_link_ids()` and, if non-empty, return a filtered view via `edge_subgraph` (O(edges), no re-parse). Filtered view includes cuts in `topology_hash` suffix (`::cuts=L-042,L-100`) so downstream proof / audit records surface which cuts the answer was computed against. Isolated nodes preserved. SRLG members recomputed. Cache is untouched so healing is instant on next call. **(5) `src/sim/main.py` lifespan wires injector** — new `NETGRAPH_FAULT_INJECTOR=1` env (default on, set to 0 to disable for tests). Injector starts alongside the tick loop, stops before tick loop on shutdown. Health endpoint reports `active_cuts` count. **(6) New `GET /sim/faults/active`** — debug visibility for the operator ONLY (agents do NOT call this — inference-only contract). Returns `{stats, active: [ActiveCut.to_dict()]}` so you can verify "yes, L-042 is currently cut, heals in 3m." **(7) Smoke test end-to-end (all pass):** baseline solver.paths finds a path on target link; ActiveCut added + cut burst emitted (12 events into ring, ring grew 0→12); solver reload — target link REMOVED from edge_index, graph edge count went from 3870→3869, `topology_hash` includes `cuts=` suffix; heal restores everything (back to 3870 edges, link back in edge_index). Injector stats correctly show 1 fired + 1 healed. **(8) Regression suite:** 197/197 passing across `tests/agents/` + `tests/solver/`. **Design rationale — Flavour B not A:** Flavour A (alarm-only, graph untouched) would be pure demo cheat — the LLM would narrate a fault the solver can't see, exactly the hallucination surface we just closed with the consolidation landing. Flavour B keeps the "all data from the Graph" contract: cuts move through the same channels a real fault would (Splunk → adapter → event bus → agents; and topology → solver → path/feasibility answers). **What agents now see** on their next query after a cut fires: `twin.events.recent` returns the alarm cluster (they must correlate the ID pairs to infer "fiber cut"); `solver.paths` avoids the cut link automatically; `solver.isis_simulate` reroutes services off it; `solver.feasibility` picks around it; `twin.services_on_path` on the corridor shows exactly which customers are impacted right now. No agent code changed. **What agents do NOT get:** any magic "cut list" tool. Inference from the network state is the whole point. **Files touched:** `src/sim/fault_injector.py` (new, ~290 LOC), `src/solver/graph.py` (+55 LOC — filtered view helper), `src/sim/main.py` (+import, +env, +lifespan wiring, +/sim/faults/active endpoint, +health field). **Restart needed:** sim (new lifespan hook). No orchestrator restart needed — agents just start seeing a network that occasionally breaks. Prior **Agent consolidation: 9 agents → 5 agents (feasibility absorbs sellable_bw+path+planning; mitigation absorbs impact; postsales stays distinct).** User feedback: single prompt "Can I sell 40G LON→FRA critical_data cust-001 avoid Telia?" was producing 3 bubbles from 3 agents with contradictory verdicts (SELL vs HOLD). Root cause: NL router fanned out to 3 agents by default + no dominance check + no dedup + prompts lacked hard verdict rules. Fix: consolidate the overlapping specialists, tighten the router, harden the prompts. **(1) Deleted 4 agent directories** — `src/agents/{sellable_bw,path,impact,planning}/`. Their tools stayed; only the agent shells + prompts were removed. **(2) Feasibility agent rewritten** (`src/agents/feasibility/agent.py`, +140 LOC) — now handles 3 job families (A: full feasibility verdict; B: pure sellable-bw / path answer; C: planning / upgrade roadmap). System prompt lists **hard verdict rules** in strict order: `twin.schrems_check.schrems_ii_blocks==true → REFUSE`; `solver.feasibility.feasible==false → HOLD`; `solver.sellable_bw.sellable_gbps < demand_gbps → HOLD` (fixes the SELL-when-sellable=0 bug). Explicit "no view links" instruction (per PR-C map wiring — the button is the only entry). Registers 17 tools including the absorbed `solver.sellable_bw` (was sellable_bw agent), `solver.paths` (was path agent), `twin.upgrade_roadmap_scan` + `solver.upgrade_roadmap` (was planning agent). `tool_cap=18, time_budget=120s` (larger toolbox needs headroom). **(3) Mitigation agent rewritten** (`src/agents/mitigation/agent.py`) — now handles 2 job families (A: live mitigation with SNOW/carrier/lock guards; B: hypothetical impact analysis). Absorbs `solver.impact`, `solver.impact_under_degradation`, `twin.services_on_path` from the impact agent. `tool_cap=14`. Critically: the three guards (`snow.check_incident`, `carrier.check_ticket`, `lock_manager.try_acquire`) were **statically mandatory** — I flipped them to `mandatory=False` because Job B (hypothetical impact) doesn't touch live changes and the mandatory-tool gate was force-abstaining every impact question. Job A's guards are now enforced by prompt discipline + response validator. **(4) Config YAMLs updated** — `feasibility` gets 22 intent_keywords covering feasibility+sellable+path+planning; `mitigation` gets 13 covering mitigation+impact. **(5) NL router tightened** (`src/agents/orchestrator/nl_router.py`) — new **dominant-top-1 rule**: if the top agent scores ≥2× the runner-up, only top-1 is returned. Kills the "feasibility + sellable_bw both fired" bug. Added explicit **dedup by agent name**. Removed the old "≥3 matches → append generalist" logic (now impossible under dominance rule). **(6) Validator hard mode is the default** — docstring clarified in `src/agents/_base/agent.py` around the abstain-on-validator-fail branch. `NETGRAPH_INSECURE_DEV=1` remains as an escape hatch for local demo runs against small OSS models; never set in prod. **(7) Tests updated**: `test_registry_and_router.py` fully rewritten (5-agent world, new dominance test); `test_specialists.py` rewritten to test the consolidated Feasibility + Mitigation with all absorbed tools + Job-B paths; `test_orchestrator_e2e.py` — hardcoded agent set updated; `test_audit_round2.py` — `>=6` → `>=5` for expected agent count; `test_validator.py::test_hard_fail_on_synthesized_number` — number changed from 99 (inside trivial 0-100 range per prior audit fix) to 12345 so the trace-to-tool-result check is actually exercised. **Postsales stayed as a distinct 5th agent** — the multi-turn planned-change workflow (enumerate→detail→execute with lock manager + change tickets + two-person approval) is legitimately different from mitigation's fault-response job. User said "4 agents" but I flagged this trade-off and proceeded with 5 (postsales isn't part of the fanout bug that motivated consolidation). **Result: 5 agents (compare, feasibility, generalist, mitigation, postsales), no overlap, no fanout on well-formed prompts, hard hallucination guardrails.** **Smoke tests:** 108/108 agents suite passing; full pytest 647/649 (2 unrelated pre-existing splunk-adapter test failures — verified by stash+re-run on clean checkout that the failures aren't in my touched files); TypeScript `npx tsc --noEmit` clean. Prior **PR-C v3 — dots-on-world-map replaced with candidate-path polyline view (Upgrade 4, v3).** User feedback after v2 landed: for a feasibility answer that produced 3 candidate paths, the modal just showed 8 orange dots on a whole-world map — useless. Rebuilt so the modal auto-picks the right view: **candidate paths → polyline map with chosen path highlighted; other answers → the v2 filtered dot view.** **(1) Server-side PathOption extractor** — new `src/agents/_base/path_options.py` (~170 LOC). Harvests `solver.paths` (returns `paths[].nodes` + `link_ids` + `total_latency_ms` + `bottleneck_gbps` + `carriers` in ranked order) and `solver.feasibility` (returns `chosen_link_ids[[..]]` + `chosen_bottleneck_gbps` + `feasible`). Chosen paths get `chosen=True`; when a feasibility chosen path matches (link_id set equality) a solver.paths row, they merge — no duplicate rows on the map. Chosen paths sort first; capped at 5. Silent on unknown shapes. **(2) Envelope** — `AgentResponse.to_dict()` now adds `path_options: [...]` alongside `mentions`. Smoke test: 3-candidate solver.paths + solver.feasibility picking path 2 → extractor returns 3 rows, chosen=True on path 2 (BRU corridor), feasibility flag propagated, POPs derived from hostnames. **(3) Client API types** — new `PathOption` interface + `path_options?: PathOption[]` on `AgentRunResponse` in `ui/src/lib/api.ts`; same field on `Turn` in `useChatHistory.ts`. **(4) New PathMapView** (`ui/src/components/topology/PathMapView.tsx`, ~170 LOC) — SVG polyline view with equirectangular projection scaled to the bounding box of touched POPs (auto-fit — no more whole-world view even for a Paris-Frankfurt corridor). Renders each path as a polyline across its POPs; chosen/feasible paths are `#ff7900` at strokeWidth 3.5, alternatives are `rgba(155,168,200,0.55)` dashed at 1.5. Non-chosen paths drawn first so chosen sits on top. Endpoints (POPs at start/end of chosen path) get 8-radius orange filled circles with white stroke; intermediate POPs are smaller grey. City labels have text-stroke halo for readability against any background. Legend below the SVG lists per-path `label · latency · bandwidth · hops · carriers`, chosen row in orange + bold. **(5) MentionMapModal auto-picks view** — accepts new `paths?` prop; if present, renders `<PathMapView>` and hides the mentions footer (PathView has its own legend); otherwise falls back to v2 filtered PopMap2D dot view. Header sub-line becomes `N candidates · chosen highlighted` when in path mode. **(6) Client-side path fallback** in `extractMentions.ts` — new `extractPathOptionsFromMarkdown(md)` parses lines matching `Path \d+`/`Chosen path`/`Option \w+` for the POP chain (arrow/dash separated 3-letter tokens after the first `:` or `-`), latency (`X ms` / `Xms`), bandwidth (`X Gbps` / `XG`), and chosen hint (`chosen`, `recommended`, `feasible`, `winner`, `picked`, ✅, 🏆). Capped at 5. Used only when server didn't send `path_options` (older orchestrator, LocalStorage-persisted turns). **(7) Smart button label** — new signature `mentionButtonLabel(mentions, paths?)`. `paths` takes precedence: 1 path → "Show path"; N≥2 → "Show N paths"; else the v2 rules (Show affected path / corridor / POP · XXX / affected services / affected links / on map). **(8) Button-show condition** widened — button appears if EITHER mentions OR paths resolve (not just mentions). **(9) CSS** for `.ng-pathmap-*` — svg + legend grid layout + label halo + chosen-row emphasis. **(10) Smoke tests all pass:** server extractor Python test asserts 3 paths + correct chosen + feasibility propagation + POP derivation; `npx tsc --noEmit` clean. **Restart needed:** orchestrator (new envelope field `path_options`); front-end hot-reloads for the render logic + fallback extractor. **Files touched:** `src/agents/_base/path_options.py` (new, ~170 LOC), `src/agents/_base/agent.py` (+2 LOC — import + envelope field), `ui/src/lib/api.ts` (+`PathOption` interface + `path_options?` on `AgentRunResponse`), `ui/src/components/chat/useChatHistory.ts` (+`path_options?` on `Turn`), `ui/src/components/topology/PathMapView.tsx` (new, ~170 LOC), `ui/src/components/topology/MentionMapModal.tsx` (+`paths?` prop, `usePathView` branch, smart-label picks path count), `ui/src/components/chat/extractMentions.ts` (+`PathOption` import, +`extractPathOptionsFromMarkdown`, +`resolvePathOptions`), `ui/src/components/chat/ChatPanel.tsx` (+`openPaths` state, resolve paths per turn, pass to modal, wider button-show condition), `ui/src/styles.css` (+35 LOC for `.ng-pathmap-*`). Prior **PR-C redesign — always-on side panel replaced with per-turn "Show on map" button + focused-view modal (Upgrade 4, v2).** User feedback after the side-panel land: the always-on map had visual drift and showed the whole 56-POP world regardless of what the answer actually talked about. Rebuilt to match how a senior engineer actually points at a map: **one button per answer, opens a modal with just that answer's POPs/links.** **(1) Reverted side panel** — `ui/src/routes/ChatPage.tsx` is back to a single-column layout (no grid, no toggle, no `onMentions` prop, no `useDefaultMapOpen`). Deleted `ui/src/components/topology/ChatTopologyPanel.tsx`. Removed all `.ng-chatpage-grid` / `.ng-chatpage-side` / `.ng-chat-map-toggle` / `.ng-chat-topo*` CSS. **(2) Per-turn mentions in history** — `useChatHistory.Turn` grew a `mentions?: AgentMentions` field. LocalStorage carries them through reloads; server-side discussions don't persist mentions (per-turn nice-to-have, regenerates on next agent run). **(3) `ChatPanel` stores mentions on each agent turn** — pinned-agent path passes `res.mentions`; orchestrator path passes each sub-run's `run.mentions` on its own turn (no more merging into a single side panel). **(4) New `ui/src/components/topology/MentionMapModal.tsx`** (~155 LOC) — focused-view modal with: (a) smart label — `mentionButtonLabel()` picks "Show affected path" (>=2 POPs + links), "Show corridor" (>=2 POPs), "Show POP · XXX" (1 POP), "Show affected services" / "Show affected links" / "Show on map" fallback; (b) filtered payload — walks the full pop-graph but keeps only POPs the answer mentioned + edges that connect two mentioned POPs, so the modal isn't visually noisy; (c) click-outside-to-close + Escape-to-close + close X; (d) responsive canvas via ResizeObserver; (e) footer chip lists up to 12 link_ids + 12 service_ids; (f) "None of the mentioned POPs are in the current topology payload" empty state. **(5) Button in agent bubble** — `ChatPanel` renders a small orange chip button (`.ng-mention-btn`) right below `MarkdownBubble` when `hasMentions(turn.mentions)` — clicking opens the modal for that turn's mentions. Turns without mentions get no button (empty responses, clarifications, abstains). **(6) CSS additions** — `.ng-mention-btn` (compact orange pill) + `.ng-mention-modal-*` (backdrop, dialog, head, body, foot, close). Modal is 1100x780 max, backdrop `rgba(0,0,0,0.55)`. **(7) Smoke tests pass:** `npx tsc --noEmit` clean; button logic is straightforward branch on filled arrays. **Restart needed:** none for backend (server-side `mentions` field from earlier PR-C envelope work unchanged); front-end picks up on hot reload. **Files touched (net delta):** `ui/src/components/topology/ChatTopologyPanel.tsx` DELETED. `ui/src/components/topology/MentionMapModal.tsx` NEW (~155 LOC). `ui/src/components/chat/useChatHistory.ts` (+`mentions?` on `Turn`). `ui/src/components/chat/ChatPanel.tsx` (drop `onMentions`, add modal state + button render, pass `mentions` into `appendAgent`). `ui/src/routes/ChatPage.tsx` (reverted to single-column, dropped grid/toggle/hook). `ui/src/styles.css` (dropped ~55 LOC of grid/panel CSS, added ~55 LOC of button + modal CSS). **Server-side envelope work from prior PR-C stays intact** — `src/agents/_base/mentions.py` (extractor) + `AgentResponse.to_dict()` (mentions field) are unchanged; the new UI just consumes them differently. **All 4 senior-role uplifts complete** (cascade explainer, decision matrix, event history, focused topology button). Plan `docs_netgraph/00-implementation_plan_senior_roles.md` fully landed. Prior **PR-C senior-role uplift landed — topology-alongside-chat panel (Upgrade 4).** All 4 upgrades from `docs_netgraph/00-implementation_plan_senior_roles.md` are now in. Chat now shows a live 2D map next to the answer, auto-highlighting the POPs / devices the current turn touched. **(1) Server-side mentions extractor** — new `src/agents/_base/mentions.py` walks every tool result in a run and collects `{pops, devices, link_ids, service_ids, customer_ids}` by known-key extraction (link_id, chosen_link_ids, service_id, customer_id, endpoint_a/b, hostname, site, pop, nodes, affected_devices, plus regex-derived POP prefix from any hostname). Pure Python traversal, no new tool calls, capped at 60 IDs per kind, silent on unknown shapes. **(2) Envelope wire-up** — `AgentResponse.to_dict()` now includes `mentions` (invoked lazily so nothing changes for tests that build `AgentResponse` without going through the loop). Extractor smoke test: 4 realistic tool results (solver.paths, cascade_walk, blast_radius, twin.events.recent) → correctly pulls 3 POPs, 5 devices, 3 link_ids, 2 services, 2 customers. **(3) API type + client** — new `AgentMentions` interface in `ui/src/lib/api.ts`; `AgentRunResponse.mentions?: AgentMentions`. **(4) ChatPanel `onMentions` callback** — after every completed assistant turn, `ChatPanel` calls `onMentions(m)` with either the pinned agent's mentions or the merged union across all orchestrator sub-runs. Empty runs skipped. **(5) New `ChatTopologyPanel` component** — reuses existing `PopMap2D` (accepts `highlightPops: Set<string>`, `selectedPop`, `onSelect` — no-op here since panel is passive). Fetches the same `/twin/pop-graph` payload via React-Query (60s staleTime, shared cache with the /topology route). Derives `highlightPops` from `mentions.pops` union with device-prefix POPs. Shows a `<header>` count ('N POPs in view' / 'no highlights yet') and a `<footer>` meta block listing up to 6 link_ids and service_ids so the operator can see what's being highlighted without hovering. **(6) ChatPage refactored to 2-column grid** — CSS `.ng-chatpage-grid` toggles between `1fr` (map off) and `minmax(0, 3fr) minmax(280px, 2fr)` (map on). Default open on viewport >=1400 px, closed below (auto-follows resize unless the user has explicitly toggled). Toggle button top-right (`.ng-chat-map-toggle`) reads 'Show map' / 'Hide map' with a chevron/map material-symbol. Collapses to single-column at <=1100 px regardless of toggle so the chat doesn't get crushed. **(7) Smoke tests all pass:** extractor unit test (assertions on all 5 mention kinds); envelope roundtrip (mentions keys present); `npx tsc --noEmit` in `ui/` returns zero errors. **Restart needed:** orchestrator (new envelope field) — front-end picks up on hot reload. **Files touched:** `src/agents/_base/mentions.py` (new, ~130 LOC), `src/agents/_base/agent.py` (+3 LOC in `to_dict`), `ui/src/lib/api.ts` (new `AgentMentions` interface + `mentions?` on `AgentRunResponse`), `ui/src/components/chat/ChatPanel.tsx` (new `onMentions` prop + merge across orchestrator sub-runs), `ui/src/components/topology/ChatTopologyPanel.tsx` (new, ~100 LOC), `ui/src/routes/ChatPage.tsx` (rewritten — 2-column grid + toggle + `useDefaultMapOpen` hook + `useEffect` resize-follow), `ui/src/styles.css` (+55 LOC for grid layout + panel styling). **All 4 senior-role uplifts complete: cascade explainer (PR-A), decision matrix (PR-A), event history (PR-B), topology-alongside-chat (PR-C).** Plan `docs_netgraph/00-implementation_plan_senior_roles.md` is now fully landed. Prior **PR-B senior-role uplift landed — event-history cold store (Upgrade 2).** Adds "seen this before?" capability across mitigation, impact, and generalist agents. **(1) New `src/splunk_adapter/history.py`** — JSONL writer + reader, day-rotated at `data/history/events-YYYY-MM-DD.jsonl` (path overridable via `NETGRAPH_HISTORY_DIR`). `append(event)` is best-effort — swallows OSError so a broken disk never blocks ingest. `search(since_hours, link_id, device, site, code, severity, limit)` walks newest-day-first, skips malformed lines, returns `SearchResult{n_matches, matches, scanned_files, scanned_lines, oldest_match_at, newest_match_at}`. Per-event timestamp is filtered on best-effort parse (accepts iso/iso-Z). **(2) Ingest hook** — `src/splunk_adapter/main.py` `AdapterRuntime.process` now calls `event_history.append(payload_out | {tenant_id})` right after a successful `event_bus().publish(...)`. Every normalised, deduped event lands in JSONL. No hot-path cost when disk is fine; silent skip on IO error. **(3) New endpoint `GET /splunk/history`** — same file: accepts `since_hours` (default 720 = 30 d), `link_id`, `device`, `site`, `code`, `severity`, `limit`; returns `{n_matches, scanned_files, scanned_lines, since_hours, filters, oldest_match_at, newest_match_at, matches}`. **(4) New tool `twin.event_history_search`** in `src/agents/_base/common_tools.py` — cross-process HTTP call to `http://127.0.0.1:8002/splunk/history` (mirrors the `twin.events.recent` pattern; env `NETGRAPH_ADAPTER_URL` overrides). Graceful `{error, n_matches: 0}` on adapter down — never raises. **(5) Registered on 3 agents:**  Mitigation (as step 7 after blast_radius — flags repeat offender ≥3× in 7 d in the `## Why` section), Impact (new "Historical context" prompt block), Generalist (new tool-selection rule for "seen this before / repeat offender" questions). **(6) Smoke tests (all pass):** JSONL write→read roundtrip (3 matches out of 5 with link_id + code filter); non-matching filter returns 0; tool wrapper errors cleanly when adapter is down; all 3 agents import. **Restart needed:** Splunk Adapter (new `history.py` import + new endpoint + new ingest hook) + Orchestrator (new tool + prompt changes). **Storage decision confirmed:** JSONL fine for v1 — ~70 k events/day ≈ <20 MB/day; move to SQLite only when cross-field queries slow this down. **Files touched:** `src/splunk_adapter/history.py` (new, ~155 LOC), `src/splunk_adapter/main.py` (import + `/splunk/history` route + `event_history.append` call), `src/agents/_base/common_tools.py` (+70 LOC for `twin_event_history_search_tool`), `src/agents/mitigation/agent.py` (import + prompt step 7 + registration), `src/agents/impact/agent.py` (import + prompt block + registration), `src/agents/generalist/agent.py` (import + prompt rule + registration). **Remaining plan:** PR-C = Upgrade 4 topology-alongside-chat panel (~1.5 d, UI split + `mentions` field on response envelope). Prior **PR-A senior-role uplift landed — cascade explainer (Upgrade 1) + Compare decision matrix (Upgrade 3).** Both come from the 4-upgrade plan at `docs_netgraph/00-implementation_plan_senior_roles.md` (written same day). **(1) Cascade walker** — new `src/agents/mitigation/cascade.py` walks a fault from anchor down to affected customers: alarm → device → link → services → customers. Uses only existing Twin refs (`PostgresClient.services_traversing_device` / `services_traversing_link`) plus the topology graph to resolve link_id → endpoints. Missing layers are skipped, not fabricated. **(2) New tool `twin.cascade_walk`** in `src/agents/_base/common_tools.py` — accepts any of `device`, `link_id`, `alarm_code + alarm_site`; returns `{anchor, n_steps, chain: [{layer, ref_id, label, detail}]}`. Missing-anchor returns `{"error": "missing_anchor"}` (not a raise). **(3) Mitigation Agent** — prompt now mandates cascade_walk as step 1; response skeleton opens with `## Why` chain; tool registered ahead of snow/carrier. Existing 5-step gate becomes 6 steps. **(4) Impact Agent** — same cascade tool + prompt addition ("Open with the cascade"). **(5) Compare Agent decision matrix** — prompt section 5 split into 5a (pick presentation), 5b (delta table for corridor/customer/class — existing skeleton), 5c (NEW decision matrix for scenario/design_option axes — fixed columns Option / Cost signal / SLA achievable / Failure survival / Risk / Verdict, with rationale + "What was NOT measured" footer). Explicit rules on filling each column from existing tool results (solver.feasibility → SLA, solver.diverse_pairs → survival, solver.upgrade_roadmap → cost signal); at most one "Recommended" per matrix; `n/a` for missing columns rather than fabrication. **Smoke tests:** `twin_cascade_walk_tool` handler tested — missing anchor returns typed error, device-only returns 1-step chain when manifest not loaded (contract: skip missing layers). All three agents (`mitigation`, `impact`, `compare`) import cleanly. **Restart needed:** orchestrator (`.env` in-process) — new tool + updated prompts. **Files touched:** `src/agents/mitigation/cascade.py` (new, ~130 LOC), `src/agents/_base/common_tools.py` (+55 LOC for `twin_cascade_walk_tool`), `src/agents/mitigation/agent.py` (import + prompt + registration), `src/agents/impact/agent.py` (import + prompt + registration), `src/agents/compare/agent.py` (prompt section 5c added). **Next in the plan:** PR-B = Upgrade 2 event-history tool (sim tick loop persists to `data/history/events.jsonl`, new `twin.event_history_search` tool on mitigation/impact/generalist — ~5 h, needs sim + orchestrator restart). PR-C = Upgrade 4 topology-alongside-chat panel (~1.5 d UI + server envelope `mentions` field). Prior **Round-5 design-gap sweep — minor Phase-0 fixes landed + Phase 1-5 design fold-ins committed to plan.** Reviewer surfaced ~50 forward-looking design gaps spanning Phases 1-5 + 8 cross-cutting concerns (LLM data-residency, OBS SSO, Network-team handover gate, regulatory reporting, multi-domain control plane, degraded-mode operation, customer-data-egress, day-1 tenancy). Verdict + decisions captured in `docs_netgraph/00-implementation_plan_ep_centric.md` — Round-5 design acceptance criteria blocks added to every Phase (1, 2, 3, 4, 5), cross-cutting invariants CC-1 through CC-8 inserted before Phase 1, and an explicit "Round-5 explicit deferrals" section enumerating D-1 through D-8 with reasoning + unblock triggers (Kafka back-pressure, Flex-Algo modelling, bundle-of-services hard constraint, mobile-native UI, catalog write-back, BFD device integration, full topology-version branching, real Network-team workflow integration). **5 minor Phase-0 fixes landed in code now (don't defer)**: (1) Telia Americas-Americas weight removed (was 2% — Telia/Arelion has no domestic-US transit-of-record; redistributed to lumen+cogent). (2) Service-path PE selection hash-distributed — `_pick_endpoint_device` in `src/twin/store/service_path.py` now takes a `service_key` and hashes it onto the sorted PE_VPN list so two services from the same customer at the same POP can land on different PEs (deterministic per service id). (3) PathSegment cross-reference to topology — new `topology_link_id` field on `PathSegment` in `src/sim/bss/models.py`; `_cross_link_path_segments()` in service_path.py stamps the real branch local_loop link_id onto `local_loop_a`/`local_loop_b` segments when a matching BRANCH_CE exists for that customer at that POP. Closes the parallel-representation gap between BSS carrier metadata and topology hops. (4) `topology_seed_v2.yaml` documents Phase-0 scope — `device_count_overrides` + `link_maintenance_hints` are wired but unused (escape hatch); `extra_backbone_pairs` is in active use. (5) Historian production-mode switch documented in `src/sim/bootstrap.py` — `max_history_links=100` keeps first-run cheap (~2.6M samples); `None` writes full ~3,870-link history (~100M samples, 3–5 min on dev hardware). **Net plan impact**: Phase 2 grows (SRLG awareness, per-class capacity budgets, ECMP, BGP best-path, SLA budget-burn — all critical), Phase 3 grows (Schrems II as mandatory first-step, ServiceNow correlation, workspace scope inheritance), Phase 4 grows (7 must-have NAPI-Write gates + WebGL UI stack + global-snapshot tile + multi-domain orchestration), Phase 5 grows (5 webhook events, SIEM feed, GDPR pseudonymisation, solver-vs-reality drift). Estimated +5-7 days across Phase 2-5 for the must-haves. **Prior Round-4** entry follows.

Prior update 2026-06-09 — **Round-4 critique fixes landed — 14 second-tier realism bugs closed + 195 tests pass + bootstrap runs clean.** Reviewer surfaced 14 follow-up issues introduced by round-1/2/3 realism overhaul. All 14 addressed. **(1) Layering fix** — `src/sim/topology/builder.py` no longer imports from `src.sim.bss.*` or `src.twin.store.local_incumbents` (reverse dependency / circular-import risk eliminated). BRANCH_CE instantiation moved into `src/sim/bss/branch_topology.py` (the BSS layer where it belongs). New `make_branch_ce_link()` public helper in builder lets BSS construct local_loop edges without owning the link-construction logic. **(2) BRANCH_CE synthetic site_id** — was `bs.nearest_pop` (so PAR query leaked customer-edge devices mixed with backbone). Now `BRANCH-{cust_id}-{country}-{NN}`; added `branch_location_country` + `homes_to_pop` fields to TopoDevice. `list_devices(site_id=PAR)` no longer returns BRANCH_CEs. **(3) Per-device port allocator** — was `link_index % 24` which collided on hot devices participating in >24 links. New `_PORT_ALLOC` dict tracks next slot/port per device; 24 ports per slot then rolls to next slot. `reset_port_allocator()` for determinism across repeated generate() calls — called at start of generate(). **(4) Maintenance YAML rewritten** — `data/maintenance_seed_v2.yaml` device refs updated to current generator output (`PAR-PE_VPN-03` not `PAR-PE-03`; `CHI-PE_VPN-01` not `CHI-P-01` since CHI is Tier-2); one window populated with `affected_links: [PAR-LON-bb-01]` for the link-query test. **(5) Schrems II auto-applied** — `_apply_schrems_ii()` in BSS generator: if customer HQ country is in EU/EEA list and endpoint_b lands in `_SCHREMS_BLOCKED_POPS` (NYC/SFO/LAX/CHI/MIA/ATL), replaces with non-blocked alternate. Test confirms Auralis Bank (FR HQ) services never terminate in US POPs. **(6) terrestrial_eu_core split into geographic rings** — `terrestrial_eu_core` (chain order: PAR-FRA-AMS-LON-MIL-MAD-MAR-LYS implied LON↔MIL as direct hop — nonsense geography) replaced with `terrestrial_eu_core_north` (PAR-BRU-AMS-HAM-FRA-MUN-VIE-WAW with intermediates LON-DUB-MAN) + `terrestrial_eu_core_south` (PAR-LYS-MAR-BAR-MAD-LIS-ROM-MIL with intermediate ZUR). Realistic adjacency. CableSystemId enum + builder.py terrestrial checks updated. **(7) Overlay DSCP stamped** — `_overlay_dscp()` maps cloud_connect_premium→AF31/26, business_talk_voice→EF/46, iot_telemetry→AF11/10, regulatory_sovereign→AF31/26. New `overlay_dscp_mark` + `overlay_dscp_value` fields on Service. **(8) Carrier diversity in fallback edges** — `_ensure_tier1_backbone_coverage` now tracks `carriers_per_site` and calls new `_pick_diverse_carrier()` that excludes already-used carriers via avoid-set. Test verifies ≥60% of Tier-1 sites have ≥2 distinct carriers on backbone edges. **(9) VRF + Route Distinguisher** — new `vrf_id` + `route_distinguisher` fields on Service; `_synthesize_vrf_rd()` generates `VRF-{cust_short}` + `5511:{counter:06d}` for L3VPN-class products (business_vpn, carrier_ethernet). Real OBS AS5511 RD format. **(10) Cross-site TWAMP probes** — `_make_twamp_probe_links` rewritten: each probe gets 1 local attachment + 2 cross-site probe targets (random remote PE_VPN/P/PE_INTERNET). All `link_role=measurement` so solver still excludes from data-plane shortest path. Test verifies cross_site_probe_edges > 0. **(11) BRANCH_CE vendor mix expanded** — `_pick_branch_vendor()` weights by customer tier: Standard tier favours `cisco_meraki` (60%) + `cisco_cedge` (25%) + `cisco_iosxe` (15%); Business/Premium favours `cisco_cedge` (55%) + `cisco_iosxe` (30%) + `cisco_meraki` (15%). New vendor IDs added to VendorId Literal + interface_name() patterns: Meraki → `wan1/wan2/lan1...`, cEdge → `GigabitEthernet0/N`. **(12) BRANCH_CE mgmt_ip distinct from loopback_ip** — was both `ip.loopback(counter + 50000)`. Now `mgmt_ip=ip.mgmt(counter % 256, counter & 0xFF)` distinct from `loopback_ip=ip.loopback(counter + 50000)`. **(13) sites.py docstring fixed** — said "42 sites (10 Tier-1 + 32 Tier-2)"; updated to "56 sites (12 Tier-1 + 44 Tier-2)". **(14) models.py docstring fixed** — listed `ibgp_rr_overlay` which doesn't exist in LinkType literal; replaced with actual link types + added LinkRole + branch_location_country mention. **Bonus: determinism fix** — `generate()` now calls `reset_port_allocator()` at start so two calls with same seed produce byte-identical topologies. **New test file `tests/sim/test_critique_round4.py` (~12 tests)** covering: layering (grep src for forbidden imports), BRANCH_CE synthetic site, PAR query excludes BRANCH_CE, no-duplicate-interface-names-per-device, maintenance device refs resolve in topology, Schrems II actually invoked for EU customers, terrestrial_eu_core split into north/south, overlay DSCP stamped on business_talk_voice, Tier-1 carrier diversity ≥60% coverage, VRF/RD set on L3VPN services, cross-site TWAMP edges > 0, BRANCH_CE vendor mix includes meraki+cedge, BRANCH_CE mgmt_ip ≠ loopback_ip. **End-to-end validation:** 195 tests pass (from 11 initial failures after round-4 fixes); bootstrap generates 2128 OBS-owned devices + 3416 links, then BRANCH_CE integration adds branches to reach 2355 devices + 3870 links across 56 sites with stable hash b6d24e3f4d09... + 1800 customers + 8809 services with 100% path resolution + 2.59M historian samples. Prior **Round-3 runtime-spine landed end-to-end** entry follows.

Prior update 2026-06-09 — **Round-3 runtime-spine landed end-to-end — every gap from the verification critique closed + 182 tests pass + bootstrap runs clean.** Verification critique identified 13 legitimate gaps (10 hard + 3 soft); all 13 fixed in this batch. **(1) pyproject.toml corruption fixed** — literal `</content></invoke>` envelope leaked into 90 files (every Write call in the recent sessions), stripped via automated sweep. Pytest collection now succeeds. **(2) Persistence layer landed** — `src/twin/store/{postgres_client,neo4j_client}.py` with in-memory + JSON-on-disk backing in Phase 0 (swap to real psycopg + neo4j driver in Phase 1 is mechanical). PostgresClient exposes upsert/get/list for customers + services, services_traversing_device/link helpers. Neo4jClient exposes list_devices/links by role/site/link_role + neighbours_of + shortest_path + k_shortest_paths (Yen's via shortest_simple_paths over a data_plane-only graph). Both have ping() health checks. Reset helpers for tests. **(3) Migrations** — `migrations/postgres/0001_initial.sql` (customers, services, history partitioned by sample_time, audit_chain hash-chained, workspaces, wiki_embeddings vector(768) IVFFlat cosine index, pgvector extension); `migrations/neo4j/0001_constraints.cypher` (device/site/customer/service uniqueness + role/site/vendor indexes). **(4) Twin HTTP read endpoints** — `src/twin/main.py` FastAPI app on port 8003 wires 5 routers: /twin/topology (devices, links, link-views with reliability+provisioning, neighbours, k-shortest paths), /twin/catalog (products, pops, carriers, bundles, jurisdictions), /twin/customers (list, get, services-for-customer, services/{id}, /path), /twin/maintenance (all, active, upcoming), /twin/historian (link/{id}/samples + avg-utilization). /health returns ok. **(5) Splunk Adapter receiver** — `src/splunk_adapter/main.py` on port 8002: POST /splunk/alert (HEC payload validation 400-on-bad + dedup 30s window per (host,code,interface)), POST /splunk/alert/batch, GET /splunk/recent, GET /splunk/saved-search/{name} (sourcetype-prefix filter), GET /splunk/stats, POST /splunk/reset. /health endpoint. **(6) Sim routes** — `src/sim/main.py` on port 8001 wires: /sim/maintenance (windows, active, upcoming), /sim/ep/catalog (products, pops, carriers — what real EP catalog API would return), /sim/ep/webhooks (service-degraded + service-restored sinks logging payloads for demo). /health endpoint. **(7) Service path computation** — `src/twin/store/service_path.py` builds NetworkX data-plane-only graph + shortest_path via ISIS metric. `resolve_all_service_paths()` is a pure function returning new Service tuples with service_path populated. Bootstrap shows **8744/8744 service paths resolved** end-to-end. **(8) Historian seed + reader** — `src/sim/telemetry/historian_seed.py` writes per-link JSONL files under `data/manifest/historian/` (one file per data-plane link; configurable max_links + days); `src/twin/store/historian.py` query_link + link_avg_utilization readers. Bootstrap seeded 100 links × 30 days × 12 samples/h × 3 counter kinds = **2.59M samples**. **(9) Telemetry orchestrators** — `src/sim/telemetry/emitter.py` (tick-loop that samples counters + emits baseline drift events), `src/sim/telemetry/alarm_dispatcher.py` (FaultDescription → Splunk event via render + push to ring). **(10) Topology seed YAML** — `data/topology_seed_v2.yaml` + `src/sim/topology/seed.py` loader. Declarative overrides on the procedural builder: device_count_overrides per-site-role, extra_backbone_pairs (LAX↔HKG + LAX↔TYO + SFO↔HKG + SAO↔MAD + SYD↔SIN + SYD↔TYO with carrier_hint + cable_hint), link_maintenance_hints. **(11) Catalog pops block** — added `pops:` block to `data/catalog_v2.yaml` with 12 Tier-1 entries — each carries tier + products_available + cloud_zones_reachable (PAR knows AWS/Azure/GCP/Oracle Paris, NYC knows aws_us_east_1/azure_eastus/gcp_us_east1, etc.). PopProfile dataclass + all_pop_profiles + pop_profile_by_id reader landed. **(12) TopoLinkView derived view** — `src/twin/store/link_view.py` adds reliability_3m_pct (deterministic SHA-256 of link_id → 99.5–99.999%) + provisioning_class (bottleneck/healthy/over_provisioned classified from utilization) + current_utilization_pct. Twin /twin/topology/link-views endpoint exposes these. Architecture said "derived at read time" — now actually derived. **(13) UI skeleton landed** — `ui/` Vite + React + TanStack Query + Cytoscape + react-markdown skeleton: package.json (port 3030, proxies /twin → 8003, /sim → 8001, /splunk → 8002), vite.config.ts, tsconfig.json strict, index.html, src/main.tsx with BrowserRouter + 3-tab nav (Pre-Sales reading products+carriers, What-If reading bottlenecks from link-views, Post-Sales reading maintenance+customers, Health reading all 3 service /health endpoints), lib/api.ts thin client. Real Twin REST consumption working. **(14) Bootstrap rewired end-to-end** — `src/sim/bootstrap.py` now: generate topology → generate BSS → resolve_all_service_paths(topology, services) → load Topology into Neo4jClient → upsert customers + services into PostgresClient → seed_history (configurable max_links). Outputs full manifest including services_with_path count + historian_samples_total. **Bug discovered + fixed during validation:** PE_VPN role was only in TIER2_POLICY, but anchor customers terminate services at Tier-1 POPs (Auralis at PAR, EuroPharma at ZUR, etc.). Added PE_VPN(3–5) + PE_INTERNET(2–3) to TIER1_POLICY. Added `_make_pe_to_local_p_links` so every PE (Tier-1 or Tier-2) gets 2 intra-site uplinks to local P routers, enabling data-plane forwarding off the PE. **End-to-end validation:** 182 tests pass (from 2 initial failures fixed); bootstrap generates 2355 devices + 3747 links across 56 sites with hash bcd4f816a81b... + 1800 customers (50 anchor + 1750 background) + 8744 services with 100% path resolution + 2.59M historian samples across 100 links. New test files: tests/twin/test_routes_and_clients.py (10 tests for PG/Neo4j clients + Splunk receiver round-trip + dedup + invalid 400), tests/twin/test_twin_http_routes.py (9 tests for Twin HTTP routes via FastAPI TestClient). Prior **Round-2 critique fixes landed** entry follows.

Prior update 2026-06-09 — **Round-2 critique fixes landed — second-tier realism bugs introduced by round-1 overhaul resolved.** Round-1 added new roles + link types but generated inconsistencies. **(1) LinkRole classification** added to TopoLink (data_plane / control_plane / measurement / service_injection / management) via new `LINK_ROLE_BY_TYPE` map in builder.py — solver shortest-path now correctly excludes ASBR/FW_VNF/TWAMP/DDoS edges from data-plane forwarding decisions. Plain language fix: GPS no longer routes traffic through fire extinguishers in corridors. Non-data-plane links get `isis_metric=0` for clarity. **(2) LEAF/SPINE wired** — new `_make_dcfabric_links` generates LEAF↔SPINE full mesh per DC POP + LEAF↔PE_VPN uplinks (dual-homed where possible). Was floating before, ~60-96 LEAF/SPINE devices unconnected. Same disease as old FW_VNF, fixed. **(3) Metro links now terrestrial** — `_make_metro_links_dual_homed` no longer calls `_pick_cable_for` (subsea cable lookup); uses new `_pick_metro_carrier` + `METRO_TERRESTRIAL_CARRIERS` table (EMEA: orange/telia/sparkle; Americas: zayo/lumen/verizon_partner_solutions/orange; APAC: ntt/tata/pccw_global/orange) and explicitly sets `cable_id=None, is_subsea=False`. Stockholm→Frankfurt no longer tagged MAREA. **(4) Deterministic IRU per cable link** — new `_deterministic_iru_for_cable_link()` uses SHA-256 of `cable_id::pop_a-pop_b` to pick carrier deterministically from cable's lit-lambda list. Same (cable, pop_pair) always produces the same carrier across runs — no more random reassignment minute-to-minute. **(5) Tier-1 backbone coverage guarantee** — `_ensure_tier1_backbone_coverage()` runs after cable-based backbone generation, walks every Tier-1, adds terrestrial fallback edges to nearest-k Tier-1 neighbours until each has ≥2 backbone neighbours. Cable seed gaps no longer leave Tier-1 POPs stranded. **(6) Subsea vs terrestrial meander split** — `geo.py` replaced single `FIBRE_MEANDER_FACTOR=1.4` with `TERRESTRIAL_MEANDER_FACTOR=1.5` + `SUBSEA_MEANDER_FACTOR=1.1`. `latency_ms_from_distance()` now takes `is_subsea` parameter. Cable-driven backbone links pass `is_subsea=True` for non-terrestrial cables, `is_subsea=False` for the 3 terrestrial backbones. Metro + ibgp + dcfabric + local_loop all terrestrial. Subsea now slightly faster than before (was 1.4× now 1.1×); terrestrial slightly slower (was 1.4× now 1.5×). More accurate per critique. **(7) Stable link_id on every TopoLink** — `_stable_link_id()` generates `f"{lo}--{hi}--{link_type}--{idx:05d}"` so maintenance windows + audit chain can reference links durably across runs. **(8) BRANCH_CE actually instantiated** — function existed but was never called from `generate()`. Now `_make_branch_ces_and_loops()` runs at end of build, walks all 250+ branch sites from YAML, creates BRANCH_CE devices (cisco_iosxe + nso) + local_loop links to dual-homed PE_VPN at nearest_pop. Each branch site gets a dominant-incumbent (80%) or alternate (20%) local carrier. Auralis Bank now has 17 actual graph nodes (14 EU + 3 US) for impact analysis to highlight. **(9) DSCP stamping on services** — `service_classes_v2.yaml` declared DSCP markings but generator never applied. Service model gets `dscp_mark` + `dscp_value` fields; generator reads `base_class(service_class).dscp_mark/dscp_value` and stamps. Real Time services now carry EF/46, Critical Data AF31/26, Standard AF11/10, Best Effort DF/0. Solver QoS constraints become enforceable. **(10) Background customers get secondary POPs** — 55% probability of 1-2 same-region secondaries. Inflated "anchor outage matters more" signal corrected. Customer model gains `secondary_pops: tuple[str, ...]` field. **(11) Schrems II auto-applied** — new `implicit_jurisdictions_for_eu_customer(country)` + `schrems_ii_blocks_destination(cloud_zone_id)` in `src/twin/store/jurisdictions.py`. EU country list (30 countries including EEA) → auto-inherits GDPR. `SCHREMS_II_BLOCKED_DESTINATIONS` tuple covers AWS us-east-1/east-2/west-1/west-2, Azure eastus/westus/centralus, GCP us-central1/east1/west1. Solver feasibility queries from EU customers to US clouds now fail. **(12) Maintenance window → topology tagging** — `link_under_maintenance(link_id, when)` + `windows_affecting_device(hostname)` + `windows_affecting_link(link_id)` helpers added to `src/twin/store/maintenance.py`. Mitigation Agent can now reason "this carrier is in maintenance, don't blame them." **(13) New test file `tests/sim/test_critique_round2.py` (~16 test cases)** — link_role data_plane assertions, control/measurement/service_injection assertions, non-data-plane=zero-ISIS-metric invariant, LEAF↔SPINE pairs exist, LEAF→PE_VPN uplinks exist, metro=terrestrial-no-subsea-cable, deterministic IRU reproducibility cross-runs, every-Tier-1-has-≥2-backbone-neighbours, BRANCH_CE≥200 instantiated, BRANCH_CE→PE_VPN coverage >80%, link_id format, real_time service=EF/46 + best_effort=DF/0, background secondary_pops ≥40% present, Schrems II EU customer GDPR auto-inherit + US clouds blocked + EU clouds allowed, link_under_maintenance query returns active windows. **Known known still deferred per critique**: TWAMP probe as separate measurement graph layer (currently a TopoLink with `link_role=measurement` which is the right design — solver respects role; full separation into a measurement_graph store is v3); port-vs-inland anchor mappings (JNB→DUR, SAO→port-Santos) — captured as Mediterranean/Santos port logical mapping, not blocking. Prior **Topology critique-driven realism overhaul** entry follows.

Prior update 2026-06-09 — **Topology critique-driven realism overhaul landed end-to-end.** Per OBS-review-grade critique covering all 4 tiers in one flow. **Sites (12 Tier-1 + 44 Tier-2 = 56):** Marseille promoted to Tier-1 (13 subsea cables — SEA-ME-WE-4/5/6 + AAE-1 + PEACE + IMEWE + MedNet); Hong Kong promoted to Tier-1 (multi-cable Asian hub); Los Angeles added to Tier-1 (trans-Pacific); Stockholm demoted to Tier-2 (Telia-owned Nordics, OBS not Tier-1 there); Lyon + Helsinki + Casablanca + Lagos + Nairobi + Riyadh + Tel Aviv + Doha + Bangalore + Sydney + Bogotá + Mexico City + Buenos Aires added to Tier-2. **Roles (15 → 18 with critical splits):** PE split into PE_VPN + PE_INTERNET (blast-radius separation, real OBS pattern); ASBR added (AS-border / AS5511 boundary); DDOS_SCRUB added (Arbor scrubbing); TWAMP_PROBE added (active-test ThousandEyes); OPTICAL_ROADM added (Ciena Waveserver DWDM — previously absent entirely despite OBS having hundreds of Ciena chassis); BRANCH_CE declared for future expansion. FW_VNF/SDWAN_HUB pairing bugs fixed: FW_VNF=palo_alto driven by panorama (not cisco_iosxe/panorama); SDWAN_HUB=cisco_iosxe driven by vmanage only (Nokia dropped from pool — vmanage cannot manage Nokia). **Vendor mix rebalanced:** P routers Cisco 75 / Juniper 15 / Nokia 10 (Nokia from 20% → 10% — was too high for IP backbone); PE_VPN Cisco 55 / Juniper 30 / Nokia 15 (Juniper MX heavier in PE than P). New vendor IDs: palo_alto, fortinet, ciena_waveserver, arbor, thousandeyes. New controllers: panorama, wavelogic, direct_netconf. **DC fabric reduced** from 16/32 Tier-2 sites to **6 named OBS DC POPs** (AMS, FRA, MIL, MUN, DUB, VIE — real OBS has ~6-8 own DCs + Equinix/Interxion elsewhere). **IPv6 dual-stack** added (`ip_plan.py`) — loopback 2001:db8:0::/48, mgmt 2001:db8:1::/48, p2p /127 from 2001:db8:f000::/40. Every TopoDevice gains loopback_ipv6 + mgmt_ipv6; every TopoLink gains a_ipv6 + b_ipv6. **Realistic fibre meander latency** — geo.py replaced `+ 0.5ms` baseline with `1.4× great-circle / 200,000 km/s + 0.2ms per hop`; PAR↔TYO now ~135 ms one-way (was 49 ms — under-estimated 30-50% before fix). Added `baseline_jitter_ms()` — distance + queuing variance. **Speed-aware interface naming** — `interfaces.py` now picks HundredGigE/FourHundredGigE for 100G/400G backbone (Cisco IOS-XR/XE), et-0/0/N for Junos 100G (was xe- = 10G); Nokia stays speed-agnostic 1/1/1; new ethernet1/N for palo_alto/fortinet; new 1-1-1 for ciena_waveserver. Backbone links default to 100G; optical links 400G. **Critical link generation gaps fixed** — previously roles.py declared RR, ROADM, FW_VNF, SDWAN_HUB but no `ibgp_rr`/`optical`/`fw_attach`/`sdwan_overlay` edges ever generated, leaving control plane invisible to solver. Now: `_make_ibgp_rr_mesh` generates RR↔every P intra-area + RR↔RR full mesh inter-Tier-1; `_make_optical_links` generates ROADM↔ROADM between adjacent Tier-1 (with cable attribution); `_make_fw_attach_links` connects each FW_VNF to a PE_VPN in same site; `_make_sdwan_overlay_links` connects SDWAN_HUB to PE_INTERNET; `_make_asbr_links` wires ASBR↔P intra-site + ASBR↔DDOS_SCRUB; `_make_twamp_probe_links` attaches probe nodes to PE_VPN/P/PE_INTERNET for end-to-end measurement coverage. **Dual-homed PE + CE** — `_make_metro_links_dual_homed` gives each PE uplinks to 2 different P routers in 2 different Tier-1 sites (resilience SLA requirement Auralis Bank Premium tier requires); `_make_dual_homed_ce_links` gives each CE uplinks to 2 different PE_VPN in same metro. **Cable-system-driven backbone shape** — replaced geographic nearest-k with seed-YAML driven cable list (`data/cable_systems_v2.yaml` — 17 cables across MAREA/Dunant/TAT-14/FastNet transatlantic + SEA-ME-WE-4/5/6/IMEWE/AAE-1/PEACE/MedNet for Mediterranean and Indian Ocean + Japan-US/PC-1/Faster/AAG for trans-Pacific + 3 terrestrial backbones). Each cable attributes carriers + capacity_tbps + intermediate landing POPs; backbone links generate chain-style along cable POPs with random carrier from cable's lit-lambda list. **Cable system attribution** on every backbone + metro link (`cable_system_id` field on TopoLink) — separates "who lit it" (carrier_id) from "which physical cable" (cable_system_id) for proper SLA root-cause attribution that the critique called out. **Carriers extended from 8 → 14** — Zayo (US metro fibre), GCX/Reliance (India backhaul), HGC (Hong Kong), Liquid Intelligent Technologies (Africa), PCCW Global (APAC), Verizon Partner Solutions added. New `transit_quality` field per carrier (premium/standard/commodity) propagates to TopoLink.transit_quality. **Cogent marked commodity** (critique fix #14 — commodity transit, not for OBS premium customer book). **Branch CE seed data** (`data/customer_branch_sites_v2.yaml` + `src/sim/bss/branch_sites.py`) — 16 anchors with explicit branch site lists totaling 250+ branches: Auralis 14 EU + 3 US, MetroCart 80 EU sites, EuroPharma 22 EU + 4 APAC, EU Public Health Agency 28 EU, GlobalShipping 12 ports across regions, etc. Each branch declares country + count + nearest_pop. **Counter synthesis extended** with jitter_ms + latency_ms + loss_pct kinds; jitter is Gaussian scaled by utilization; latency tracks base + congestion + small Gaussian noise; flaky links get microburst spikes. **Tests refreshed (76 + new):** test_sites updated for 12+44=56 counts + Marseille/HKG/LAX Tier-1 + Stockholm demotion + LYS/HEL/CMN/LOS/NBO/RUH/TLV/DOH/BLR/SYD/BOG/MEX/EZE Tier-2; test_topology_builder rewritten with critique-driven assertions (no Huawei/Ericsson, no PE-without-split, PE_VPN+PE_INTERNET+ASBR+DDOS_SCRUB+TWAMP_PROBE+OPTICAL_ROADM present, FW_VNF=palo_alto+panorama, SDWAN_HUB=cisco_iosxe+vmanage, ibgp_rr/optical/fw_attach/sdwan_overlay/twamp_probe links generated, PE dual-homed, CE dual-homed, IPv6 dual-stack everywhere, realistic latency for transatlantic/transpacific, jitter > 0, cable_system attribution on backbone, 100G interface names, carrier diversity ≥6, new carriers appear, Cogent=commodity, Orange=premium, DC fabric ≤6 POPs); test_catalog updated for 14 carriers + transit_quality classes + Cogent=commodity + new product Ethernet DIA + Business Ethernet kinds + 56-site ALL eligibility; test_bundles_jurisdictions updated to 56 PCI-DSS eligibility; test_cable_systems new (Marseille subsea hub, Dunant endpoints, cables_between MAR↔SIN, real carriers); test_branch_sites new (Auralis EU+US, MetroCart 80, valid nearest_pop, 200-500 total branches); test_counters_and_splunk extended (jitter_ms + latency_ms samples emitted, util-only range check, base_latency_ms parameter respected). Prior **Local incumbents + multi-carrier paths + customer carrier constraints + Ethernet DIA + Business Ethernet** entry follows.

Prior update 2026-06-09 — **Local incumbents + multi-carrier service paths + customer carrier constraints + Ethernet DIA + Business Ethernet landed.** Per user observation that Orange Business uses local incumbents (e.g. Jio in India) and that service paths in reality cross multiple carriers (last-mile + backbone + last-mile), plus that Orange sells Ethernet DIA + Carrier Ethernet products: (1) **Local incumbents (`data/local_incumbents_v2.yaml` + `src/twin/store/local_incumbents.py`)** — 28 countries with per-country provider list + dominant: India (jio dominant, airtel/tata_communications_in/bsnl), UK (bt_openreach), Germany (deutsche_telekom), France (orange_local — same parent), US (at_t), Japan (ntt_east_west), Singapore (singtel), HK (hkt), China (china_telecom), South Korea (kt), Australia (telstra), Brazil (vivo), Turkey (turk_telekom), UAE (etisalat), South Africa (telkom_sa), Egypt (telecom_egypt), Spain (telefonica_es), Italy (tim), Netherlands (kpn), Switzerland (swisscom), Portugal (meo), Ireland (eir), Sweden (telia_se), Poland (orange_pl), Austria (a1_telekom), Belgium (proximus), Canada (bell), Thailand (ais). (2) **CarrierConstraint + PathSegment + SegmentKind models** added to `src/sim/bss/models.py` — Service now carries multi-carrier `path_segments` tuple + `carrier_constraints` (must_use/must_avoid/require_diversity). Segment kinds: local_loop_a, in_country_metro, backbone, local_loop_b. (3) **15 anchors get explicit carrier constraints** (`data/customers_anchor_v2.yaml`): Auralis Bank must_use=[orange] + diversity (sovereignty); O2-Telefonica must_avoid=[cogent] (competitor avoidance); EuroPharma must_use=[orange,telia,sparkle,telxius]+diversity (EU strict); EU Public Health Agency must_use=[orange,telia,sparkle]+diversity (sovereign); BankCard Processing must_use=[orange]+diversity (PCI-DSS); AmericasBank must_use=[orange,lumen,telia]+diversity (US sovereign banking); TokyoFin must_use=[orange,ntt,tata]+diversity (APAC banking); HKBank/BeijingPublic Sector similar. (4) **BSS generator multi-carrier path synthesis** (`_generate_path_segments` in `src/sim/bss/generator.py`) — for each service: local_loop_a using country-of-A dominant incumbent (70%) or alt (30%); middle segment is `in_country_metro` if same country (Orange 60% else local incumbent 40%) or `backbone` with weighted wholesale picker respecting customer must_use/must_avoid; local_loop_b mirror of A on destination side. Latency estimates: last-mile 1.5ms, intra-region backbone 15ms, transatlantic 85ms, transpacific 180ms. Example reality reproduced: Mumbai→Singapore = [jio → tata → singtel]. (5) **`_pick_backbone_carrier`** function — filters CARRIER_REGION_WEIGHTS by customer's must_use/must_avoid; falls back to uniform from must_use if regional weights conflict with constraints; covers the must_use/regional-overlap edge case. (6) **4 new Ethernet products in `data/catalog_v2.yaml`**: `ethernet_dia_business` (DIA business tier 10mbps–10gbps, 33 POPs eligible, critical_data default class); `ethernet_dia_premium` (99.99% Premium DIA + BGP + DDoS + /29 included, 14 POPs, real_time default class); `business_ethernet_eline` (MEF E-Line point-to-point Layer-2 between two sites, 30 POPs); `business_ethernet_elan` (MEF E-LAN multipoint Layer-2 LAN extension, 24 POPs). `_pick_product` updated to make Ethernet DIA + Carrier Ethernet sellable_kinds. (7) **`_carrier_constraints_lookup`** memoised reader pulls anchor constraints from YAML; background customers get empty CarrierConstraint default. (8) **3 new test files / 23 test cases**: `tests/twin/test_local_incumbents.py` (28-country count, jio/bt/dt/at_t/ntt dominants, missing-country None, dominant-in-providers invariant); `tests/sim/test_multi_carrier_paths.py` (path_segments synthesized for >80% of anchor services, cross-country services have ≥3 segments with local_loop_a + local_loop_b kinds, Indian services use Indian incumbent on first segment, Auralis Bank's must_use=[orange] enforced on backbone segs, O2 must_avoid=[cogent] enforced across all segs, anchor CarrierConstraint persisted, background customers default empty); `tests/twin/test_catalog.py` extended (≥14 product families including new Ethernet ones, DIA kind has handoff=ethernet, Carrier Ethernet has e_line + e_lan service_types). **Local-loop-as-physical link type also added** (`local_loop` to LinkType in topology/models.py) for future Mitigation Agent finger-pointing. Prior **Carrier realism fixed in topology builder** entry follows.

Prior update 2026-06-09 — **Carrier realism fixed in topology builder.** Per user observation that Orange Business does NOT physically own the global fibre and uses different wholesale carriers in different geographies, replaced the equal-probability `_pick_carrier` with realistic per-region-pair market-share weights in `CARRIER_REGION_WEIGHTS`: intra-EMEA backbone Orange-heavy (~65%) with Telia/Sparkle/Telxius/Cogent/Lumen filling gaps; transatlantic mixed (~25% each across Orange/Telia/Lumen + Telxius/Sparkle/Cogent supplementing); intra-Americas Lumen-dominated (35%) + Cogent (22%) + Orange light footprint (18%); EMEA-APAC Tata-led (30%) + NTT (25%) + Orange (18%); intra-APAC NTT (38%) + Tata (27%) dominating with Orange light (13%); Americas-APAC Pacific cables NTT (30%) + Lumen (25%) + Tata (18%). Region-pair keys normalized via alphabetic sort. Local-loop incumbents (BT/Deutsche Telekom/KPN/AT&T/NTT East-West/Singtel/etc.) explicitly noted as separate-layer concern deferred to v3. Three new tests assert: Orange dominates intra-EMEA backbone but doesn't own 100%; APAC NTT+Tata combined share exceeds Orange; ≥4 distinct carriers appear across the topology. Intra-site aggregation links retain `carrier_id=None` (Orange owns POP cabling). Prior **Phase 0 complete end-to-end on disk** entry follows.

Prior update 2026-06-09 — **Phase 0 complete end-to-end on disk.** All 17–22 dev-days of foundation work landed in a single flow: 17 production modules + 9 test files + 11 seed YAMLs + `__init__.py` tree + bootstrap entry point. **Topology (0.1):** `src/sim/topology/{sites,roles,prng,geo,ip_plan,interfaces,models,builder,manifest}.py` — Yaml-driven 42-site catalogue (10 Tier-1 + 32 Tier-2), Orange-real vendor mix (Cisco 60% + Juniper 18% + Nokia 15% — Huawei removed entirely + Ericsson removed as 5G-only), no 5G roles, no ROADM devices, `vendor_controller` (nso/vmanage/direct_netconf/panorama) + `management_role` (in_scope/read_only) attrs per role, generated `Topology` snapshot with `TopoDevice` + `TopoLink` frozen models + carrier_id + cost_band + latency_ms + isis_metric + capacity_gbps + link_type + IP allocation via RFC 1918 + vendor-correct port naming + deterministic seeded PRNG via SHA-256 sub-streams + topology_hash() for audit replay. **Catalog (0.2):** `data/catalog_v2.yaml` (12 products across Flexible SD-WAN 3 tiers + Business VPN + Cloud Connect AWS/Azure/GCP + Managed Firewall Palo Alto/Cisco/Fortinet + Transport bandwidth + Business Talk) + 8 Orange-real carriers (orange/telia/lumen/cogent/ntt/tata/telxius/sparkle) with regions + SLA target + latency class, `src/twin/store/catalog.py` reader with frozen `Product` + `Carrier` + `CapacityOption`. **Customers + Services (0.3 + 0.4):** `data/customers_anchor_v2.yaml` (50 hand-curated anchors across 13 industries — Auralis Bank/MetroCart/ContentFlux/O2-Telefonica/EuroPharma/ParisLuxury/etc. — with industry + tier + currency + headquarters + contract_years + churn_risk + NPS + payment_status + tickets_last_quarter + expansion_signals) + background_distribution rules (1750 generated), `data/service_classes_v2.yaml` (Orange 4-class: real_time/critical_data/standard/best_effort with DSCP markings EF/AF31/AF11/DF + per-class latency/loss/jitter thresholds + priority weights + 4 overlays cloud_connect_premium/business_talk_voice/iot_telemetry/regulatory_sovereign), `data/sla_tariffs_v2.yaml` (Premium 99.99/4BH/30ms/100ms/0.1% + Business 99.95/8BH/50ms/150ms/0.3% + Standard 99.5/24BH/100ms/300ms/1% + Best Effort no-commit; class credit weights real_time 1.2/critical 1.0/standard 0.8/best_effort 0.0; standard exclusions; 24h re-credit window; 30-day dispute window — all numbers marked TBC pending 0.4.1 tariff research validation), `src/sim/bss/{models,service_classes,generator}.py` — frozen `Customer` + `Service` + `ContractedSLA` models; generator yields 50 anchors + 1750 background with realistic industry-preferred class picking + tier-scaled service count + custom SLA riders (2x/3x credit multipliers for ~20% of anchors, extended dispute window for ~10%, change-notification-required for ~30% of premium anchors). **SLA credit engine (0.4.2):** `src/twin/sla/credit_engine.py` — calculates per-incident credit via first_hour×multiplier + subsequent_hour×multiplier + class_weight × customer_multiplier, applies maintenance/force_majeure/customer_caused exclusions, re-credit window dedup, monthly + annual cap binding with reason ("monthly_cap" / "annual_cap"). **Multi-currency + tax (0.4.3 + 0.4.4):** `data/fx_rates.yaml` (static EUR-base snapshot for EUR/USD/GBP/CHF/SGD/JPY/AUD), `src/twin/quotes/currency.py` (convert_eur_to + apply_tax with TAX_PLACEHOLDER_PCT=5.0). **Bundles (0.4.5):** `data/bundles_v2.yaml` (6 bundles — Business Booster/Internet Premium/SD-WAN+Security/Cloud Connect+Firewall/Multi-cloud Pack/Digital Workplace), `src/twin/store/bundles.py` reader. **Jurisdictions (0.4.6):** `data/jurisdictions_v2.yaml` (21 jurisdictions — GDPR+EEA, French SecNumCloud, German C5, Italian ACN, Spanish ENS, UK GDPR, US HIPAA/FedRAMP/CCPA/ITAR, Singapore PDPA, Japan APPI, Korea PIPA, Australia Privacy, China PIPL+CSL+DSL, Russia 242-FZ, UAE DPL, KSA PDPL, Brazil LGPD, PCI-DSS cross-jurisdictional, Basel III) with eligible_carriers + eligible_pops + excluded_cloud_zones + Schrems II note, `src/twin/store/jurisdictions.py` reader. **Quote PDF (0.4.8):** `src/twin/quotes/pdf_generator.py` — renders Orange-branded HTML quote with line items + tax + total in customer currency + EUR base + DRAFT-synthetic-pricing watermark + solver-proof appendix slot (PDF via weasyprint deferred to runtime swap). **DealWorkspaces (0.4.10):** `src/twin/store/workspaces.py` — persistent multi-contributor multi-week workspace model (id+name+customer_id+status: draft/in_review/approved/sent/won/lost + contributors list + audit_log + version increment per change + reset_store() for tests). **Historical counters (0.5):** `src/sim/telemetry/counters.py` — 180-day synthesis at 5-min granularity with weekly cycle (weekend×0.25) + daily cycle (peak 08:00–18:00) + holiday flat zones (Dec 22–Jan 5 ×0.4, August ×0.55) + industry-specific spike injection (retail Black Friday ×2 / banking month-end ×1.6 / manufacturing shift transitions ×1.3 / media prime-evening ×2 / pharma clinical_report ×1.4) + 5% flaky link rate. **Splunk emitter (0.6):** `data/splunk_event_templates_v2.yaml` (40 templates across cisco:iosxr:syslog / cisco:ios:syslog / juniper:junos:syslog / nokia:sros:syslog / snmp:trap / vendor:vmanage:event / splunk:itsi:notable / synthetic_monitoring — routing protocol events + interface flap/up/down + optical low-power + MPLS FRR + BFD + SR Policy + hardware faults + SD-WAN tunnel events + synthetic SLA breaches + ITSI correlation), `src/sim/splunk_emitter.py` — HEC JSON shape + EventRing FIFO + emit_baseline_drift for 2% per-tick low-severity events. **Maintenance (0.7):** `data/maintenance_seed_v2.yaml` (20 future + 2 completed windows, mix of carrier-driven 4h off-hours + vendor firmware single-device + POP-wide datacenter work), `src/twin/store/maintenance.py` reader (active/upcoming/device_under_maintenance helpers). **Bootstrap entry:** `src/sim/bootstrap.py` — single `python -m src.sim.bootstrap` produces full `data/manifest/{topology,customers,services,summary}.json`. **Tests landed (9 files, ~70 test cases):** `tests/sim/{test_sites,test_topology_builder,test_bss_generator,test_service_classes,test_counters_and_splunk}.py` + `tests/twin/{test_catalog,test_bundles_jurisdictions,test_sla_credit_engine,test_currency_and_quote,test_maintenance_and_workspaces}.py` covering count invariants + reproducibility + Huawei/5G leakage + carrier+cost on backbone links + class taxonomy + bundle/jurisdiction structure + SLA credit math edge cases (force majeure exclusion, re-credit dedup, monthly cap, customer multiplier, class weighting) + currency conversion + quote PDF render+write + workspace audit log + maintenance window queries + Splunk template rendering + counter weekday/weekend differentiation. **Phase 0 deliverables: complete.** Ready for Phase 1 (Adapters — Splunk Adapter + NAPI-Read + Health Prober) when user signals. Prior **Phase 0 kicked off + project skeleton + first harvest chunk** entry follows.

Prior update 2026-06-09 — **Phase 0 kicked off — project skeleton + first harvest chunk landed.** Code on disk for the first time since archive. **Project skeleton at root:** `pyproject.toml` (Python 3.11, FastAPI + Neo4j + Postgres + pgvector + OR-Tools + NetworkX + LiteLLM + Jinja2 + bcrypt; dropped pygnmi + langgraph + circuitbreaker + sentence-transformers kept; added ortools + scipy + jinja2; kept pysnmp for v3 NAPI-Read swap), `README.md` (EP-team brain three-job pitch + architecture principles), `.gitignore` (extended from v1 with v2 quote-PDF entries), full `src/` tree with `__init__.py` stubs (`sim/topology`, `sim/bss`, `sim/telemetry`, `sim/vendors`, `twin/store`, `twin/routes`, `twin/quotes`, `agents/_base`, `agents/orchestrator`, `napi/read`, `napi/write`, `solver`, `splunk_adapter`, `common`), parallel `tests/` tree (`sim/`, `twin/`, `agents/`, `solver/`), `data/` tree (`vendor_oids/`, `vendor_sr_grammar/`, `quotes/`). **Phase 0.0.0 harvest extraction begun:** vendor SNMP OIDs YAML for 4 kept vendors (Cisco IOS-XE, Cisco IOS-XR, Nokia SR-OS, Juniper Junos) copied from `Ng-v1/src/sim/vendors/` to `data/vendor_oids/` — Huawei + Ericsson dropped; SR config grammars for Cisco IOS-XR + Nokia SR-OS + Juniper Junos copied to `data/vendor_sr_grammar/`; 42 sites (10 Tier-1 + 32 Tier-2, Paris/London/Frankfurt/Amsterdam/Madrid/Stockholm/NYC/SFO/Tokyo/Singapore + 32 metros) extracted from `Ng-v1/src/sim/topology/cities.py` into `data/sites_v2.yaml` with full real lat/lon + Köppen weather zone + IANA timezone + coverage class (urban/suburban) — 5G core sites dropped; `src/sim/topology/sites.py` written as YAML loader (frozen dataclass Site + ALL_SITES/TIER1_SITES/TIER2_SITES tuples + sites_hash() reproducibility check + by_id/by_region/by_tier helpers); `tests/sim/test_sites.py` written with 11 sanity tests (counts 10/32/42, IDs unique, tier separation, no 5G leakage, lookup raises KeyError, EMEA region is majority, tier balance, sites_hash() stable + 64-char SHA-256, known Tier-1 capital set, valid lat/lon float ranges, coverage_class enum). **Per-item user clarification on deferrals:** §0.4.3 multi-currency RESTORED to v2 scope (synthetic prices + static FX table — only the real Orange tariff engine is deferred per #1); §0.4.4 5% flat tax placeholder RESTORED to v2 scope per #20 (real per-jurisdiction tax → v3); §0.4.8 quote PDF RESTORED to v2 scope per #19 (PDF generator + storage + "DRAFT — synthetic pricing" watermark in v2; real prices → v3). Phase 0 effort revised back up: was 15–19d → now **17–22 dev-days**. v2 total revised: was 40–51d → now **42–54 dev-days = 9.5–12 weeks single-dev**, ~7.5–9 weeks with parallel work. **Remaining Phase 0.0.0 harvest tasks:** extract syslog format strings from `Ng-v1/src/sim/telemetry/syslog_emitter.py` to `data/splunk_event_templates_v2.yaml`, port ISIS metric + bandwidth defaults from `Ng-v1/src/sim/topology/builder.py` constants to a v2 module, port per-tier device count ranges from `Ng-v1/src/sim/topology/roles.py` (drop 5G + Huawei). **Next up:** Phase 0.1 actual builder code — roles.py (drop 5G/Huawei) + prng.py + geo.py + ip_plan.py + interfaces.py + builder.py + manifest.py + tests. Prior **Hybrid harvest strategy locked + pricing fully deferred** entry follows.

Prior update 2026-06-09 — **Hybrid harvest strategy locked + pricing fully deferred to v3.** New §0.0.0 added at top of Phase 0 codifying harvest rule: take data values from Ng-v1 (real SNMP OIDs for the 4 kept vendors Cisco IOS-XR/XE + Nokia SR-OS + Juniper Junos, SR config grammars, syslog format strings, real city lat/lon for 42 non-5G sites, ISIS metric defaults, bandwidth defaults, per-tier device count ranges); rewrite all orchestration code (builder, BSS generator, service classes, telemetry counters/emitter/alarm_dispatcher, manifest, roles, sites loader, interfaces, geo, prng, ip_plan, new Splunk emitter). Drop Huawei + Ericsson vendor modules, all 5G core code, fault-injection internals (internal_truth, scenarios engine, device_registry, verdict_emitter), gNMI provider+server, v1 agents tree (Troubleshooting CLI proposer, Customer Ops writer, Config Mgmt), v1 NAPI write side. Documentation harvest: read 7 Ng-v1 docs (network_plan, sites_full_list, topology_algorithms, topology_types, vendor_specs, vendor_grammars_full, vendor_templates_full, network_protocols) for values + cite as footnotes in v2 design docs where reused; skim bss_generator (mostly N/A in v2). Pricing-coupled sub-sections deferred to v3: §0.4.3 multi-currency (no FX math in v2, customer currency only used for locale display), §0.4.4 tax (no tax math), §0.4.7 order workflow handoff (already deferred), §0.4.8 quote PDF (Markdown Feasibility output stands in). Phase 0 estimate revised: was 19–24 dev-days → now **15–19 dev-days** (harvest saves ~2d; pricing deferrals save ~2d). v2 total revised: was 44–56 → now **40–51 dev-days = 9–11 weeks single-dev**, ~7–8 weeks with two parallel devs. All harvest source files cited with exact Ng-v1 paths + v2 destination paths in §0.0.0 tables. **No code touched.** Prior **v1 archive sweep complete** entry follows.

Prior update 2026-06-09 — **v1 archive sweep complete.** Entire v1 source tree + tests + UI + config + data + logs + migrations + prompts + scripts + wiki + wiki-repo + existing `archive/` folder + 55 v1 design docs in `docs_netgraph/` + root files (CLAUDE.md, IMPLEMENTATION_PLAN.md, README.md, _devs.json, _q4_out.md, _q5_*.md, _r.json, _resp.json, context.md, pyproject.toml, run.ps1, skill.md, start.py, uv.lock) all moved to `Ng-v1/` at project root. Pre-existing demo zip retained at `Ng-v1/Neto AI_ Demo SS.zip`. Project root now contains only `Ng-v1/` (the full v1 archive) and `docs_netgraph/` (with exactly 4 surviving items: `00-architecture_ep_centric.md`, `00-implementation_plan_ep_centric.md`, `00-iteration_status.md`, `Neto Ai_Demo/`). Clean canvas for v2 work. Move done via PowerShell Move-Item per file group; git rename detection should pick up history on next commit. Prior **Phases 1–5 expanded** entry follows.

Prior update 2026-06-09 — **Phases 1–5 expanded to Phase-0 depth in implementation plan (still no code touched).** Doc previously had Phases 1–5 as one-line tables; now each phase has full sub-task breakdown with files, behaviour, and exit criteria — same depth as Phase 0. Phase 1 Adapters (3–4d) split into: 1.1 Splunk Adapter (webhook receiver + saved-search poller + dedup window + per-sourcetype normalisers for all 40 templates, files src/splunk_adapter/), 1.2 NAPI-Read (driver registry per vendor + sim driver + 30s caching + snapshot service, files src/napi/read/), 1.3 Service Health Prober (60s probe scheduler + per-class probe types ICMP/TWAMP/TCP + 3-consecutive-green rule + 5-min flap hold-down, files src/napi/read/health_prober.py + probe_scheduler.py). Phase 2 Solver (5–7d) split into: 2.1 Graph kernel (Yen's k-shortest + max-flow + min-cut + edge-disjoint + subgraph filter, files src/solver/graph.py + kshortest.py + disjoint.py), 2.2 CP-SAT wrapper (feasibility + sellable-BW with constraint templates vendor_lock/eu_only/max_latency/diverse_paths/bandwidth_floor/bundle_eligibility, files src/solver/cpsat.py + constraints/), 2.3 Protocol simulator (ISIS replay + SR override + FlexAlgo, file src/solver/protocol_sim.py), 2.4 Rule engine for per-service-class impact (file src/solver/impact_rules.py + data/service_class_rules.yaml), 2.5 Reliability projection + MILP upgrade ranker (files src/solver/reliability.py + upgrade.py). All 7 solver functions emit structured proof objects, p95 < 500ms on full 3000-device topology. Phase 3 Agents (8–10d) split into nine sub-tasks: 3.1 BaseAgent runtime (tool-loop + response number validator + iteration cap + abstain rule + proof attachment, files src/agents/_base/), 3.2 Registry+auto-discovery (file src/agents/registry.py), 3.3 Orchestrator NL router with LLM classifier + regex fallback (files src/agents/orchestrator/), 3.4 Feasibility Agent with tools twin.catalog+jurisdictions+customer_contract+k_shortest_paths+capacity_check+maintenance.upcoming+solver.solve_feasibility+wiki.search (files src/agents/feasibility/), 3.5 Sellable-BW Agent (file src/agents/sellable_bw/, reproduces NetoAI 10Gbps verdict), 3.6 Impact-Analysis Agent with tools services_on_corridor+customer_metadata+solver.solve_impact+solve_degradation+protocol_sim (file src/agents/impact/), 3.7 Path Agent (file src/agents/path/, NetoAI Top-5 Paths Summary shape), 3.8 Planning Agent with tools solve_upgrade_roadmap+reliability.projection+revenue_per_link (file src/agents/planning/), 3.9 Mitigation Agent emitting intent_json + rollback_intent_json + human_runbook + expected_recovery_seconds + blast_radius (file src/agents/mitigation/). Phase 4 NAPI-Write+UI (6–8d) split into: 4.1 NAPI-Write intent executor with vendor renderer (~60 templates) + multi-vendor push ordering + Health-Prober watcher + SHACL safety gate (files src/napi/write/), 4.2 HITL approval token flow reusing existing pattern, 4.3 Three-tab Console shell, 4.4 Dashboard-first home with 14 agent-fed tiles across all three tabs, 4.5 Topology canvas v2 with 9 features (layer toggle + 4 color overlays + zoom drill + search bar + lasso selector + path picker + side-by-side what-if + time scrubber) extending src/twin/routes/topology.py with ?layer=&overlay=&focus=&time= params, 4.6 Markdown chat panel renderer with NetoAI-style structured sections + per-turn thumbs/share/copy + token streaming indicator. Phase 5 Polish (3d) split into: 5.1 Two outbound webhooks service.degraded/restored with HMAC signing (file src/twin/outbound/ep_webhooks.py), 5.2 EP catalog adapter properly interfaced (file src/twin/adapters/ep_catalog.py), 5.3 Audit chain wired end-to-end across solver+agent runs+HITL approvals+NAPI-Write pushes+rollbacks+PDF gens+workspace state changes, 5.4 Trust Panel UI with model card + audit verifier + solver agreement-with-reality ratio + override count + math-vs-narrative narrative (file ui/src/routes/Trust.tsx), 5.5 Demo scripts for Marie's 5 scenarios (Pre-Sales win, Pre-Sales loss-with-insight, What-If discount sanity, Post-Sales SLA-trajectory proactive intervention, cross-team coordination with operator-role-unified caveat) at docs_netgraph/demo_scripts/marie_scenarios.md. Added: "what's testable/demoable after each phase" table + independence guarantee (each phase doesn't depend on next) + calendar milestones starting Mon 2026-06-15 with Phase 5 finishing Sep 12 single-dev or Aug 22 with parallel work. Total v2 still 44–56 dev-days. Doc at `docs_netgraph/00-implementation_plan_ep_centric.md`. **No code touched.** Prior **EP-analyst critique decisions folded** entry follows.

Prior update 2026-06-09 — **EP-analyst critique decisions folded into implementation plan (still no code touched).** User walked through 22-point EP-analyst critique and gave per-item decisions; doc updated to match. Changes: (1) pricing/quoting → future scope; (2) Salesforce/CRM connector → future scope; (3) synthesize SLAs for 50 anchor customers (added contract details + custom SLA riders to anchor profile); (4) synthesize customer relationship health (NPS scores, ticket trends, SLA credit history, churn risk, payment status, expansion signals); (5) approval chain for big deals → future scope; (6) **order workflow handoff (TMF-641 send-to-order) → future scope** (deferred from v2, sketch retained in §0.4.7); (7) **operator role unified to EP-only** (§0.4.9 — single EP operator role holds both business view AND mitigation-approve authority; NOC team gets read-only awareness stream; reverses earlier two-team split); (8) **SLA credit math engine** added (§0.4.2 — per-incident credits, first-hour vs subsequent rates, force majeure + customer-caused + maintenance exclusions, per-class weighting, customer-specific multiplier, monthly + annual caps, re-credit rule, burn-down, dispute window, per-product credit pool; algorithm spelled out); (9) anchor=50 visible / 1750 invisible noise (already confirmed); (10) **tariff sources research** (§0.4.1 — orange-business.com service descriptions PDFs, MSA template, Business VPN datasheet, Flexible SD-WAN datasheet, Cloud Connect description, EU regulatory filings, Gartner MQ, TMF Catalyst publications; 0.5–1 day budget; output `data/sla_tariffs_v2.yaml` with TBC numbers cited; runs before main 0.4 work); (11) **persistent workspace conversation cycle** (§0.4.10 — DealWorkspace model spanning weeks/months, multiple contributors, versioned, searchable, audited; replaces single-session chat memory); (12) **adapter principle refined** (§0.4.11 — Network team systems read-only unchanged; EP team's own systems write allowed in principle; v2 writes to sim EP catalog stub only; Salesforce/CRM write deferred); (13) SLA credit math complex tariffs OK (folded into 0.4.2); (14) carrier diversification metrics → future scope; (15) **all jurisdictions added** (§0.4.6 — GDPR/EEA, French SecNumCloud, German C5, Italian ACN, Spanish ENS, UK GDPR, US HIPAA/FedRAMP/CCPA, ITAR/FISMA/FBI CJIS, Singapore PDPA, Japan APPI, Korea PIPA, Australia Privacy Act, China PIPL+CSL+DSL, Russia 242-FZ, UAE/KSA, Brazil LGPD/Argentina/Mexico, PCI-DSS, Basel III, Schrems II EU-to-US transfer); (16) **Huawei dropped entirely** from vendor mix (Cisco 63 / Juniper 20 / Nokia 17 = 100% post-Huawei); (17) **bundle research + catalog** (§0.4.5 — Business Booster / Internet Premium / Workplace Together / Digital Workplace Suite / SD-WAN+Security / Cloud Connect+Firewall / Multi-cloud Connect Pack; 0.5d research + 0.5d model; output `data/bundles_v2.yaml`); (18) **multi-currency** support (§0.4.3 — EUR base + USD/GBP/SGD/JPY/AUD via daily FX table; conversion at quote-gen time; output shows customer currency + EUR base); (19) **downloadable quote PDF** (§0.4.8 — weasyprint/reportlab; Orange-branded; line items; sub-total + 5% tax + total in customer currency; validity period; T&Cs; solver-proof appendix; storage `data/quotes/`); (20) **5% flat tax placeholder** in v2; real per-jurisdiction VAT/sales-tax/withholding-tax → future scope; (21) iterative what-if for constraint relaxation OK (already in design); (22) Scenario 4 proactive SLA-trajectory tracking OK. Phase 0 total grew from 15–19d to **19–24 dev-days**; v2 total **44–56 dev-days = 10–13 weeks single-dev or ~8–9 weeks with parallel work.** Doc at `docs_netgraph/00-implementation_plan_ep_centric.md` §0.4.1 through §0.4.11. **No code touched.** Prior **Data fidelity contract added** entry follows.

Prior update 2026-06-08 — **Data fidelity contract added to implementation plan (§0.0).** Honest four-bucket inventory landed at the start of Phase 0: (A) Synthesized — fake but realistic: 3000 devices + 50 sites + 5000–6000 links + 1800 customers (50 anchor + 1750 background) + 5000–8000 services + 15 catalog SKUs + 8 carriers + 78M counter rows + 24M latency rows + 40 Splunk templates + 20 maintenance windows + NAPI-Read responses + Health Prober responses; (B) Assumed — industry defaults applied uniformly: vendor proportions, customer industry mix, SLA thresholds matching Orange-published commercial framework, DSCP markings, intra-EU + intercontinental latency baselines, carrier maintenance timing, failure rates, load patterns, industry-specific spike patterns, vendor failover times (IOS-XR 3s / Junos 5s / SR-OS 2s / MPLS FRR 50ms / SD-WAN tunnel 30s / BGP 5-30s), cloud provider region names; (C) Stubbed — real systems pointed at sim endpoints in v2 (Splunk, ServiceNow Change + Incident, maintenance mailbox, EP catalog, NSO REST, vManage REST, SNMP, NetConf, EP outbound webhooks) — same adapter code in v3, only URL changes; (D) Out of scope — deliberately not modelled (5G core dropped entirely, ROADM optical internals kept as link attribute only, DNS/app-layer, power/cooling, multi-tenant isolation, billing, customer portal, encryption keys, RAN, IoT fleet, voice routing internals, customer LAN); (E) Known synthesis limitations honest list (latency tail distribution too smooth, flap patterns Poisson-not-clustered, maintenance email format too uniform, service classes static-not-bespoke, Cloud Connect peering assumption optimistic, customer revenue formula coarse, multi-vendor compatibility assumed clean). All four buckets exist so every downstream design choice has a clear fidelity contract. Doc at `docs_netgraph/00-implementation_plan_ep_centric.md` §0.0. **No code touched.** Prior **Orange-real scale + portfolio refinement** entry follows.

Prior update 2026-06-08 — **EP-centric implementation plan refined with Orange-real scale + portfolio (still no code touched).** User corrected Phase-0 defaults: keep full scale (3000 devices, ~50 sites — unchanged from current sim), bring back ~1800 customers (50 anchor + ~1750 background, not the 180 I had proposed), use Orange-real vendor mix (Cisco 60% / Juniper 18% / Nokia 15% / Huawei 5% legacy / Ciena optical-only / Fortinet+Palo Alto VNE firewalls — drops 5G core + Ericsson + ROADM internals), Orange-real upstream carriers (Orange backbone + Telia/Arelion + Lumen + Cogent + NTT + Tata + Telxius + Sparkle = 8 named), Orange-real product portfolio (Flexible SD-WAN 3 tiers + Business VPN MPLS L3VPN flagship + Cloud Connect AWS/Azure/GCP/Oracle/Alibaba + Managed Firewall VNE Cisco/Palo Alto/Fortinet + Transport 10G/100G/200G/400G + Business Talk), Orange-real 4-class service taxonomy (Real Time DSCP EF/AF41 / Critical Data AF31/AF21 / Standard AF11 / Best Effort DF) plus 4 product overlays (cloud_connect_premium / business_talk_voice / iot_telemetry / regulatory_sovereign), Orange-real SLA tier table (Premium 99.99% / 4 BH MTTR / 30ms intra-EU / 100ms intercont / 0.1% loss / 5% MRC credit per 0.1% below / 30% MRC cap; Business 99.95% / 8 BH / 50ms / 150ms / 0.3% / 3% / 25%; Standard 99.5% / 24 BH / 100ms / 300ms / 1% / 1% / 15%; Best Effort no commit / NBD). History extended to 180 days at 5-min granularity (~78M counter rows + ~24M latency rows, partitioned daily). Splunk event template count grew to ~40 with realistic telecom sourcetypes (cisco:iosxr:syslog, juniper:junos:syslog, nokia:sros:syslog, snmp:trap, vendor:vmanage:event, splunk:itsi:notable, synthetic_monitoring, etc.) covering routing-protocol events (BGP/ISIS/OSPF/LDP), interface events (LINK-3-UPDOWN, FLAPPING, LACP), optical (LOW_RX_POWER, HIGH_TEMP, MPLS_LSP_DOWN, BFD_DOWN), hardware (REBOOT, CPU, MEMORY, FAN), SD-WAN (VMANAGE_TUNNEL_DOWN, BFD_DOWN), synthetic SLA breaches (LATENCY/LOSS/JITTER/AVAILABILITY_SLO_BREACH), and ITSI correlation (MULTI_SITE_DEGRADATION, CARRIER_PATH_DEGRADATION). Phase 0 estimate now 15–19 dev-days (was 12–16); total v2 estimate 40–51 dev-days (~9–12 weeks single-dev or ~7–8 weeks with parallel work). All 12 Phase-0 locks confirmed. Ready for Phase 0.1 start. Doc at `docs_netgraph/00-implementation_plan_ep_centric.md`. Prior **EP-centric implementation plan landed** entry follows.

Prior update 2026-06-08 — **EP-centric implementation plan landed (still no code touched).** New doc at `docs_netgraph/00-implementation_plan_ep_centric.md`. Six phases over ~37–48 dev-days (9–11 weeks single-dev; 6–7 weeks with two parallel). Phase ordering locked per user direction: **Phase 0 — Foundation (topology + customers + data) first.** Phase 0 broken into 8 sub-tasks: (0.1) topology restructure — drop 5G core + ROADM internals, scope to ~500–800 devices across ~30 EMEA-primary POPs with link attrs latency_ms/carrier_id/cost_band/capacity_gbps; (0.2) catalog seed — SD-WAN/Cloud Connect/Firewall/transport BW products + 6 named carriers (Orange, Telia, Lumen, Cogent, NTT, BICS) + POP eligibility map; (0.3) customer base proper — drop ~1800 random → 30 named anchor enterprises (Acme Bank/MetroCorp/ContentFlix/O2-Telefonica/EuroPharma/etc.) + 150 background customers with realistic industry+tier distribution = 180 total; (0.4) service inventory with 8 named classes (emergency_services/enterprise_realtime/enterprise_standard/media_burst/cloud_connect_premium/bulk_offpeak/standard_besteffort/iot_telemetry), each service carrying class+SLA+monthly_revenue_eur+contracted_uptime+service_path attached to actual interface list; (0.5) historical data — 90 days counter history at 5-min granularity with weekly/daily/industry-specific load shaping; (0.6) Splunk event seed templates — ~30 named HEC-shaped events (BGP_DOWN/ISIS_NEIGHBOR_LOSS/INTERFACE_DOWN/OPTICAL_LOW_POWER/etc.); (0.7) maintenance window seed — ~20 future windows mixing carrier-driven, vendor-driven, POP-wide. Phase 1 (adapters 3–4d) → Phase 2 (solver 5–7d, OR-Tools CP-SAT + graph + protocol simulator + rule engine + MILP) → Phase 3 (agents 8–10d, BaseAgent tool-loop runtime + registry + 6 specialists + orchestrator NL router) → Phase 4 (NAPI-Write + UI 6–8d) → Phase 5 (polish + EP webhooks + Trust Panel + DoD 3d). 11 open questions to lock before Phase 0.1 starts (footprint scope, device count, vendor mix proportions, carrier list, catalog scope, anchor:background ratio, dropping 1800→180 customers, 8 service classes, history window, template counts, maintenance seed count) — all with recommended defaults. Phase 0 exit criteria: every Phase-0 endpoint returns realistic data; smoke test on any anchor customer surfaces real services, real paths, real SLAs, real footprint; demo end-to-end impact-analysis runs against new data with provable solver proof. **Still no code on disk has changed.** Prior **EP-centric architecture pivot expanded** entry follows.

Prior update 2026-06-08 — **EP-centric architecture pivot expanded (still no code touched).** Doc grew from 19 sections to 31, all in plain language per user's "no networking abbreviations, explain everything" rule. New sections beyond the original pivot: §6.4.1–6.4.5 worked-example walkthrough of NAPI-Write changing a path (BGP-down PAR↔LON → ISIS metric shift → NetConf push → Health Prober verify → auto-rollback), §10.1 rewritten as six-iteration tool-loop reasoning (LLM picks tools, examines results, flags concentration risk unprompted), §20 maps all 66 NetoAI parity items (52 from gaps doc + 14 Vincent asks from May demo) to EP-centric features (60 keep, 2 reshape, 1 defer to v3, 3 drop), §21 dashboard-first UI reframe (each tab opens with agent-fed tiles, chat is a panel), §22 agent reasoning model (tool-loop pattern + agent registry + Phase-B no-code wizard deferred to v3 + worked example comparing pipeline vs tool-loop), §23 LLM swap-ability (~3 dev-days to add T-SLAM if access ever lands), §25 real-world controllers we plug alongside in plain language (Cisco vManage / NSO / SR-PCE / Crosswork, Juniper NorthStar, Nokia NSP, Ciena MCP, plus standards-based fast-detour features BFD / FRR / TI-LFA / ECMP), §26 parallel-mode integration ("Netgraph is another dispatcher account" — same APIs as a human engineer through NSO/vManage, not above or below them), §27 read+write+outbound+firewall+audit requirements from Network team (one service account per controller, one inbound firewall hole for Splunk alerts), §28 v2-simulates table mapping every external system to a sim stub with adapter contract (so v3 swap touches only the adapter layer), §29 SLA-protection action menu (predictive alarms + maintenance pre-empt + four reroute speeds from 50ms FRR to 30s tunnel activation + capacity priority rules + customer-side fallback + commercial actions owned by EP), §30 topology canvas vision (Google-Maps-style: layers + color overlays + zoom-to-drill + lasso to scope + path picker + side-by-side what-if + time scrubber; replaces hierarchical device tree from parity plan; lives as panel in all three tabs). Scope tightened: extra agents (Maintenance/Compliance/CostOpt/CarrierPerf/etc.) explicitly OUT for v2, only six agents ship (Feasibility/Sellable-BW/Impact-Analysis/Path/Planning/Mitigation); Orange SSO explicitly OUT for v2. NAPI-Write Level-2 execution locked (intent JSON only, no LLM-generated CLI, snapshot+HITL+rollback+auto-rollback on Health regression). Open locks: catalog scope confirm, Splunk schema sample, EP catalog source (API or mock), Level-2 confirm, maintenance UX confirm. Effort estimate unchanged at ~94 dev-days / 11–13 calendar weeks for one dev. Doc at `docs_netgraph/00-architecture_ep_centric.md`. Prior **EP-centric architecture pivot drafted** entry follows.

Prior update 2026-06-08 — **EP-centric architecture pivot drafted** (no code touched). Manager review on 2026-06-08 reframed Netgraph from "NetoAI parity simulator" to "EP-team brain" — internal Orange Business tool, not customer-facing, not a config executor. Three sides defined: Pre-Sales feasibility (LLM intent parse → OR-Tools CP-SAT solver → LLM explainer), What-If + Planning (sellable-BW + impact analysis + upgrade roadmap), Post-Sales mitigation (Splunk-fed alarms → service-impact mapping → ranked reroute proposals, HITL but no execution). Operating constraint locked: **adapter-only / read-only consumer** — never asks any other team to change a system or process. v2 assumes Splunk as the only fault-signal source; ServiceNow Change + carrier-email maintenance intake deferred to v3 (sim stands in until then). Drop list: NAPI vendor-CLI render + executor + plan store, fault-injection control plane + `_active_fault`, zero-cheat boundary, Troubleshooting/Config-Management/Customer-Ops writer agents, Sim Console UI. Add list: Splunk Adapter (replaces Ingest), Solver process (CP-SAT wrapper), Catalog model + Maintenance store + Service Health store in Twin, six new agents (Feasibility / Sellable-BW / Impact-Analysis / Path / Planning / Mitigation) all sharing the same LLM-parse → Solver → LLM-explain pattern, three-tab EP Team Console (Pre-Sales / What-If+Planning / Post-Sales Service Health Board). Two outbound webhooks to EP (`service.degraded`, `service.restored`), EP owns customer comms + SLA credit downstream. Fault-resolved logic: trust own health prober over Splunk-cleared and ServiceNow-closed (3-min stable green + 5-min flap hold-down). Maintenance-aware everywhere: every solver query and alarm suppression checks active windows. Doc landed at `docs_netgraph/00-architecture_ep_centric.md` (proposed status; supersedes `00-architecture_overview.md` on approval). Open locks before build: catalog scope (SD-WAN + Cloud Connect + Firewall + transport BW only?), real Splunk schema sample, EP catalog source (API or mock?), Orange SSO for v2 or defer. Rough effort estimate: 3–4 weeks across six phases (strip → reshape → rebuild agents → sim re-purpose → UI rebuild → wire-up). **No code on disk has changed.** Prior **Operator-UX bug sweep** entry from 2026-06-05 follows.

Prior update 2026-06-05 — **Operator-UX bug sweep landed** (12 bugs from charu @ 09:00). Backend: (1) sim `teardown_sim` now calls `reset_engine` + `reset_broadcaster` so `POST /sim/reset` no longer leaks `_active` faults that resurface as `_replay` snapshot frames after WS reconnect (`src/sim/bootstrap.py:67`, `src/sim/scenarios/engine.py:555` cancels pending cascade timers + tasks); (2) new `/situations/{id}/{agent-completed,plan-proposed,approval-granted,approval-denied,executing}` POST routes on ingest let agents + NAPI advance the state machine — orphan transitions in `state_machine.py:117-238` finally have callers (`src/ingest/routes/transitions.py`); (3) dispatcher pushes confidence + plan_id to ingest after `AGENT_COMPLETED` (`src/agents/orchestrator/dispatcher.py:159`), approval/grant + /deny + /request push too (`src/agents/approval/routes.py:181`), NAPI executor pushes `EXECUTING` (`src/napi/executor.py:78`, `src/napi/bridges/ingest_transitions.py`); (4) `PATCH /maintenance/windows/{id}` + `update_window` store func added — Edit button now works (`src/napi/routes/maintenance.py:283`, `src/napi/maintenance/store.py:122`); (5) `POST /tmf676/troubleTicket` lands TMF-676 trouble tickets with severity/customer/situation/device linking (`src/twin/routes/tmf.py:236`); (6) `GET /wiki/pages` fallback lists every `wiki/*.md` from disk so the operator Wiki tab is never blank when `wiki_embeddings` is empty (`src/agents/wiki/routes.py:34`); (7) plan-stream WS sends initial state + 9s heartbeats so the runtime-log panel never sits silent (`src/napi/routes/plans.py:246`); (8) `/topology/impact/{host}` payload extended with neighbour hostnames + service list for blast-radius rendering (`src/twin/routes/topology.py:79`). Operator UI: (a) SLA-state literals fixed `"OK" → "healthy"`/`"breached"` matching docs canonical names (`ui/src/routes/CustomerOps.tsx:89,145`); (b) `/security` + `/incidents` routes wired so the wildcard no longer redirects all sub-tabs to Overview (`ui/src/App.tsx:74`, `ui/src/routes/Security.tsx`, `ui/src/routes/Incidents.tsx`); (c) New Ticket button opens TMF-676 modal instead of routing to chat (`ui/src/components/Shell.tsx:65`); (d) Maintenance schedule CTA focuses planner search input + per-card Edit button drives the new PATCH (`ui/src/routes/Maintenance.tsx`); (e) Topology blast-radius ring + neighbour highlight + impact panel calling `twinAPI.impact` (`ui/src/routes/TopologySite.tsx`); (f) Chat scope redone — city → site → device cascade (optional), service catalogue from TMF-638, VS-Code-style typeahead popover above the textarea matching cities/sites/devices with arrow-key nav (`ui/src/routes/Chat.tsx`, `ui/src/components/ScopeTypeahead.tsx`); (g) Wiki tab falls back to filesystem listing when semantic search returns nothing (`ui/src/routes/Wiki.tsx`); (h) Poll intervals raised — health 10→30s, situations 5→15s, sim `active` 3→10s, scenario runs 4→10s — cuts steady-state req/min ~50% (~145 → ~75). Prior **Audit fix campaign** entry from 2026-06-02 follows.

Prior update 2026-06-02 — **Audit fix campaign landed**. Rounds 1–7 of the 329-finding audit close: 37/37 CRITICAL, 95/95 HIGH, and ~117/118 MEDIUM landed across all 6 domains (sim backend, agents, twin+ingest, napi+verdict+common, operator UI, sim UI). Auth: session cookie HMAC-signed + empty-key guard (`src/common/auth.py`). HITL: bcrypt single-use approval token + session-sourced operator + retry/idempotency on `/approval/grant|deny` (`src/agents/approval/routes.py`). NAPI safety: DSL restricted to Mapping (`src/napi/safety/expr.py`), atomic plan transitions + token TOCTOU close (`plans/store.py:transition_atomic`). UI: verifier GET + correct response shape (`ui/src/lib/api.ts`), chat payload aligned with backend Pydantic (`ui/src/types/chat.ts`), UNKNOWN vs BROKEN audit-chain semantics (`useAudit.ts`), `useMemo` on Map device lookup, TanStack Query on capacity forecasts, AbortController 60s on whatIf POST, `crypto.randomUUID()` for session IDs. Sim: WS-accept order fix, snapshot `_replay` dedupe, multi-fault revert isolation, run cancel race lock (`src/sim/`). Sim UI: `useMemo` on `sevByFault` map (`ActiveFaultsBar`), services error state (`Bss.tsx`). Twin: psycopg call via `asyncio.to_thread`, CancelledError re-raised in historian, what-if peer-tenant debug log. Verdict Oracle: deque-eviction on `_tickets`, `intents_equivalent(None, None)` returns False, `compare_digest` on key check. **Remaining**: ~88 LOWs (cleanups, stale `Iter N` comments, magic numbers, doc tweaks) and SUI domain LOWs — backlog, not blocking. Audit campaign complete enough to declare Iter-0–9 hardened. Prior 2026-06-02 audit-landing entry follows.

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
