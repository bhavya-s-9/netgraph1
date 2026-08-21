# Netgraph — Senior Engineer + Architect uplift

Companion to `00-architecture_ep_centric.md`. Four upgrades that push Netgraph from ~70% Senior Engineer / ~60% Architect toward full parity with what those two roles do daily.

Written 2026-08-10 in response to the question *"is Netgraph acting as a senior network engineer and architect?"* — gap analysis produced four concrete upgrades. This doc is the plan to land them.

---

## Role gap being closed

| Role | What they do | Gaps in Netgraph today |
|---|---|---|
| Senior Network Engineer | Watches alarms, root-causes live faults, proposes reroutes, opens tickets. Answers "why is X slow now?" | (a) no cascade narration — alarm → tunnel → fiber, (b) no history recall — "seen 3× this month", (c) no live topology alongside answers |
| Network Architect | Designs new services, sizes capacity, picks vendors, evaluates design tradeoffs. Answers "can we sell this?" and "which design is best?" | (a) Compare returns raw deltas, not design alternatives with cost/SLA/risk columns, (b) no live topology alongside answers |

Both roles share pain point: **no visual context alongside chat answers**. That's Upgrade 4, does double duty.

---

## Upgrade 1 — Cascade explainer (Senior Engineer)

**Goal:** Every mitigation / impact answer opens with a layer-by-layer chain:

> *"Splunk alarm `BGP_FLAP` on R7 → because MPLS tunnel T-42 dropped → because fiber L12 cut at 14:03 → 3 Gold-class customers affected."*

**Files:**
- `src/agents/mitigation/agent.py` — extend `SYSTEM_PROMPT` with a "Cascade section" instruction.
- `src/agents/impact/agent.py` — same prompt addition (same win for impact answers).
- New `src/agents/mitigation/cascade.py` — helper that walks `alarm → link → tunnel → service` given Twin lookups.
- New tool in `src/agents/_base/common_tools.py`: `twin_cascade_walk_tool(alarm_id | link_id)` returning ordered chain as JSON.
- Twin method `cascade_walk(anchor)` — traverses already-modeled refs (alarm.link_id → link.tunnel_ids → tunnel.service_ids). No new data.

**Prompt change:** *"Before proposing reroute, call `twin.cascade_walk` and lead your Markdown with a `## Why` section rendering the chain, each hop cited to a tool result."*

**Acceptance test:**
- Ask *"BGP flap on R7, why?"*
- Answer starts with a 3–4 arrow chain.
- Every hop is a real ID (not synthesized).
- Response validator confirms every ID appears in some tool result.

**Effort:** 4 hours. No UI change. Orchestrator restart required (new tool + prompt).

**Risk:** Low. Twin already holds the refs.

---

## Upgrade 2 — Event-history tool (Senior Engineer)

**Goal:** Agents can answer "is this a repeat offender?" with concrete counts and timestamps.

**Files:**
- `src/sim/telemetry/emitter.py` — persist ring to `data/history/events.jsonl` (append-only, daily rotate). Ring stays in-memory for hot path; JSONL is the cold store.
- New `src/sim/telemetry/history.py` — reader with filter (`link_id | service_id | alarm_type`, `since=30d`) + count.
- New tool in `common_tools.py`: `twin_event_history_search_tool`.
- Register on Mitigation, Impact, Generalist agents.

**Prompt addition (mitigation + impact):** *"When answering about a link or service, call `twin.event_history_search` to add historical context ('seen 3× in last 30d, last at …')."*

**Acceptance test:**
- Ask *"is L12 a repeat offender?"*
- Answer cites concrete count + last 3 occurrence timestamps.
- Numbers appear verbatim in the tool result (validator passes).

**Effort:** 5 hours. Sim restart required (new persistence). Orchestrator restart required (new tool).

**Storage decision:** JSONL is fine for v1 (10k events/day ≈ <1 MB/day). If we later need cross-field queries, move to the existing SQLite. Deferred until it hurts.

**Risk:** Low. Additive to sim; existing ring unchanged.

---

## Upgrade 3 — Design-alternatives framing on Compare (Architect)

**Goal:** When Compare agent runs a **scenario** axis ("3 upgrade proposals for FRA POP"), emit a **decision matrix** instead of a raw delta table:

| Option | Cost (€/mo) | SLA achievable | Failure survival | Risk | Verdict |
|---|---|---|---|---|---|
| A: +40G to Marseille | 12k | 99.99 | Single-carrier | Medium | Recommended |
| B: dual 20G Nice + Milan | 18k | 99.995 | Dual-carrier | Low | If budget allows |
| C: SR-MPLS overlay | 8k | 99.9 | Shared fate | High | Not recommended |

**Files:**
- `src/agents/compare/agent.py` — extend `SYSTEM_PROMPT` with a new section: *"When axis is `scenario` or `design_option`, emit a Decision Matrix with columns Cost / SLA / Failure survival / Risk / Verdict. Otherwise use the existing delta table."*
- New helper `src/agents/compare/decision_matrix.py` — renders the Markdown table from N `solver.feasibility` + `solver.sellable_bw` tool results.
- Light heuristic in prompt to classify axis (corridor / customer / class / scenario). Compare already extracts N items — this just chooses the presentation.

**Acceptance test:**
- Ask *"Compare 3 upgrade proposals for FRA POP"* → 5-column decision matrix with verdict row.
- Ask *"Compare PAR→FRA vs PAR→LON for 20G best_effort"* → existing delta table (unchanged behavior).

**Effort:** 3 hours. Pure prompt + one helper. Orchestrator restart required.

**Risk:** Low. Presentation-only change; tool calls unchanged.

---

## Upgrade 4 — Topology-alongside-chat panel (Both roles)

**Goal:** Split ChatPage: chat left (60%), live topology right (40%). Nodes and links referenced in the current chat turn highlight on the map. Toggle to collapse.

Already flagged pending in memory `project_agentic_platform_landing.md`.

**Files:**
- `ui/src/routes/ChatPage.tsx` — 2-column CSS grid + toggle button top-right.
- New `ui/src/components/topology/ChatTopologyPanel.tsx` — reuses the existing 2D map from `ui/src/routes/Topology.tsx`, accepts `highlightNodes` + `highlightLinks` props. No globe in the side panel (globe is only on the topology home).
- `ui/src/components/chat/ChatPanel.tsx` — on new assistant turn, call `onMentions(mentions)` to lift highlights up to ChatPage.
- Server-side envelope change: `src/agents/_base/agent.py` — post-process each turn's tool results to collect all `link_id` / `node_id` / `service_id` values into a `mentions: { node_ids, link_ids, service_ids }` field on the response.

**Behavior:**
- Default open on viewport ≥ 1400 px, closed below.
- Toggle button: `[◧ Show map] / [Hide map]`.
- Highlights are per-turn (last assistant turn). Clicking an earlier chat turn re-highlights that turn's mentions.
- Fault chain from Upgrade 1 renders the whole chain highlighted (fiber red, tunnels amber, services amber).

**Acceptance test:**
- Ask *"what breaks if PAR-LIS fiber cuts?"* → PAR-LIS link turns red on right-panel map, downstream affected services' nodes turn amber.
- Toggle collapses to full-width chat.
- Below 1400 px, panel is closed by default; toggle still works.

**Effort:** ~1.5 days. Real UI work — expect fiddliness on responsive breakpoints and on reusing the map component without triggering a full re-fetch of the POP list per turn.

**Risk:** Medium. Two moving pieces (server envelope + UI). If the map component isn't easily reusable outside its current route, factor out its rendering into a shared component first (adds ~0.5 d).

---

## Suggested landing order

| # | Upgrade | Effort | Restart needed | PR |
|---|---|---|---|---|
| 1 | Cascade explainer | 4 h | Orchestrator | PR-A |
| 3 | Decision matrix | 3 h | Orchestrator | PR-A |
| 2 | Event history | 5 h | Sim + Orchestrator | PR-B |
| 4 | Topology-alongside-chat | ~1.5 d | Orchestrator | PR-C |

**Total: ~3 focused dev-days.**

- **PR-A (1 + 3):** Same-day landing. Both are prompt + small helper + one new tool. Ship together — one restart, one iteration cycle.
- **PR-B (2):** Next. Sim change is isolated; validate persistence separately before wiring agents.
- **PR-C (4):** Last. Biggest surface area, needs PR-A landed first so the highlighted cascade from Upgrade 1 has something to draw against.

---

## Out of scope for this plan (deferred)

- Multi-year capacity forecasting (architect gap #1). Needs growth model + traffic curves — 1–2 weeks on its own.
- Vendor / technology recommendation agent (architect gap #3). Needs richer vendor doc structure than current RAG chunks.
- Standards/compliance justifications woven into design (architect gap #4). Depends on richer RFC metadata.
- Change-window awareness (engineer gap #4). Blocked on v3 ServiceNow Change + carrier-email intake per EP-centric pivot.

These are worth doing but each is its own project. This plan lands the four fastest, highest-leverage wins.

---

## Iteration status update

Per user standing rule, `00-iteration_status.md` gets updated on landing of each PR:
- PR-A lands → add "Senior-role uplift PR-A: cascade + decision matrix" line.
- PR-B lands → add event history line.
- PR-C lands → add topology-alongside-chat line + close the "pending" note in the 2026-08-06 landing memory.
