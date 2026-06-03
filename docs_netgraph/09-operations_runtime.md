# Operations Runtime

Cross-cutting runtime details: process startup ordering and timeouts, sim time and timezone handling, maintenance window UI flow, TMF-676 trouble ticket lifecycle, and Neo4j migration runner.

---

## Process startup ordering

`start.py` launches processes in this order with explicit readiness gates:

```
 1. Postgres        (must be running externally)
 2. Neo4j           (must be running externally)
 3. Sim     (8001)  ──→ wait for /ready (max 60s)
 4. Twin    (8003)  ──→ wait for /ready (max 60s)
 5. Ingest  (8002)  ──→ wait for /ready (max 30s)
 6. NAPI    (8004)  ──→ wait for /ready (max 30s)
 7. Agents  (8105)  ──→ wait for /ready (max 30s)  [shifted +100 per ADR-0016]
 8. Verdict Oracle (8106) ──→ wait for /ready (max 15s)  [shifted +100 per ADR-0016, optional]
 9. Sim Console      (3001) ──→ wait for /index.html (max 30s)
10. Operator Console (3030) ──→ wait for /index.html (max 30s)
```

The Sim Console depends only on the Simulator, so it can come up as soon as step 3 is ready. The Operator Console waits for all backend services. Both are independent Vite dev servers — `ui/sim/` and `ui/operator/`.

### Readiness probes

| Process | `/ready` returns 200 when |
|---|---|
| Sim | Topology generated, all telemetry emitters running |
| Twin | Neo4j connection up, topology loaded, ≥ 1000 devices |
| Ingest | Postgres connection up, sim adapter subscribed |
| NAPI | Vendor templates loaded, sim grader reachable |
| Agents | LiteLLM proxy reachable, all 7 agents registered, event bus running |
| Verdict Oracle | Audit chain reachable, judge channel listening |
| Sim Console | Dev server reachable at port 3001 |
| Operator Console | Dev server reachable at port 3030 |

### Health vs ready

- `/health` — process is alive, can respond. Used by external monitoring.
- `/ready` — process can serve traffic. Used by `start.py` and inter-process startup waits.

### Startup failure handling

If any process fails to reach `/ready` within its timeout:

1. `start.py` prints the failing process and its log tail (last 100 lines)
2. Already-started processes left running so operator can inspect
3. Exit code 1

### Port-kill logic

Before starting each process, `start.py` checks if the port is held:

```python
def kill_port(port: int):
    if not is_port_in_use(port):
        return
    pids = pids_holding_port(port)
    for pid in pids:
        proc = psutil.Process(pid)
        if proc.name() not in ALLOWED_KILLERS:
            raise RuntimeError(f"port {port} held by {proc.name()} (pid {pid}); refuse to kill")
        proc.terminate()
        proc.wait(timeout=10)
        if proc.is_running():
            proc.kill()
```

`ALLOWED_KILLERS = {"python", "python.exe", "node", "node.exe", "uvicorn"}`. Any other process holding the port is treated as a conflict; `start.py` exits with guidance instead of killing arbitrary processes.

---

## Sim time vs wall clock

Sim time equals wall clock. No time dilation. All timestamps are UTC, written as ISO 8601 with `Z` suffix.

### Implications

- Telemetry timestamp = `datetime.now(tz=UTC)` at emission
- Cascade scheduling uses `loop.call_later(delay_seconds, ...)` — actual fire time is best-effort
- Forecasting and slope detection use wall-clock seconds
- Reproducibility tests **do not** assert exact timestamps; they assert ordering and duration bounds
- If the host system clock changes during a run (e.g. NTP step), in-flight cascades may misfire — sim logs a WARN with `clock_jump_ms` metric

### Timezone display

UI converts UTC timestamps to operator's browser-local timezone for display. Audit and database always store UTC.

Operator-configurable display timezone in UI settings (defaults to browser detection).

### Global topology timezone behaviour

Sites span EMEA/NA/APAC. Each site holds a `timezone` field (e.g. `Europe/Paris`, `America/New_York`). Used for:

- Maintenance window scheduling (operator picks site-local time; stored as UTC)
- Customer notification dispatch hours (don't send SMS at 03:00 site-local)
- Reporting (per-region SLA buckets shifted to local business hours)

`timezone` derived at site generation via `tzfpy.get_tz(lat, lon)` or equivalent fallback table.

---

## Maintenance window UI flow

```
[Operations tab] → "Schedule maintenance" button → Modal:

  Window name:           [_____________________]
  Devices (glob):        [PE-FRA-*           ]
  Starts at (local):     [2026-06-10 02:00  ]   timezone: [Europe/Berlin v]
  Ends at (local):       [2026-06-10 04:00  ]
  Reason:                [_____________________]
  [Cancel]  [Schedule]
```

### Submit flow

```
POST /maintenance/windows
Body:
  {
    "name": "fra-pe-firmware-upgrade",
    "device_glob": "PE-FRA-*",
    "starts_at": "2026-06-10T00:00:00Z",        # converted to UTC
    "ends_at":   "2026-06-10T02:00:00Z",
    "reason": "Firmware upgrade per CR-12345",
    "timezone_display": "Europe/Berlin"          # stored for re-display
  }
Response: 201 + window object
```

### Backend handling

- Persisted to `maintenance_windows` table (in `data_model.md`)
- Resolves `device_glob` to current matching devices at safety-gate evaluation time (not at scheduling time) — captures devices added between scheduling and execution
- Safety constraint `device.in_maintenance_window` returns true for any device that matches an active window glob

### UI presentation

- "Maintenance" tab lists all upcoming + active + recent windows
- Operations tab badges devices `[MW]` when an active window covers them
- Map tab highlights devices in active windows with a clock icon
- Approval banner refuses to approve plans whose target devices are in `in_maintenance_window` unless safety override

### Window cancellation

```
DELETE /maintenance/windows/{id}
```

Audit: `MAINTENANCE_WINDOW_CANCELLED`.

---

## TMF-676 trouble ticket lifecycle

### Auto-open trigger

When a Situation is `PROMOTED` with `severity in {critical, high}` AND `customer_count(primary_device) > 0`:

```python
async def maybe_open_ticket(situation):
    if situation.severity not in {"critical", "high"}: return
    impact = await twin.get_impact(situation.primary_device)
    if impact.customer_count == 0: return

    ticket = await bss.create_ticket(
        customer_id=impact.primary_customer_id,    # gold-tier customer if any, else highest-revenue
        situation_id=situation.id,
        priority=map_severity_to_priority(situation.severity),
        status="open"
    )
    audit.write(TICKET_OPENED, ticket_id=ticket.id, situation_id=situation.id)
```

### State machine

```
open ──→ in_progress ──→ resolved ──→ closed
                ↓
            escalated
```

| State | Trigger |
|---|---|
| `open` | Auto-created on PROMOTED |
| `in_progress` | Customer Ops Agent sends first notification |
| `resolved` | Situation transitions to CLOSED with verdict MATCH/HUMAN_APPROVED |
| `escalated` | Situation transitions to ESCALATED |
| `closed` | Operator clicks "close ticket" in UI, OR auto 24h after resolved |

### TMF-676 payload shape

```json
{
  "id": "tkt_abc123",
  "name": "Service degradation on customer CUS-12345",
  "description": "...",
  "severity": "high",
  "priority": "1",
  "status": "open",
  "relatedParty": [
    {"id": "CUS-12345", "@referredType": "Customer"}
  ],
  "relatedEntity": [
    {"id": "sit_xyz", "@referredType": "Situation"}
  ],
  "creationDate": "2026-05-27T03:24:30Z",
  "lastUpdate": "...",
  "@type": "TroubleTicket"
}
```

### Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/bss/tickets` | List tickets (filterable) |
| GET | `/bss/tickets/{id}` | Detail |
| PATCH | `/bss/tickets/{id}` | Update status, severity |
| POST | `/bss/tickets/{id}/close` | Close ticket |

---

## Neo4j migration runner

```
migrations/neo4j/
├── 001_constraints.cypher
├── 002_indexes.cypher
├── 003_link_properties.cypher
└── apply.py
```

### `apply.py` behaviour

```python
def apply():
    driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))
    with driver.session(database=NEO4J_DATABASE) as session:
        ensure_migrations_table(session)
        applied = current_applied(session)         # set of (version_int)
        for file in sorted(glob("migrations/neo4j/*.cypher")):
            version = int(file.name.split("_")[0])
            if version in applied:
                continue
            statements = read_and_split(file)      # split on `;` outside strings
            for stmt in statements:
                session.run(stmt)
            record_applied(session, version, file.name)
            print(f"applied {file.name}")
```

`ensure_migrations_table`:

```cypher
CREATE CONSTRAINT migration_version IF NOT EXISTS
FOR (m:_Migration) REQUIRE m.version IS UNIQUE
```

`current_applied`:

```cypher
MATCH (m:_Migration) RETURN m.version AS version
```

`record_applied`:

```cypher
CREATE (m:_Migration {version: $v, file: $f, applied_at: datetime()})
```

### Idempotency

Each `*.cypher` file uses `CREATE ... IF NOT EXISTS` for constraints and indexes. Statements that mutate data must be written so re-running them is safe (e.g. `MERGE` not `CREATE`).

### Migration creation rules

1. Filename `NNN_short_description.cypher` with monotonically-increasing NNN
2. One logical change per file
3. Test migration against a fresh Neo4j instance in CI before merge

### Rollback

Neo4j Community Edition does not support online schema migrations natively. Rollback procedure:

1. Stop sim and twin
2. Drop affected constraints/indexes manually
3. Restore from Neo4j filesystem backup if data mutation involved
4. Reset `_Migration` rows to the desired state

Document each rollback in `decisions_log.md`.

---

## Process restart resilience

Each process can restart independently. State assumptions on restart:

| Process | What survives | What rebuilds |
|---|---|---|
| Sim | Postgres BSS, generated topology JSONs | In-memory device state from JSONs; active faults cleared |
| Ingest | Postgres alarms & situations | Dedup cache (warm-up window); flap state |
| Twin | Neo4j topology | Subscriptions to telemetry; what-if cache |
| NAPI | Postgres snapshots, plans | Template loading |
| Agents | Postgres plans, audit, agent_runs, LangGraph checkpoints | Event subscriptions; in-flight LLM calls cancelled |
| Verdict Oracle | Postgres tickets, audit | Ticket queue from sim |
| Sim Console | None (frontend) | WebSocket subscriptions to sim |
| Operator Console | None (frontend) | WebSocket subscriptions to ingest/twin/napi/agents |

A restart never corrupts persistent state. Active fault injections are cleared on sim restart — the lab manager must re-inject them from the Sim Console (or by replaying a saved scenario from the Reset tab).

---

## Background jobs

Run in the Agents process:

| Job | Schedule | Action |
|---|---|---|
| Idempotency sweeper | every 60 min | Delete expired `idempotency_cache` rows |
| Plan expiry sweeper | every 60 s | Transition stale `AWAITING_APPROVAL` and `APPROVED` plans to `EXPIRED` |
| Tick.5min | every 5 min on boundary | Publish event for prediction/capacity/config agents |
| Tick.weekly | Sundays 02:00 UTC | Publish event for Wiki lint |
| Postgres partition manager | daily 03:00 UTC | Create next-day partitions for `raw_telemetry`, `raw_alarms`, `counter_history`; drop > 30d/90d as per retention |
| Audit chain self-verify | daily 04:00 UTC | Run verifier over last 24h of audit; alert on break |

Implementation: `APScheduler` or simple `asyncio.create_task` loops.

---

## Logging

Each process writes structured JSON via `loguru` to `logs/{process}.log`:

```json
{
  "ts": "2026-05-27T03:24:00.123Z",
  "level": "INFO",
  "process": "ingest",
  "module": "correlator",
  "situation_id": "sit_xyz",
  "msg": "promoted situation",
  "fields": { "headline": "interface_down", "alarm_count": 6 }
}
```

Rotation: 100 MB per file, keep last 10 (loguru `rotation`, `retention`).

`LOG_LEVEL` env var: `DEBUG` / `INFO` / `WARNING` / `ERROR`. Default INFO. `DEBUG` is verbose; use locally only.

---

## Metrics

Each process exposes `GET /metrics` in Prometheus format. Conventions:

- Counter: `<process>_<noun>_total{<labels>}`
- Histogram: `<process>_<noun>_seconds`
- Gauge: `<process>_<noun>`

Sample names:

- `sim_telemetry_events_total{stream}` — counter per stream
- `sim_faults_injected_total{fault_id}` — counter
- `ingest_situations_promoted_total` — counter
- `agents_llm_tokens_total{agent, kind}` — counter
- `napi_executions_total{intent, vendor, outcome}` — counter
- `twin_query_seconds{endpoint}` — histogram
- `audit_chain_length` — gauge
- `event_bus_queue_depth{topic, subscriber}` — gauge

UI Health tab scrapes and summarises these.

---

## Shutdown

`Ctrl+C` in each process triggers graceful shutdown:

1. Stop accepting new requests (return 503 on `/ready`)
2. Drain in-flight work with timeout 30s
3. Flush audit writes
4. Close DB connections
5. Exit 0

`start.py` traps `SIGINT` and broadcasts shutdown to all child processes; waits up to 60s before SIGKILL.
