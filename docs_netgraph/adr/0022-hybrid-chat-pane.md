# ADR-0022 — Hybrid chat-pane (not chat-first rewrite)

**Status**: Accepted
**Date**: 2026-06-01

---

## Context

`netoai_parity_plan.md` § Iter 13 originally proposed a **chat-first
homepage rewrite** mirroring the NetoAI demo's primary surface:

> *"E1 — chat-first home; demote 8-tab nav to side-nav. `ui/src/routes/
> Chat.tsx` (new) + `ui/src/App.tsx`"*

That proposal was anchored on the demo's central UX pattern — operator
lands on a blank chat with prompt tiles, drag-drops devices from a
left-hand hierarchical tree, scopes a conversation, and watches the
LLM emit a long Markdown response. See
`docs_netgraph/New folder/Screenshot 2026-05-28 215558.png` for the
empty-chat greeting and
`docs_netgraph/New folder/Screenshot 2026-05-30 152319.png` for the
long-form response.

Two observations from the OBS demo recording reshaped the decision:

1. **NetoAI's chat-first surface is optimised for a sales demo**, not
   for a NOC operator's day. Vincent's Q9
   (`netoai_analysis.md:139`) — *"It's impressive but you have to
   prompt very specifically and the response is very long. Can we ask
   a global status of the network — which links need upgrade, on which
   ports, why, by how much — at a high level?"* — is a polite way of
   saying *"the chat-first homepage is a demo prop, not how I work."*
   Real NOC operators want a **situations feed as homepage**: the
   active-incident list per `08-design_plan.md` § 1 *Operations tab*
   already exists and is the right landing surface
2. **Modern productivity software has converged on a different
   pattern**: AI is a **context-aware pane** alongside the primary
   work surface, not the primary surface itself. Examples currently
   shipping at scale:
   - Cursor — file editor is primary, AI chat is a right pane scoped
     to the open file + selection
   - GitHub Copilot Chat — code editor is primary, chat is a side
     panel scoped to repo + current diff
   - Linear AI — issues feed is primary, AI is a sidekick scoped to
     the open issue

   Each preserves the user's existing workflow and *adds* AI as
   per-context assistance. The full rewrite path would have ripped out
   the Iter 8 per-tab work and replaced it with a single chat
   workspace — a regression for the NOC operator persona and a
   throwaway of ~3 weeks of UI work already scoped.

A third constraint is sunk-cost-honest: the Operator Console scaffold
(`ui/operator/`) ships eight tabs with per-tab content plans
(`08-design_plan.md` § 1-8). Iter 8 per-tab content is currently
assigned to side chat B per `00-iteration_status.md` § Parallel chat
ledger. Discarding it for a chat-first rewrite would cost ~10-15
dev-days of work that has either landed or is in flight.

## Decision

**The chat surface lives as a persistent right-side pane on every
operator tab.** Not a homepage rewrite. The eight-tab Operator Console
(Operations / Map / Agents / Predictive / Diagnostics / What-If / Audit
/ Customer Ops + Health route) stays as the primary navigation. The
chat pane attaches as a collapsible right drawer that:

1. Persists across tab switches (open/closed state, conversation
   history, scope chips)
2. Auto-scopes from the active tab's selection context (per the
   per-tab mapping below)
3. Offers manual scope widening via in-pane "Browse devices" tree
4. Surfaces tab-specific prompt tiles in empty-pane state

This is the pattern recorded in `00-iteration_status.md` § Iter 13
*Hybrid chat-pane UI (revised from chat-first per Decision 3)*.

### Per-tab scope auto-population rules

Reproduced from `00-iteration_status.md` § Iter 13:

| Tab | Auto-scope source |
|---|---|
| Map | Clicked / box-selected devices |
| Operations | Clicked Situation (carries device + customer + site) |
| Diagnostics | Drill-down situation + evidence-chain devices |
| What-If | Scenario subjects |
| Customer Ops | Customer + services + carrying devices |
| Upgrade Roadmap | Clicked link |
| Audit | Selected audit row (carries situation id, devices, intent) |
| Agents | Selected agent run (carries situation id, devices) |

When the operator switches tabs, the chat pane's scope chips
re-populate from the new tab's selection (subject to the manual lock
described in `08-design_plan.md` § Chat pane (Iter 13)).

### What the pane is NOT

- Not the homepage. Operations tab remains the default landing route
- Not a replacement for tab-specific renderers — the Backbone Health
  & Upgrade Roadmap tab (E10) renders its own table; the chat pane
  *talks about* the table content, doesn't subsume it
- Not the only path to agent output — Diagnostics tab still renders
  structured agent responses in the existing forms-and-panels layout;
  the chat pane is an *additional* surface for free-form questions
  against the same agent runtime

### Component tree, streaming protocol, persistence, Markdown rules

All four specified in detail in `docs_netgraph/08-design_plan.md` §
*Chat pane (Iter 13)* (sibling addendum). This ADR records the
*decision*; the design plan records the *spec*.

## Alternatives considered

| Alternative | Why rejected |
|---|---|
| **Chat-first homepage rewrite** (original `netoai_parity_plan.md` E1) | Optimises for demo, not for operator day; discards Iter 8 per-tab work; mismatches OBS Q9 ("I want a dashboard, not a chat") |
| **Chat as a single dedicated tab** (ninth tab in the side nav) | Loses the cross-tab context: scope on Map doesn't flow to the chat without an explicit re-add; the cross-tab continuity is the whole point of the pane pattern |
| **Modal chat overlay** triggered by `Cmd+K` | Good for quick one-shot queries; loses persistent conversation state; doesn't carry scope chips across the interaction |
| **Full chat-first AND keep tabs** (toggle between two homepages) | Adds a top-level choice the operator has to make every login; introduces two divergent workflows; doubles the surface to maintain |
| **Embed chat inside each tab independently** (no shared pane) | Loses cross-tab conversation continuity — operator's "now show me Paris-London" follow-up has to be retyped on each tab switch; per-tab chat state explodes Postgres schema |
| **Defer chat pane to a later iter; ship the eight tabs alone** | Leaves a NetoAI-parity gap that OBS will immediately spot; the chat pane is the surface OBS expects to see, just not as the homepage |

## Consequences

**Positive**

- Saves ~10-15 dev-days vs full chat-first rewrite (~3 weeks of UI
  work preserved per `netoai_parity_plan.md` Iter 13 effort estimate
  vs hybrid scope)
- Preserves Iter 8 per-tab content investment — Operations,
  Diagnostics, Audit, Customer Ops continue to evolve in parallel
- Matches the operator persona: incident-driven workflow keeps its
  homepage (situations feed); AI is the on-demand sidekick
- Cross-tab conversation continuity — operator can drill from
  Operations into Diagnostics into Map without re-stating the
  conversation scope; chat pane carries `ConversationSession`
  (per Iter 12 D4) through the journey
- Sales-demo path still works: NetoAI-style "drag-drop devices, ask
  for top 5 paths, get long Markdown" is reachable by opening the
  Map tab and using the right-side pane
- Trust panel (per ADR-0021) drops in cleanly as a slide-out drawer
  from the pane footer, available on every tab

**Negative**

- Lose the pure chat-first "first impression" if OBS opens to the
  homepage during a buyer-side demo. Mitigation: a "Tour the chat
  pane" affordance in the Operations tab onboarding banner that
  popup-highlights the right drawer on first login
- Chat pane state is global; if the operator has Conversation A open
  and switches tabs, follow-up prompts apply to A unless they
  explicitly start a new conversation. UX risk of accidental
  cross-context follow-ups — mitigated by the auto-scope chip refresh
  on tab switch (operator sees the chips change; new context is
  visible before they hit send)
- Multi-tab chat workspaces (`netoai_parity_plan.md` E5) re-scope
  from "tabs across the chat homepage" to "conversation tabs across
  the top of the right pane" — same functionality, smaller real
  estate
- Streaming responses share screen real estate with the active tab's
  primary renderer; operator can collapse the pane to reclaim space
  but the open-pane default may feel cramped on 1366×768 screens.
  Performance budget per `08-design_plan.md` § *Performance budgets*
  unchanged (3000 devices clustered without dropping below 30 FPS),
  pane render budget added separately in the addendum

## Reversibility

**Easy.** The pane is a React component anchored at `App.tsx` root
level; removing it is a one-component delete + per-tab style reset.
The chat backend (Iter 12 D1 NL router + D4 `ConversationSession`) is
the same regardless of UI shape — a future pivot to chat-first
homepage would re-use the same `/agents/chat` endpoint, just move the
component from a right drawer to a `/` route.

The `ConversationSession` Postgres table (per Iter 12 D4) is keyed by
`(user, scope_devices)`, not by UI surface; conversations survive any
future UI rearrangement.

## References

- `docs_netgraph/00-iteration_status.md` § Iter 13 (revised hybrid
  chat-pane plan)
- `docs_netgraph/08-design_plan.md` § Chat pane (Iter 13) — full spec
- `docs_netgraph/New folder/netoai_analysis.md` Q9 (OBS dashboard ask),
  § 2.1 (NetoAI chat-first surface)
- `docs_netgraph/New folder/netoai_parity_plan.md` § Iter 13 original
  proposal (superseded by this ADR)
- ADR-0019 (NetoAI product pattern baseline)
- ADR-0020 (SR + FlexAlgo data shape that chat pane queries)
- ADR-0021 (Trust panel slides out from the chat pane footer)
- Industry references — pattern citations only, no proprietary detail:
  - Cursor — AI pane attached to file editor
  - GitHub Copilot Chat — repo-scoped side panel
  - Linear AI — per-issue sidekick
