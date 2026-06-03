# Design Plan

UI/UX and visual design decisions for the two frontends.

---

## Two distinct UIs

Two separate React apps. Different audiences. Different ports. Different routes.

| App | Port | Audience | Purpose |
|---|---|---|---|
| **Operator Console** | 3030 | NOC operator | Observe, diagnose, approve. Never sees ground truth. |
| **Sim Console** | 3001 | Lab manager / demo runner | Inject faults, inspect raw sim state, drive scenarios. |

Process isolation is the same as for code: the Sim Console talks **only** to the simulator (port 8001). The Operator Console talks to ingest/twin/napi/agents (8002, 8003, 8004, 8105 — Agents shifted +100 per ADR-0016). This keeps the zero-cheat boundary intact — the operator app has no path to fault-injection endpoints, so an operator cannot accidentally peek at `/sim/faults/active`.

Both UIs share the visual language (colours, typography, icons) defined below, but ship as separate Vite builds under `ui/operator/` and `ui/sim/`.

---

## Design principles

1. **Operator-first** — every screen answers an operator's "what's happening and what do I do?" question
2. **Live by default** — data updates in real time without page reloads
3. **Drill-down is the primary interaction** — overview screens lead into detail views
4. **Audit visible at every level** — clicking through events shows the full chain
5. **HITL gates are unmissable** — actions awaiting approval are visually loud
6. **Mirrors NetoAI's ViNG console shape** — same conceptual layout

---

## Layout

```
┌────────────────────────────────────────────────────────────┐
│ Health strip   Sim ●  Ingest ●  Twin ●  NAPI ●  Agents ● UI│  ← always visible
├──────┬─────────────────────────────────────────────────────┤
│      │                                                       │
│ Side │              Main content area                         │
│ Nav  │              (active tab)                              │
│      │                                                       │
│  •Ops │                                                       │
│  •Map │                                                       │
│ •Agen │                                                       │
│ •Pred │                                                       │
│ •Diag │                                                       │
│  •W-I │                                                       │
│ •Audit│                                                       │
│ •CustO│                                                       │
│      │                                                       │
└──────┴──────────────────────────────────────────────────────┘
```

- **Health strip** — top of viewport, always visible. **Seven dots** (Sim, Ingest, Twin, NAPI, Agents, Verdict Oracle, UI). Green = healthy, yellow = degraded, red = down. Click a dot to open the Health detail.
- **Sidebar nav** — left side, collapsible. **Eight functional tabs + a Health route** (Operations, Map, Agents, Predictive, Diagnostics, What-If, Audit, Customer Ops, plus `/health`).
- **Main content** — right side, fills remaining viewport.

---

## Tab specifications

### 1. Operations tab

The default landing view. Live feed of all active Situations.

```
┌──────────────────────────────────────────────────────────┐
│  Active Situations                                        │
│  ┌──────────────────────────────────────────────────────┐│
│  │ Sev | Status     | Time | Headline       | Confid.   ││
│  │─────┼────────────┼──────┼────────────────┼───────────││
│  │ ●   │ PROMOTED   │ 0:23 │ interface_down │ HIGH      ││
│  │ ●   │ ENRICHING  │ 0:05 │ bgp_session    │ —         ││
│  │ ●   │ AWAITING   │ 0:47 │ thermal_warn   │ MEDIUM    ││
│  │ ●   │ APPROVED   │ 1:12 │ fiber_cut      │ HIGH      ││
│  │ ●   │ CLOSED     │ 4:08 │ cpu_spike      │ HIGH      ││
│  └──────────────────────────────────────────────────────┘│
│  Filters: severity, status, agent, vendor, layer          │
└──────────────────────────────────────────────────────────┘
```

- Real-time feed via WebSocket subscription
- Each row clickable → opens Diagnostics tab for that Situation
- Status badges: NEW, ENRICHING, PROMOTED, AWAITING_APPROVAL, APPROVED, EXECUTING, CLOSED, ESCALATED
- Severity dot colour: red (critical), orange (high), yellow (medium), blue (low)
- Confidence badge: green (HIGH), amber (MEDIUM), red (LOW), grey (in progress)
- Sortable columns. Default sort: severity desc, age asc.
- AWAITING_APPROVAL rows visually loud (pulsing border)

### 2. Map tab

Topology visualisation. Devices, links, services, customers.

- Force-directed graph rendering, but with geographic anchoring per site
- Sites positioned roughly by lat/long
- Devices grouped within site bubbles
- Links rendered as edges, colour-coded by health
- **Fault-state colouring** — any device or link with an active alarm renders in `--severity-*` colour (red for critical, orange for high, yellow for medium). Pulse ring on the affected node. State driven by `twin.state_changed` WebSocket events so the colour flips within ~1s of fault onset.
- **Traffic-rate edge animation** — edges show animated dashed flow (CSS `stroke-dashoffset` keyframe). Direction = dominant traffic vector; speed proportional to `utilisation_pct` from `/topology/links`. Pure visual cue — sim has no real packet forwarding ([01-simulation_logic.md §Modelling caveats](01-simulation_logic.md)), animation is driven by counter rates only. Edges in fault state stop animating and turn red.
- **Hover → blast-radius highlight** — on device or link hover (debounced 200ms), call `/twin/impact/{subject}` and:
  - Highlight downstream affected devices/links with `--severity-medium` outline
  - Dim everything outside the blast radius to 30% opacity
  - Float a compact NOC info card next to cursor (see below)
  - Clear highlight on mouseleave
- **Hover info card** — compact "at-a-glance" panel an NOC operator needs without committing to a click:
  ```
  ┌────────────────────────────────────┐
  │ FRA-P-01    Nokia SR-OS 23.10      │
  │ role: P-router · site: Frankfurt    │
  │ oper UP · adm UP · cpu 42% · 41°C   │
  │ ─────────────                        │
  │ Active alarms     2  ●●              │
  │ Services impacted 3                  │
  │ Customers         1,247 (42 SLA-gold)│
  │ Revenue/hr        €120k              │
  │ Alt paths         1 (FRA→MUC 80G)   │
  └────────────────────────────────────┘
  ```
- Click device → side panel with full device card (vendor, role, OS, neighbours, current alarms) plus historical metrics, recent CLI events, recent Situations
- Click link → side panel with link details (interfaces, capacity, current load, IGP metrics, recent flap history)
- Overlay toggles:
  - Weather heat map (per site)
  - Coverage class (urban/suburban/rural)
  - Active alarms (devices with active alarms highlighted)
  - Customer impact (devices serving SLA-gold customers highlighted)
  - Capacity (links coloured by utilisation)
  - **Traffic animation** (toggle on/off — operators on slower hardware can disable)
- Search bar finds device by hostname, IP, or service ID
- Zoom + pan
- "Cluster by site" toggle for visual decluttering

### 3. Agents tab

Live status of all six agents (plus the Wiki Maintainer utility agent).

```
┌──────────────────────────────────────────────────────────┐
│  Agents                                                    │
│  ┌──────────────────────────────────────────────────────┐│
│  │ Agent              | Status | Queue | Recent | Rate  ││
│  │────────────────────┼────────┼───────┼────────┼───────││
│  │ Troubleshooting    │ ●      │ 3     │ 12 ✓ 1✗│ 92%   ││
│  │ Alarm Prediction   │ ●      │ 0     │ 4 fired│ —     ││
│  │ Capacity Mgmt      │ ●      │ 0     │ 2 alerts│ —     ││
│  │ Config Mgmt        │ ●      │ 1     │ 8 drifts│ —     ││
│  │ Customer Ops       │ ●      │ 0     │ 5 notifs│ 100%  ││
│  │ Network Planning   │ ●      │ 0     │ idle    │ —     ││
│  │ Wiki Maintainer    │ ●      │ 0     │ 3 cases │ —     ││
│  └──────────────────────────────────────────────────────┘│
│                                                             │
│  Per-agent detail panel below — click agent row to expand  │
└──────────────────────────────────────────────────────────┘
```

- Per-agent detail shows: recent runs, success/failure rate, average latency, LLM token usage, last 10 invocations linked to Situations
- Manual trigger button per agent for testing (development only)

### 4. Predictive tab

Alarm Prediction and Capacity Forecast views.

- **Alarm Prediction panel**: list of predicted alarms with device, predicted alarm type, confidence, ETA, recommended pre-action
- **Capacity Forecast panel**: per-link utilisation trends with predicted breach date, recommended capacity expansion or traffic re-engineering
- Each prediction clickable → drilldown showing the slope/trend evidence behind it
- "Acknowledge" button per prediction logs operator awareness

### 5. Diagnostics tab

Per-Situation deep-dive. The most important tab for operator trust.

Structure (one Situation, scrollable):

```
[Situation header]
  sid_abc123 | interface_down on FRA-P-01 | PROMOTED | confidence HIGH

[Evidence chain]
  Step 1: prefetch from twin (topology + impact + site)
  Step 2: LLM call #1 — tool calls requested: get_device_logs
  Step 3: tool exec — get_device_logs returned transceiver_low_power
  Step 4: LLM call #2 — final diagnosis emitted
  ... full trace ...

[Diagnosis]
  Root cause device: FRA-P-01
  Root cause interface: HundredGigE 1/1/c1
  Fault category: Physical
  Confidence: HIGH

[Impact]
  Services affected: 3 (linked to /twin/service/...)
  Customers affected: 1247 (linked to /twin/customer/...)
  Revenue at risk: €120k/hr

[Past similar cases — from wiki]
  1. [[2026-03-12_lon-p-02_fiber-cut]] — resolved via traffic_failover, 47s reconverge
  2. [[2026-04-18_par-p-01_fiber-cut]] — resolved via traffic_failover, 52s reconverge
  → Pattern: fiber-cut-tier1-backbone (verified, 3 prior successes)

[Recommended plan]
  intent: traffic_failover
  rationale: alternate path FRA→MUC has 80Gbps free, ISIS metric bump moves traffic deterministically
  
[Generated commands — vendor real CLI]
  Device: FRA-P-01 (Nokia SR-OS)
    /configure router interface to-MUC isis level-2 metric 9000
    commit
  
[Safety check]
  ✓ alternate_paths >= 1
  ✓ target device oper_status UP
  ✓ blast radius < customer threshold
  ✓ command set grammatically valid
  ✓ intent verified

[Action]
  [ Approve and execute ]   [ Deny — escalate ]   [ Request rerun ]
```

This page is the audit trail in real time. Every step traceable.

### 6. What-If tab

Hypothetical scenario builder.

- **Structured mode**: dropdowns for device, action, time
  - "What if {FRA-P-01} {fails} {now}?"
  - Submit → deterministic simulation runs → impact report displayed
- **Conversational mode**: chat-style input
  - "What happens if both Frankfurt core routers fail in the next hour?"
  - LLM narrates the outcome based on deterministic simulation
- Results show:
  - Services degraded
  - Customers impacted
  - SLA breaches predicted
  - Alternate paths available
  - Revenue at risk
- "Save scenario" button stores in the Network Planning Agent's scenario library

### 7. Audit tab

Searchable, verifiable audit trail.

- Filterable table: by Situation, date range, event type, agent, operator
- Click event → full payload (LLM prompt, response, commands, results)
- **"Verify chain"** button at top runs hash-chain verification, reports first broken link if any
- Export CSV for offline analysis
- Per-Situation drilldown links from Operations tab

### 8. Customer Ops tab

Notifications sent, SLA breaches, credit calculations.

- **Notifications panel**: recent notifications with delivery status (sent/delivered/ack/failed)
- **SLA breach panel**: active breaches with impacted customers, breach magnitude, ETA to resolution
- **Credit calculations panel**: auto-issued credits with amount, customer, reason
- Filter by SLA tier (gold/silver/bronze)

---

## Sim Console (port 3001)

Separate React + Vite app. The "behind the curtain" UI. Used by whoever drives demos or lab scenarios, never by the operator under test.

### Layout

```
┌────────────────────────────────────────────────────────────┐
│ Sim health   uptime  devices loaded  emitters/s  active flts│  ← always visible
├──────┬──────────────────────────────────────────────────────┤
│      │                                                       │
│ Side │              Main content area                        │
│ Nav  │              (active tab)                             │
│      │                                                       │
│ •Topo│                                                       │
│ •Fault│                                                      │
│ •Tele │                                                       │
│ •BSS  │                                                       │
│ •Reset│                                                       │
│      │                                                       │
└──────┴──────────────────────────────────────────────────────┘
```

Visually distinct from the Operator Console (different accent colour — see below) so demo screenshots/recordings cannot be confused.

### 1. Topology tab

Full topology graph of the simulator's view — the **ground truth** version, before ingest/twin transformations.

- Same force-directed + geo-anchored rendering as the operator Map, reused as a shared component (`components/canvas/`)
- Node colour reflects raw sim `oper_status`, not twin-derived state
- Active faults highlighted on the affected devices and links (pulsing red ring + label badge)
- Click device → side panel with raw sim state: vendor, OS, role, interfaces, current counters, list of any active fault entries
- Click link → side panel with link state: endpoints, capacity, current load, fault entry if any
- **Right-click on any device or link** → context menu: `Inject fault here ▸` with the applicable subset of the ~50-entry catalogue (filtered by `applicability` rules) as immediate sub-items. One click injects with sensible defaults. This is the primary "pick a target on the graph and break it" path.
- "Inject fault here" quick-action button in the side panel — opens the Fault Injection drawer pre-filled with the selected target (long-form path; right-click is the fast path)
- Hover any node → tooltip with hostname, vendor, oper_status, active fault count
- Search bar finds device by hostname, IP, site
- Overlay toggles:
  - Active faults only
  - Vendor (colour by vendor)
  - Site bubbles
  - Counters (mean drift level per device, useful to confirm baseline traffic)

### 2. Fault Injection tab

The primary action surface.

```
┌──────────────────────────────────────────────────────────┐
│  Inject Fault                                              │
│  ┌────────────────────────────────────────────────────┐  │
│  │ Fault type   [ fiber_cut         ▾ ]               │  │
│  │ Target host  [ FRA-P-01          ▾ ]   (or pick on │  │
│  │ Target intf  [ HundredGigE 1/1/c1▾ ]    topology)  │  │
│  │ Duration     [ ○ until cleared  ● 5 min ]          │  │
│  │ Severity     [ as defined in catalogue ]           │  │
│  │ Notes        [ optional free text — recorded ]     │  │
│  │                                                     │  │
│  │              [ Preview ]      [ Inject ]            │  │
│  └────────────────────────────────────────────────────┘  │
│                                                             │
│  Active faults                                              │
│  ┌────────────────────────────────────────────────────┐  │
│  │ Fault | Target | Started | Duration | Clear        │  │
│  │───────┼────────┼─────────┼──────────┼──────────────│  │
│  │ fiber │ FRA-P… │ 0:23    │ ∞        │ [ Clear ]   │  │
│  │ bgp   │ LON-B… │ 0:05    │ 4:55     │ [ Clear ]   │  │
│  └────────────────────────────────────────────────────┘  │
└──────────────────────────────────────────────────────────┘
```

- Fault type dropdown populated from `/sim/faults/catalogue` (~50 entries from `02-fault_catalogue_seed.md`)
- Target host dropdown filtered to devices compatible with the selected fault (per catalogue applicability rules)
- Target interface dropdown filtered to interfaces on the chosen device that the fault applies to
- "Preview" shows the syslog/SNMP/gNMI events that will be emitted, with timing, without injecting — useful for demos
- "Inject" calls `POST /sim/faults/inject` and surfaces success/failure toast
- Active faults table refreshes via WebSocket from sim
- Per-row "Clear" calls `POST /sim/faults/clear`
- Bulk "Scenario" button (top-right) opens a saved scenario picker sourced from `GET /sim/scenarios`. Scenarios are non-hardcoded YAML files under `data/scenarios/` that chain multiple injections with offsets via target **selectors** (device / site / region / role), never literal hostnames. Full catalogue + selector vocabulary in [02-scenarios_catalogue.md](02-scenarios_catalogue.md).

### 3. Telemetry tab

Live tail of what the sim is emitting, before ingest sees it.

- Three sub-panes (tabs within tab): Syslog, SNMP traps, gNMI updates
- Each pane is a virtualised live tail — newest at top, autoscroll toggle
- Filterable by device, severity, fault id
- "Pause stream" button freezes for inspection
- Each row click → raw payload in side drawer (the wire format, exactly as a real collector would see it)

### 4. BSS tab

Customers, services, tickets as the sim holds them. The ground-truth BSS view that twin/agents query through TMF endpoints.

- Customers list (TMF-629), with service count + SLA tier
- Services list (TMF-638), grouped by customer
- Tickets list (TMF-676), live updated as Customer Ops Agent creates them
- Click any row → full record in side drawer
- Read-only here — these are managed by the sim's BSS module

### 5. Reset tab

Demo and lab housekeeping.

- **Clear all active faults** — `POST /sim/faults/clear` for each, fast restart between demos
- **Reset sim state** — `POST /sim/reset`, returns devices to baseline (faults cleared, counters reset, oper_status restored)
- **Regenerate topology** — re-runs the topology builder with a new or pinned seed (calls scripts/regenerate_topology.py via a sim endpoint); confirms via modal because it invalidates the twin
- **Replay scenario** — pick a past scenario from the library and run it again
- Each destructive action requires a confirmation modal and is logged to the audit chain (yes, the sim console's actions are auditable too — they are the source of every Situation)

### Visual differentiation from Operator Console

Same dark theme, same typography, but accent colour is **`--accent-sim: #cc6600` (amber)** instead of `--accent: #0066cc` (telecom blue). Page background carries a thin diagonal "SIM" watermark at 4% opacity in the corner. This makes screen recordings unambiguous: if you see amber chrome, you are looking at the lab side, not the operator side.

### Access control (out of scope for v1, noted)

In v1, both UIs are wide open on localhost. Future: the Sim Console should be gated behind a separate auth role from the Operator Console so an operator-under-test cannot navigate to it.

---

## Visual language

### Colours

| Token | Use |
|---|---|
| `--severity-critical` | Red |
| `--severity-high` | Orange |
| `--severity-medium` | Yellow |
| `--severity-low` | Blue |
| `--status-promoted` | Amber |
| `--status-awaiting` | Pulsing amber (loud) |
| `--status-closed-ok` | Green |
| `--status-escalated` | Red |
| `--confidence-high` | Green |
| `--confidence-medium` | Amber |
| `--confidence-low` | Red |
| `--bg-primary` | Dark navy (#0f1419) |
| `--bg-card` | Slightly lighter navy (#1a1f2e) |
| `--text-primary` | Off-white (#e8eef5) |
| `--text-muted` | Grey (#8a93a3) |
| `--accent` | Telecom blue (#0066cc) |

Dark theme by default (NOCs run dark). Light mode available but not primary.

### Typography

- **System font stack** — no web font loading
- Body: `-apple-system, BlinkMacSystemFont, Segoe UI, ...`
- Monospace: `'JetBrains Mono', 'Cascadia Code', monospace` for CLI commands, logs, audit hashes

### Iconography

- Use `lucide-react` (consistent, dark-theme friendly, MIT licensed)
- One icon set throughout — no mixing

---

## Interaction patterns

### Live updates

- WebSocket subscription per tab when active
- Optimistic UI for operator actions (approve/deny shows immediate feedback before backend confirms)
- Reconnection logic: exponential backoff with visual indicator if WebSocket drops

### HITL approval

- Banner across top of viewport when any Situation awaits approval
- Banner shows count: "3 actions awaiting your approval"
- Click banner → jumps to Operations tab filtered to AWAITING_APPROVAL
- Approval requires: reason text (≥ 20 chars) + confirm button — minimum length per [05-approval_flow.md](05-approval_flow.md) and [05-safety_constraints.md](05-safety_constraints.md)
- Denial routes Situation to ESCALATED with operator-provided reason

### Empty states

- Every tab shows useful content when no data:
  - Operations: "No active situations. Sim is healthy."
  - Predictive: "No predicted alarms in next 24h."
  - Map: live topology always rendered
  - Audit: "0 events in selected range."

### Error states

- Per-process errors surface in Health strip first
- Per-Situation errors visible in Diagnostics drilldown
- Network errors show retry banner with manual retry button
- No silent failures — every error visible somewhere

---

## Accessibility

- Keyboard navigation across all tabs (`Tab`/`Shift+Tab`)
- Focus indicators visible (high-contrast outline)
- ARIA labels on all interactive elements
- Severity not encoded by colour alone — also by icon and text label
- Minimum 4.5:1 contrast ratio for body text, 3:1 for large text

---

## Performance budgets

- First paint < 1 second on local dev machine
- Tab switch < 200ms
- WebSocket message processed < 50ms
- Map renders 3000 devices clustered without dropping below 30 FPS
- Audit table scrolling 10k rows without lag (virtualised list)

---

## Out of scope for v1

- Multi-language support (English only)
- Mobile responsive (desktop only — operators have multi-monitor setups)
- Print-friendly views
- Dark/light theme toggle (dark only initially)
- Customisable dashboards (fixed layout)
- User profiles with personal preferences

---

## Future enhancements (post-v1)

- Mobile companion app for approval-on-the-go
- Customisable widget grid
- Dashboard sharing via URL
- Annotation/markup on the topology map
- Voice command for common queries (NetoAI does this)

---

## Chat pane (Iter 13)

Per ADR-0022 (*Hybrid chat-pane — not chat-first rewrite*, 2026-06-01)
and `00-iteration_status.md` § Iter 13. The chat surface is a
**persistent right-side drawer on every operator tab**, not a homepage.
The eight-tab layout above stays as the primary navigation.

This section is the implementation spec — ADR-0022 carries the decision
+ trade-offs, this section carries the shape.

### Component tree

```
<ChatPane>                              ← anchored at App.tsx root; right drawer
├── <ChatPaneHeader>
│   ├── <ConversationTabs>              ← per-conversation tabs across pane top
│   ├── <TrustPanelTrigger>             ← opens ADR-0021 slide-out drawer
│   └── <CollapseToggle>                ← collapses pane to a vertical rail
├── <ScopeChips>                        ← devices/services/customer currently in scope
│   ├── <Chip data-source="auto">       ← from tab context (greyed if no manual edit)
│   ├── <Chip data-source="manual">     ← operator-added (full opacity)
│   └── <BrowseDevicesButton>           ← opens DeviceTree popover
├── <ConversationList>                  ← scrollable message stream
│   ├── <PromptTiles>                   ← visible when ConversationList is empty
│   ├── <UserBubble>
│   └── <AgentBubble>                   ← MarkdownBubble renderer (see § rules below)
│       └── <ResponseFooter>            ← thumbs / share / copy / "explain reasoning"
└── <ChatInput>
    ├── <ModelPicker>                   ← TSLAM-equivalent reasoning-mode dropdown (Iter 12 D8)
    ├── <Textarea>                      ← prompt entry, submit on Cmd/Ctrl+Enter
    └── <SendButton>
```

Anchor: `ui/operator/src/components/chat/ChatPane.tsx`. Subcomponents
live under `ui/operator/src/components/chat/`. State is global per
`00-iteration_status.md` § Iter 13 — Zustand store `useChatStore`
holds open/closed state, active conversation id, scope chips,
conversation history pointer.

Pane width — default 420 px; resizable via drag handle on the left
edge, persisted in localStorage; collapsed state shows a 32 px vertical
rail with just the trigger icon. On viewports below 1280 px wide the
pane defaults to collapsed; the operator must explicitly expand.

### Per-tab scope auto-population rules

Source of truth: `00-iteration_status.md` § Iter 13 tab context mapping.
Reproduced here with the UI-side trigger:

| Tab | Auto-scope source | UI trigger |
|---|---|---|
| Operations | Clicked Situation row → carries device, customer, site | Row click |
| Map | Clicked node OR box-selected node set | Click / drag-select on canvas |
| Agents | Selected agent run → carries situation id + devices | Row click |
| Predictive | Selected forecast row → carries device + counter | Row click |
| Diagnostics | Drill-down situation + every device in its evidence chain | Tab open from Operations row |
| What-If | Scenario subjects (devices + services touched) | Form submit |
| Audit | Selected audit-chain row → carries situation id + devices | Row click |
| Customer Ops | Selected customer → carries customer + services + carrying devices | Customer row click |
| Upgrade Roadmap (E10) | Clicked link → carries the two endpoint devices | Row click |
| Health | No auto-scope; pane shows neutral prompt tiles | n/a |

**Manual lock semantics.** When the operator adds, removes, or edits a
chip manually, the chip's `data-source` flips from `"auto"` to
`"manual"` and the auto-refresh on tab switch suspends *for that chip*.
A "Reset to tab context" button in the chip row clears manual locks
and re-populates from the current tab. Mixed lock state is allowed —
e.g. operator pins `customer:O2-Telefonica` (manual) while
`device:edge-par` continues to auto-refresh from Map.

**Conversation-vs-scope binding.** A new conversation starts with the
current scope as its locked scope. Switching tabs after starting a
conversation does NOT update that conversation's scope — only new
conversations pick up the new tab context. The active conversation's
scope chips render at full opacity with a lock icon; the pane shows a
"Start new chat in this tab's context" affordance when the active tab's
auto-scope diverges from the conversation's locked scope.

### Streaming WS protocol

Token-by-token rendering via the existing WS hub
(`src/twin/ws_hub.py` per Iter 4). The chat pane reuses the hub rather
than spinning up a parallel transport.

**Connection.** Single persistent WS connection per browser tab to
`wss://<operator-host>/agents/ws?conversation_id=<id>`. Anchored at
`useChatStore` mount; reconnects with exponential backoff (250 ms →
4 s cap) on transport error.

**Frame schema** — JSON per frame, one of:

```jsonc
// Server → client: opens a streaming agent response
{ "type": "response_start",
  "conversation_id": "...", "message_id": "...",
  "agent": "planning", "reasoning_mode": "explainable" }

// Server → client: token append
{ "type": "token",
  "message_id": "...", "delta": "...some markdown..." }

// Server → client: structured section ready (e.g. table block done)
{ "type": "section_done",
  "message_id": "...", "section": "per_path_drilldown" }

// Server → client: response complete
{ "type": "response_end",
  "message_id": "...", "tokens_used": 12834, "duration_ms": 28411 }

// Server → client: tool call started/ended (rendered as "Analyzing…" affordance)
{ "type": "tool_call",
  "message_id": "...", "tool": "twin.alternate_paths", "phase": "start"|"end" }

// Client → server: submit
{ "type": "user_message",
  "conversation_id": "...", "prompt": "...", "scope_devices": [...],
  "reasoning_mode": "concise"|"explainable" }

// Server → client: per-turn CSAT ack
{ "type": "csat_ack",
  "message_id": "...", "feedback": "up"|"down"|"copy"|"share" }
```

**Backpressure.** Client buffers tokens in a 4 ms requestAnimationFrame
flush window so the renderer doesn't reflow per token. If the token
rate exceeds 200/s the pane shows the "Analyzing…" indicator without
streaming text — the response renders as a single drop once
`response_end` arrives.

**Failure modes.** If `response_end` doesn't arrive within
`agent_response_seconds_p95 + 60 s` (per Iter 14 G4 SLO), the message
bubble shows a timeout banner with a "Retry" affordance that re-submits
the same `user_message` frame.

### State persistence

Per-conversation, per-scope, via the **`ConversationSession`** Postgres
table introduced in Iter 12 D4
(`00-iteration_status.md` § Iter 12 — *D4 `ConversationSession`
(Postgres-backed, keyed by `(user, scope_devices)`)*).

Table shape (mirrors the Iter 12 migration `010_conversation_sessions.py`):

```sql
CREATE TABLE conversation_session (
  conversation_id   UUID PRIMARY KEY,
  user_id           TEXT NOT NULL,
  scope_devices     TEXT[] NOT NULL,         -- hostnames
  scope_customers   TEXT[] NOT NULL DEFAULT '{}',
  scope_services    TEXT[] NOT NULL DEFAULT '{}',
  origin_tab        TEXT NOT NULL,           -- 'operations' | 'map' | ...
  created_at        TIMESTAMPTZ NOT NULL,
  last_activity_at  TIMESTAMPTZ NOT NULL,
  state             TEXT NOT NULL,           -- 'active' | 'archived'
  reasoning_mode    TEXT NOT NULL            -- 'concise' | 'explainable'
);

CREATE TABLE conversation_message (
  message_id        UUID PRIMARY KEY,
  conversation_id   UUID REFERENCES conversation_session(conversation_id),
  role              TEXT NOT NULL,           -- 'user' | 'agent' | 'system'
  body_md           TEXT NOT NULL,           -- rendered Markdown for agent; prompt for user
  tool_calls_jsonb  JSONB,                   -- agent-only; tool-call trace
  created_at        TIMESTAMPTZ NOT NULL,
  feedback          TEXT                     -- 'up' | 'down' | NULL
);

CREATE INDEX cs_user_lastactive ON conversation_session(user_id, last_activity_at DESC);
CREATE INDEX cm_conversation ON conversation_message(conversation_id, created_at);
```

**Persistence rules**:

- Conversation row written on first `user_message` frame (lazy create)
- Every agent token-stream materialises into one `conversation_message`
  row at `response_end`; intermediate tokens are NOT persisted (they
  re-derivable from the final body)
- Scope chips serialise as `scope_devices` / `scope_customers` /
  `scope_services` — manual-locked chips are persisted verbatim;
  auto chips are NOT persisted (they re-derive from `origin_tab` on
  pane reopen)
- Feedback (thumbs up/down) writes to `conversation_message.feedback`
  and emits an `agent_csat` event for Iter 14 F5 dashboard
- Archival: conversations marked `state = 'archived'` after 30 days of
  inactivity (cron job); operator can manually archive from
  `<ConversationTabs>` context menu

**Cross-tab continuity.** When the operator switches tabs, the open
conversation stays open in the pane; new chip auto-population from
the new tab applies only to *new* conversations (per § *Conversation-
vs-scope binding* above).

### Markdown rendering rules

Per Iter 12 D7 NetoAI-shape template + Iter 13 E6 renderer.

**Renderer**: `<MarkdownBubble>` component at
`ui/operator/src/components/chat/MarkdownBubble.tsx`. Built on
`react-markdown` + `remark-gfm` (for tables) + `rehype-sanitize`
(strict allowlist).

**Allowed Markdown constructs**:

| Construct | Rendering | Notes |
|---|---|---|
| Headings `h1`-`h4` | Bold weight, size-graded; `h1` = section divider | `h5` / `h6` stripped — keep section depth shallow |
| Paragraphs | Body text, 1.5 line-height | Soft-wrap at pane width |
| Bold / italic | Standard | |
| Inline code `` ` `` | Mono font, subtle bg | Used for hostnames, interface ids |
| Code blocks ` ``` ` | Mono font, dark bg, syntax-highlighted via `prismjs` | Languages whitelisted: `python`, `cypher`, `bash`, `text`, `json`, `yaml`, vendor CLI flavours (`cisco`, `nokia`, `juniper`) |
| Tables (GFM) | Striped rows, right-align numeric cols | The defining NetoAI shape — used for "Top 5 Paths Summary", "Customer Impact", "Under 10% Degradation" |
| Lists (ordered + unordered) | Standard | Used for "Step 1 / Step 2 / Step 3" reasoning chains |
| Blockquotes | Left rail accent | Used for quoted vendor doc / RFC excerpts |
| Links | Underline + accent colour | `target=_blank` + `rel=noopener` |
| Images | **Not allowed** in chat | LLM responses with image refs fail validation |
| Raw HTML | **Stripped** by `rehype-sanitize` | |

**Collapsible sections** — custom directive
`:::collapsible[Section title]` ... `:::` parsed by a `remark` plugin.
Rendered as a `<details>`/`<summary>` pair, default open for the *first*
section in the response, default collapsed for the rest. Mandatory
collapsible sections per the D7 template (Iter 12):

- *Reasoning steps* — agent's chain-of-thought walk; collapsed by
  default so the operator sees verdict + tables first
- *Tool calls* — list of twin/napi tool invocations with params + return
  shape; collapsed by default; expand reveals the trace
- *Per-path drill-down* — one collapsible per candidate path,
  containing the path's hop list + key findings + recommendation

**Final Verdict styling** — the response's last `h2`-level section
titled `Final Verdict` (or `Final Recommendations`) renders with:

- Accent border-left in `--severity-info` (or `--severity-warn` if
  the verdict contains "avoid" / "recommend against")
- Larger body type (1.125× base)
- Sticky-bottom positioning inside the bubble so it stays visible
  during scroll within long responses
- Copy-link affordance — operator can grab a direct link to the
  verdict block, useful for pasting into a ticket

**Schema gate** — the Iter 12 D7 validator
(`src/agents/llm/markdown_validator.py`) rejects agent responses
that lack a Final Verdict block or any per-path block when the
response shape implies path-set output (per the response's
`agent` field in the `response_start` frame). The chat pane never
sees an un-gated response — validation failures fall back to a plain
"Agent response failed validation; see Diagnostics tab for details"
banner with a retry affordance.

**Performance** — render budget per bubble: < 100 ms for first paint
of a 50 KB Markdown payload (median NetoAI demo response is ~12 KB).
Long responses virtualise per-section via `react-window` so scroll
stays at 60 FPS.

### Out of scope for Iter 13

- Voice input (logged under § *Future enhancements*)
- Cross-user conversation sharing (Iter 14+ if at all)
- Conversation export to PDF / Markdown file (operator can copy-paste
  from the bubble; explicit export is post-v1)
- @-mentions of other operators (single-user assumption per NF2
  in `00-project_requirements.md`)

