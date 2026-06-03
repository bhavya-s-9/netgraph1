# API Reference

Internal HTTP and WebSocket endpoints. Updated per iteration.

Base URLs:
- Sim — `http://localhost:8001`
- Ingest — `http://localhost:8002`
- Twin — `http://localhost:8003`
- NAPI — `http://localhost:8004`
- Agents — `http://localhost:8105` (shifted +100 from doc-canonical 8005 per ADR-0016)
- Verdict Oracle — `http://localhost:8106` (shifted +100 from doc-canonical 8006 per ADR-0016)
- Sim Console — `http://localhost:3001`
- Operator Console — `http://localhost:3030`

All endpoints accept `Idempotency-Key` header on write operations.

---

## Sim (port 8001)

### Health and metadata

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Liveness probe |
| GET | `/ready` | Readiness probe (topology loaded) |
| GET | `/metrics` | Prometheus metrics |
| GET | `/sim/info` | Sim version, seed, device count |

### Topology

| Method | Path | Purpose |
|---|---|---|
| GET | `/sim/topology` | Full topology manifest (TMF-639) |
| GET | `/sim/topology/devices` | List all devices (paginated) |
| GET | `/sim/topology/device/{hostname}` | Device detail |
| GET | `/sim/topology/links` | All links |
| GET | `/sim/topology/sites` | All sites |
| POST | `/sim/topology/regenerate` | Regenerate from new seed (dev only) |

### Device discovery

| Method | Path | Purpose |
|---|---|---|
| GET | `/sim/discover/{hostname}` | Returns vendor-shaped discovery payload |
| GET | `/sim/discover/{hostname}/config` | Running config snapshot |
| GET | `/sim/discover/{hostname}/state` | Live operational state |

### Telemetry

| Method | Path | Purpose |
|---|---|---|
| GET | `/sim/telemetry/stream` | WebSocket: live telemetry feed |
| POST | `/sim/telemetry/replay` | Replay telemetry for a given device + window |

### Fault injection

| Method | Path | Purpose |
|---|---|---|
| GET | `/sim/faults/catalogue` | List all available fault types |
| POST | `/sim/faults/inject` | Inject a fault — body: `{ fault_id, target_hostname, target_interface? }` |
| POST | `/sim/faults/clear` | Clear an active fault |
| GET | `/sim/faults/active` | List active faults (UI cheat channel — operator-only) |
| WS | `/sim/cheat-channel` | Cheat WebSocket for UI training mode |

### Scenarios (chained injections; see [02-scenarios_catalogue.md](02-scenarios_catalogue.md))

| Method | Path | Purpose |
|---|---|---|
| GET | `/sim/scenarios` | List saved scenarios — `id, name, scope, step_count, description` |
| GET | `/sim/scenarios/active` | Current in-flight scenario run record (one at a time per process) |
| POST | `/sim/scenarios/{id}/run` | Resolve selectors, schedule per-step injects, return run record |

### CLI grader

| Method | Path | Purpose |
|---|---|---|
| POST | `/sim/remediate` | Submit vendor commands for grading. Body: `{ device, vendor, protocol, intent, commands[] }`. Returns 200 on apply, 422 on invalid. |
| POST | `/sim/remediate/dry-run` | Validate without applying |

### BSS / CRM

| Method | Path | Purpose |
|---|---|---|
| GET | `/bss/customers` | List customers (paginated) |
| GET | `/bss/customers/{id}` | Customer detail (TMF-629) |
| GET | `/bss/customers/{id}/services` | Services for customer |
| GET | `/bss/services/{id}` | Service detail (TMF-638) |
| GET | `/bss/services/{id}/sla` | SLA state and breach data |
| GET | `/bss/services/affected-by/{device}` | Services affected by a device |
| POST | `/bss/notify` | Send a notification (records in DB) |
| GET | `/bss/notifications` | Notification history |
| POST | `/bss/tickets` | Open a ticket (TMF-676) |
| PATCH | `/bss/tickets/{id}` | Update ticket status |
| GET | `/bss/sla/breaches` | Current SLA breach list |

### Admin

| Method | Path | Purpose |
|---|---|---|
| POST | `/sim/reset` | Clear all faults, reset state to baseline |

---

## Ingest (port 8002)

### Health

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Liveness |
| GET | `/ready` | Readiness |
| GET | `/metrics` | Prometheus |

### Ingest

| Method | Path | Purpose |
|---|---|---|
| POST | `/ingest/syslog` | Submit syslog events (used by sim) |
| POST | `/ingest/snmp` | Submit SNMP traps |
| POST | `/ingest/gnmi` | Submit gNMI updates |
| POST | `/ingest/telemetry` | Generic telemetry submission |

### Alarms

| Method | Path | Purpose |
|---|---|---|
| GET | `/alarms` | List normalized alarms (filterable) |
| GET | `/alarms/{id}` | Alarm detail |

### Situations

| Method | Path | Purpose |
|---|---|---|
| GET | `/situations` | List Situations (filter by status, severity, age) |
| GET | `/situations/active` | Active (non-CLOSED) Situations |
| GET | `/situations/{id}` | Situation detail with evidence chain |
| POST | `/situations/{id}/promote` | Manual promotion (dev only) |
| POST | `/situations/{id}/close` | Close a Situation |
| WS | `/situations/stream` | Live Situation event stream |

### Historian

| Method | Path | Purpose |
|---|---|---|
| GET | `/historian/{device}/{metric}` | Counter time series |
| GET | `/historian/{device}/slope/{metric}` | Computed slope for prediction |

### Admin

| Method | Path | Purpose |
|---|---|---|
| POST | `/ingest/reset` | Clear all alarms + Situations (dev only) |

---

## Twin (port 8003)

### Health

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Liveness |
| GET | `/ready` | Readiness (Neo4j connected) |
| GET | `/metrics` | Prometheus |

### Topology queries

| Method | Path | Purpose |
|---|---|---|
| GET | `/topology/neighbors/{hostname}` | Direct neighbours |
| GET | `/topology/neighbors/{hostname}?depth=N` | Multi-hop neighbours |
| GET | `/topology/resolve-ip/{ip}` | IP → hostname |
| GET | `/topology/impact/{hostname}` | Blast radius: services + customers + revenue |
| GET | `/topology/site/{site_id}` | Site detail with enrichment (weather, coverage) |
| GET | `/topology/paths/{src}/{dst}` | Compute paths between devices |
| GET | `/topology/alternates/{src}/{dst}` | Alternate paths if primary fails |

### Twin sync

| Method | Path | Purpose |
|---|---|---|
| POST | `/twin/sync` | Apply state changes (oper_status, BGP state) |
| POST | `/twin/sync/batch` | Bulk state updates |

### TMF endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/tmf639/resourceInventoryManagement/v4/resource` | TMF-639 Resource list |
| GET | `/tmf639/resourceInventoryManagement/v4/resource/{id}` | Resource detail |
| GET | `/tmf638/serviceInventoryManagement/v4/service` | TMF-638 Service list |
| GET | `/tmf638/serviceInventoryManagement/v4/service/{id}` | Service detail |
| GET | `/tmf629/customerManagement/v4/customer` | TMF-629 Customer list |
| GET | `/tmf629/customerManagement/v4/customer/{id}` | Customer detail |

### What-if

| Method | Path | Purpose |
|---|---|---|
| POST | `/twin/what-if` | Submit scenario. Body: `{ mutations: [{ device, property, value }, ...] }`. Returns impact JSON. |
| POST | `/twin/what-if/narrate` | Deterministic Markdown skeleton over the same impact (Iter 11 C10). Real LLM narration is wired through the Planning Agent at `POST /agents/chat` once Iter 12 lands. |
| POST | `/twin/what-if/service` | Iter 11 C3 — NetoAI service-provisioning multi-section response (Path Selection / Per-Path Bottlenecks / Customer Impact / Final Verdict). Body: `{src, dst, bandwidth_gbps, routing_mode?, max_latency_ms?, service_class?}`. |
| POST | `/twin/what-if/degradation` | Iter 11 C4 — fleet-wide or per-link bandwidth degradation. Body: `{links: [[a, b], ...], degradation_pct, mode}`. |
| POST | `/twin/what-if/customer-impact` | Iter 11 C5 — bundled per-service impact rows (B6 rule + B7 reroute + B9 SLA breach). Body: `{scenario, services?, failed_links?}`. |
| GET | `/twin/scenarios` | List saved scenarios |
| POST | `/twin/scenarios` | Save a scenario |

### Iter 11 NetoAI parity routes (paths / sellable / roadmap / reliability / service paths)

| Method | Path | Purpose |
|---|---|---|
| GET | `/twin/paths?src=&dst=&k=5&max_latency_ms=&routing_mode=&include=metrics,bottlenecks,segments,downtime` | C1 — top-K paths with per-segment + roll-up metrics. Wraps `yens_k_shortest` (Iter 10 B1). |
| POST | `/twin/sellable-bandwidth` | C2 — honest sellable-bandwidth verdict with overlap cap. Body: `{src, dst, redundancy, min_reliability_pct?, max_latency_ms?, routing_mode?}`. Wraps `sellable_bandwidth` (Iter 10 B2). |
| GET | `/twin/upgrade-roadmap?region=&top_n=20` | C6 — priority-ranked link upgrade list. Wraps `upgrade_roadmap` (Iter 10 B10). |
| GET | `/twin/reliability/{a~b}` | C7 — per-link reliability + 180d downtime estimate. Link id uses `~` (lex-smaller endpoint first; route normalises). |
| GET | `/twin/services/{id}/path` | C8 — service ingress/egress + device-level + interface-level path (A6). |
| GET | `/twin/customer-impact/{service_id}?scenario=worst\|normal` | C9 — Customer-Ops renderer payload per service (severity + rule + SLA breach + customer summary). |

### Forecasting

| Method | Path | Purpose |
|---|---|---|
| GET | `/forecast/capacity` | Top-N predicted capacity breaches |
| GET | `/forecast/device/{hostname}` | Per-device trend forecasts |

---

## NAPI (port 8004)

### Health

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Liveness |
| GET | `/ready` | Readiness (templates loaded) |
| GET | `/metrics` | Prometheus |

### Intents and rendering

| Method | Path | Purpose |
|---|---|---|
| GET | `/napi/intents` | List ~20 supported intents |
| POST | `/napi/render` | Render intent + device → commands. Body: `{ intent, device, params }` |
| POST | `/napi/execute` | Execute a previously rendered plan (requires approval token) |
| POST | `/napi/dry-run` | Render and grade, but do not apply |

### Snapshots

| Method | Path | Purpose |
|---|---|---|
| POST | `/napi/snapshot/{device}` | Take a config snapshot |
| GET | `/napi/snapshots/{device}` | List snapshots for a device |
| GET | `/napi/snapshot/{id}` | Snapshot detail |
| POST | `/napi/restore/{snapshot_id}` | Restore from snapshot |

### Confirmation

| Method | Path | Purpose |
|---|---|---|
| GET | `/napi/confirm/{action_id}` | Confirmation status of an executed action |

### TMF-640 Service Activation

| Method | Path | Purpose |
|---|---|---|
| POST | `/tmf640/serviceActivationConfiguration/v4/service` | Activate a service |
| PATCH | `/tmf640/serviceActivationConfiguration/v4/service/{id}` | Modify a service |
| DELETE | `/tmf640/serviceActivationConfiguration/v4/service/{id}` | Tear down a service |

### Safety

| Method | Path | Purpose |
|---|---|---|
| POST | `/napi/safety/check` | Run SHACL constraints against a proposed plan |
| GET | `/napi/safety/constraints` | List loaded constraints |

---

## Agents (port 8105 — shifted from canonical 8005 per ADR-0016)

### Health

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Liveness |
| GET | `/ready` | Readiness |
| GET | `/metrics` | Prometheus |

### Agent control

| Method | Path | Purpose |
|---|---|---|
| GET | `/agents` | List all agents with status |
| GET | `/agents/{name}` | Agent detail |
| POST | `/agents/{name}/trigger` | Manually trigger an agent (dev only) |
| GET | `/agents/{name}/runs` | Recent runs of an agent |

### Troubleshooting

| Method | Path | Purpose |
|---|---|---|
| GET | `/reasoning/diagnoses/{situation_id}` | Diagnosis result |
| POST | `/reasoning/situations/{id}/rediagnose` | Re-run diagnosis |
| GET | `/reasoning/audit/{situation_id}` | Full audit trail for a Situation |
| GET | `/reasoning/pipeline` | Live pipeline state |
| WS | `/reasoning/stream` | Live agent activity feed |

### Prediction

| Method | Path | Purpose |
|---|---|---|
| GET | `/prediction/alarms` | Predicted alarms |
| GET | `/prediction/capacity` | Predicted capacity breaches |

### Customer Ops

| Method | Path | Purpose |
|---|---|---|
| GET | `/customer-ops/impact/{situation_id}` | Affected customer list |
| POST | `/customer-ops/notify` | Trigger notifications (auto + manual) |
| GET | `/customer-ops/notifications` | Notification log |

### What-If chat

| Method | Path | Purpose |
|---|---|---|
| POST | `/planning/chat` | Conversational what-if query |
| POST | `/planning/scenario` | Structured scenario submission |

### Approval

| Method | Path | Purpose |
|---|---|---|
| GET | `/approval/pending` | Plans awaiting operator approval |
| POST | `/approval/{plan_id}/approve` | Approve. Body: `{ reason }` |
| POST | `/approval/{plan_id}/deny` | Deny. Body: `{ reason }` |

### Wiki + RAG

| Method | Path | Purpose |
|---|---|---|
| GET | `/wiki/pages` | List wiki pages |
| GET | `/wiki/page/{path}` | Read a page |
| POST | `/wiki/retrieve` | Retrieve top-K similar wiki pages. Body: `{ query, k, filters }` |
| POST | `/wiki/rag/retrieve` | Retrieve top-K RAG corpus chunks (RFCs, vendor docs, SOPs, CVEs). Body: `{ query, k, filters }`. See [07-rag_corpus.md](07-rag_corpus.md) |
| POST | `/wiki/lint` | Trigger lint pass |
| GET | `/wiki/promotions/{situation_id}` | Wiki entries created from a Situation |

### Auth (per ADR-0015)

| Method | Path | Purpose |
|---|---|---|
| POST | `/agents/auth/login` | Login. Body: `{ username, password }`. Sets HttpOnly cookie. |
| POST | `/agents/auth/logout` | Invalidate current session |
| GET | `/agents/auth/me` | Current operator + role |

### Audit

| Method | Path | Purpose |
|---|---|---|
| GET | `/audit/events` | Query audit chain (paginated, filterable) |
| GET | `/audit/event/{seq}` | Single audit event |
| POST | `/audit/verify` | Run chain verification |
| GET | `/audit/situation/{id}` | All events for a Situation |

---

## Operator Console (port 3030)

React app. NOC operator's UI. Routes match tab names:

- `/operations`
- `/map`
- `/agents`
- `/predictive`
- `/diagnostics/:situation_id`
- `/what-if`
- `/audit`
- `/customer-ops`
- `/health`

Consumes ingest, twin, NAPI, agents APIs above via fetch + WebSockets. **Does not** import sim's fault-injection client — those endpoints are reachable only from the Sim Console.

## Sim Console (port 3001)

Separate React app. Lab manager / demo runner's UI. Talks only to the simulator (port 8001). Routes:

- `/topology` — ground-truth graph, click-to-inject from the device side panel
- `/faults` — catalogue picker, preview, active faults table, scenario chain
- `/telemetry` — live syslog / SNMP / gNMI tail before ingest
- `/bss` — read-only customers, services, tickets
- `/reset` — clear faults, reset state, regenerate topology, replay scenario

Consumes only `/sim/*` endpoints (faults, telemetry stream, BSS, reset, topology manifest). See [08-design_plan.md](08-design_plan.md) for full spec.

---

## WebSocket events

All processes expose live event streams. Standard envelope:

```json
{
  "event": "situation.promoted",
  "timestamp": "2026-05-27T03:24:00Z",
  "tenant_id": "...",
  "data": { ... }
}
```

### Event types

| Event | Source | Data |
|---|---|---|
| `telemetry.alarm` | Sim | Raw alarm payload |
| `situation.new` | Ingest | Situation header |
| `situation.promoted` | Ingest | Situation with primacy headline |
| `situation.closed` | Ingest | Situation with verdict |
| `agent.started` | Agents | Agent name + situation_id |
| `agent.tool_call` | Agents | Tool name + args |
| `agent.diagnosis` | Agents | Diagnosis result |
| `plan.proposed` | Agents | Plan + commands |
| `plan.awaiting_approval` | Agents | Plan ID |
| `plan.approved` | Agents | Plan ID + operator + reason |
| `plan.denied` | Agents | Plan ID + operator + reason |
| `napi.executing` | NAPI | Action ID + device |
| `napi.confirmed` | NAPI | Action ID + result |
| `napi.rollback` | NAPI | Action ID + reason |
| `notification.sent` | Customer Ops | Notification record |
| `twin.state_changed` | Twin | Device + property + value |
| `wiki.promoted` | Wiki Maintainer | Page path + situation_id |
| `health.process_degraded` | Any | Process name + reason |

---

## Authentication

Localhost dev: header-based shared key. Set in `.env` as `INTER_SERVICE_KEY`.

UI to backends: cookie session with simple local credential. Replace with OIDC in production (deferred).

---

## Versioning

All endpoints under `/v1/` prefix once first stable iteration ships. Breaking changes require `/v2/` parallel.

TMF endpoints already include version in path (e.g. `/v4/resource`).
