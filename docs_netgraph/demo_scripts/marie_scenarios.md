# Marie's five-scenario demo run

End-to-end click-by-click for a single EP analyst persona ("Marie"). Each
scenario sets state, walks the UI, lists the expected output, and notes the
screenshot capture points for the slide deck.

Total target run time: **≤ 8 minutes** across all five.

---

## Pre-flight (once per session, ~30 s)

Start the six services in this order — they share the same in-memory
process-wide state in v2, so a fresh start gives clean numbers for the
demo.

```bash
uvicorn src.twin.main:app           --port 8003 &
uvicorn src.sim.main:app            --port 8001 &
uvicorn src.splunk_adapter.main:app --port 8002 &
uvicorn src.napi.read.main:app      --port 8004 &
uvicorn src.napi.write.main:app     --port 8007 &
uvicorn src.ep.main:app             --port 8005 &
uvicorn src.agents.orchestrator.main:app --port 8006 &

cd ui && npm run dev   # serves :3030 with proxies wired
```

Open `http://localhost:3030/`. Pre-Sales tab loads by default; tiles
populate from the in-memory BSS manifest within ~2 seconds.

> Capture: top-of-page hero screenshot showing the three-tab shell with
> the Trust + Health buttons on the right.

---

## Scenario 1 — Pre-Sales win (90 s)

**Story.** Auralis (premium customer) wants 200 Gbps Paris → Frankfurt.
Marie should confirm feasibility AND surface the SRLG concentration risk
without being asked.

### Steps

1. Pre-Sales tab → **Chat** sub-tab.
2. Type:
   > Can I sell 200G PAR→FRA for Auralis, premium tier, 36-month term?
3. Send.

### Expected output

The Feasibility Agent emits Markdown with these sections in order:

```
### Feasibility — PAR → FRA, 200 Gbps, premium

| Path | Latency p95 | Bottleneck | Carriers |
| --- | --- | --- | --- |
| Path 1 | 6.2 ms | 400 G | Orange-owned |
| Path 2 | 7.0 ms | 250 G | Telia (≥ 1 leg) |

### Key findings
- All three top paths fit 200G with headroom.
- Path 1 and Path 2 share submarine cable C-NEUR-3 (SRLG cluster).
  Concentration risk: a single C-NEUR-3 cut halves available capacity.

### Recommendation
SELL with explicit diversity clause: Path 1 primary, Path 3 backup
(SRLG-disjoint). Quote 200 G monthly recurring 87,500 EUR (premium
tier × inter-EU bundle 8 % discount applied).

### Final verdict: SELL.
```

> Capture: full chat bubble showing the Markdown render + thumbs/copy footer.

### Why this demos well

- Solver-computed numbers — the LLM never invented "200 G fits" or
  "87,500 EUR".
- Concentration risk surfaces UNPROMPTED (the Feasibility Agent's
  customer-history tool spotted prior credits on the same corridor).
- Quote ready to PDF in two more clicks.

---

## Scenario 2 — Pre-Sales loss with insight (90 s)

**Story.** Same Marie, different customer. ContentFlux wants 500 G
PAR → LIS (Lisbon) — corridor doesn't have headroom today. We should
LOSE gracefully and explain WHEN it'll be sellable.

### Steps

1. Pre-Sales → **Chat** sub-tab (same agent pinned).
2. Type:
   > Can I sell 500G PAR→LIS for ContentFlux?
3. Send.

### Expected output

```
### Feasibility — PAR → LIS, 500 Gbps

INFEASIBLE under current capacity.

### Binding constraints
- MAR-LIS submarine leg currently 78 % utilised; 500 G would push
  to 153 % (over 95 % physical ceiling).

### Upgrade-roadmap suggestion
Order the planned PAR-MAR backbone upgrade (currently scheduled
2026-Q4 per the upgrade-roadmap solver). Post-upgrade, the same
500 G fits with 90 % util after-state.

### Final verdict: HOLD. Re-quote 2026-Q4.
```

### Why this demos well

- INFEASIBLE is a full answer, not "I don't know."
- The roadmap suggestion turns a loss into a future win, with a date.
- Vincent's "loss-with-insight" rather than just "no".

> Capture: side-by-side Scenario 1 SELL vs Scenario 2 HOLD bubbles
> for a "the solver decides; the LLM narrates" slide.

---

## Scenario 3 — What-If sanity check (75 s)

**Story.** Marie's manager floats a 12 % discount on premium-tier
business-VPN for the next sales cycle. She wants to see the impact
before the comp call.

### Steps

1. What-If + Planning tab → **Dashboard**.
2. Note the `Top utilised links` tile — sanity check current bottlenecks.
3. Switch to **Chat**.
4. Type:
   > If we apply 12% discount on premium-tier business VPN for new
   > customers next quarter, what's the revenue impact and would any
   > corridor become a bottleneck under the resulting demand uplift?
5. Send.

### Expected output

```
### What-If — 12 % discount, premium business VPN, next quarter

Modelled demand uplift: 18 % (price-elasticity Δ from BSS history).

Revenue impact, 12-month projection:
| Period | Baseline | With discount | Δ |
| Quarter 1 | 4.2M EUR | 4.07M EUR | -3.1 % |
| Quarter 4 | 4.4M EUR | 4.65M EUR | +5.7 % |
| Full year | 17.0M EUR | 17.4M EUR | +2.4 % |

### Capacity check
- PAR-FRA backbone: 56 % → 68 % (warn)
- MAR-LIS submarine: 78 % → 92 % (critical)
- All other corridors: no change in classification.

### Recommendation
Pair the discount with a MAR-LIS upgrade order (already on roadmap).
Otherwise net revenue may be erased by SLA credits on degraded paths.
```

### Why this demos well

- Shows the planning + impact agents stitched together by the orchestrator.
- The capacity-check sub-section is the "is this a trap?" sanity step
  no human would have remembered to ask for.

> Capture: the capacity-check table — bright red MAR-LIS warning row.

---

## Scenario 4 — Post-Sales SLA trajectory (2 min)

**Story.** Marie sees an SLA-at-risk webhook in her inbox first thing.
She lands on the Post-Sales tab and works the incident.

### Setup (one-time, before the demo)

Pre-seed an SLA-at-risk state for `svc-000000`. The NAPI-Read service has
the inject hook; `verdict=degraded` flips the service to DEGRADED in the
health store and fires `service.degraded` + `service.sla_at_risk` outbound
webhooks (svc-000000 is real-time class).

```bash
curl -X POST http://localhost:8004/napi/read/health/inject \
  -H "X-Tenant-Id: default" -H "Content-Type: application/json" \
  -d '{"service_id":"svc-000000","verdict":"degraded"}'
```

### Steps

1. Post-Sales tab → **Dashboard**.
2. The `Active incidents` tile shows the change ticket; the
   `SLA exposure` tile lists `svc-000000` (premium, 19 000 EUR/mo).
3. Click **Chat**.
4. Type:
   > Walk me through svc-000000 — current health, mitigation options.
5. Post-Sales agent enumerates options. Pick option `opt-...` for
   `add_diversity`.
6. Type:
   > Elaborate option opt-... and tell me what NSO state to check before
   > pushing.
7. Agent shows the structured plan, NSO sync-state expectations, and
   the maintenance window it would schedule against.
8. Type:
   > Execute.
9. Agent calls `lock_manager.try_acquire`, then `emit_intent_and_ticket`.
   A new SNOW change ticket appears in the Active incidents tile within
   the next refresh.
10. Switch to the **Changes** sub-tab. The new push shows up with state
    `accepted → snapshotting → pushing → verifying → succeeded`.
11. Click the row — drill into the 7 gate results, snapshot ids,
    freeze-point id, verification window.

### Expected output

- All 7 safety gates show `pass`.
- Verification window completes clean (5 min wall-clock; in demo mode
  we set `verification_window_seconds=300, probe_interval_seconds=300`
  so the demo only waits for one probe sweep).
- The `service.mitigation_proposed_pending_approval` webhook fired
  before the click-execute step; the EP sim sink has the receipt.
- The `service.restored` webhook fires when the verification window
  closes clean.

> Capture three frames: the gate-pass row, the verification-clean
> state in the Changes drill, and the sim sink receipts JSON.

### Why this demos well

- This is the only "actually writes to the device" flow. It exercises
  the entire NAPI-Write executor: gates, snapshot, render, push,
  verify, freeze-point.
- Webhook fan-out is implicit — EP team comms can already react before
  the push lands.

---

## Scenario 5 — Cross-team coordination during incident (75 s)

**Story.** An RR-blackhole-style incident lands. NOC opens the
mitigation; EP team uses the same Post-Sales tab to track it. Marie's
job here is observe + relay to the customer, not approve.

### Setup

Pre-seed the device-down fault via the sim admin route:

```bash
curl -X POST http://localhost:8001/sim/admin/fault/inject-device-down \
  -H "Content-Type: application/json" \
  -d '{"device":"PAR-P-04"}'
```

### Steps

1. Post-Sales → **Topology**.
2. With Backbone layer on + Utilisation overlay, PAR-P-04's edges
   light up critical (red).
3. Type a hostname into the Selection panel: `PAR-P-04`. Click into
   **Chat** with that scope.
4. Type:
   > What services are impacted and what is NOC proposing?
5. Mitigation Agent enumerates the SNOW incident, the carrier ticket
   if relevant, and the blast-radius ranking.
6. Switch to **Trust** tab (top-right).
7. Show:
   - Audit chain head hash + verify OK.
   - Solver-vs-reality agreement ratio (populated from prior demo runs).
   - The `cim_user` column in the SIEM log shows pseudonymised handles —
     no raw operator-ids leaked.

### Expected output

- Topology canvas highlights the affected POP without manual hunting.
- Blast-radius ranking is tier × MRC × SLA-tightness weighted; the
  premium customer (Auralis) tops the impact list.
- The Trust tab proves to a sceptic that this isn't an LLM hallucination:
  every number traces to a solver run, a chain record, or both.

> Capture: the Trust panel with the green "audit chain OK" tile next
> to the agreement-ratio drift number.

### Why this demos well

- Closes the EP + NOC operator-role-unified loop:
  - EP sees what NOC sees (no duplicate context).
  - Audit + SIEM are the cross-team artifacts; not a chat copy-paste.

---

## After the demo (~30 s)

```bash
# Reset state for the next dry run.
curl -X POST http://localhost:8001/sim/admin/reset            # fault injectors
curl -X POST http://localhost:8001/sim/ep/webhooks/reset      # HTTP sink receipts
curl -X POST http://localhost:8007/napi/write/admin/reset \
  -H "Authorization: Bearer ${NETGRAPH_NAPI_READ_TOKEN:-anything}"
# (audit chain has no in-process reset; for a clean slate restart the
# Twin service. v3 will get a tenant-scoped clear endpoint.)
```

## Slide-deck capture summary

| Scenario | Frame | Where |
| --- | --- | --- |
| Pre-flight | three-tab shell hero | `/` |
| 1 | SELL Markdown bubble | Pre-Sales / Chat |
| 2 | HOLD Markdown bubble (next to #1) | Pre-Sales / Chat |
| 3 | capacity-check table | What-If / Chat |
| 4 (a) | 7-gate pass row | Post-Sales / Changes |
| 4 (b) | verification-clean drill | Post-Sales / Changes/{push_id} |
| 4 (c) | sim sink receipts | `curl /sim/ep/webhooks/log` |
| 5 (a) | topology canvas — PAR-P-04 hot | Post-Sales / Topology |
| 5 (b) | Trust panel OK + drift | `/trust` |

## Known soft spots in v2

- LLM is StubLLM unless `set_llm()` is called on the orchestrator with a
  real client (LiteLLM-backed). The scripted demo uses StubLLM that
  returns deterministic Markdown — useful for the slide deck, not for an
  ad-hoc question on stage.
- Topology canvas above ~1000 devices runs in POP-collapsed mode (v3 =
  WebGL). The demo zoom level should stay POP-shaped for readability.
- Verification window is fixed 300s in demo mode; real ops use 5–10
  min per Round-5.
- IOS-XE renderer raises (loud-stub). Pick an IOS-XR or Junos PE for
  the Scenario 4 execute step.
