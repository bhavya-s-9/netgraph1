# Schema Addenda

Tables and columns referenced elsewhere but not present in the primary data model. Adds idempotency cache, topology persistence in Postgres, TMF-642 alarm storage shape, and audit single-writer enforcement.

---

## `idempotency_cache`

Per-endpoint cache for `Idempotency-Key` header. Used by every write endpoint.

```sql
CREATE TABLE idempotency_cache (
  key             TEXT NOT NULL,
  endpoint        TEXT NOT NULL,
  request_hash    TEXT NOT NULL,             -- sha256(canonical_request_body)
  response_status INTEGER NOT NULL,
  response_body   JSONB,
  created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
  expires_at      TIMESTAMPTZ NOT NULL,
  PRIMARY KEY (key, endpoint)
);

CREATE INDEX idx_idempotency_expires ON idempotency_cache(expires_at);
```

### Behaviour

1. Client sends request with `Idempotency-Key: <uuid>` header
2. Server computes `request_hash = sha256(canonical_body)`
3. Lookup `(key, endpoint)`:
   - **Hit, same `request_hash`** → return cached `response_status` + `response_body`
   - **Hit, different `request_hash`** → return 422 `idempotency-key-conflict` (key reused with different body)
   - **Miss** → process request, store result with TTL
4. TTL default 24 hours
5. Background sweeper deletes expired rows every 60 minutes

### Endpoints requiring `Idempotency-Key`

- `POST /napi/execute`
- `POST /sim/faults/inject`
- `POST /sim/faults/clear`
- `POST /twin/sync`
- `POST /napi/snapshot/{device}`
- `POST /napi/restore/{snapshot_id}`
- `POST /tmf640/serviceActivationConfiguration/v4/service`
- `POST /bss/notify`

---

## Topology persistence in Postgres

Neo4j is the source of truth for graph operations. Postgres mirrors a flat view for queries that join with telemetry, BSS, or wiki — Postgres-only consumers avoid traversing Neo4j.

```sql
CREATE TABLE devices (
  hostname         TEXT PRIMARY KEY,
  tenant_id        UUID REFERENCES tenants(id),
  site             TEXT NOT NULL,
  region           TEXT NOT NULL,
  vendor           TEXT NOT NULL,
  role             TEXT NOT NULL,
  os_version       TEXT NOT NULL,
  management_ip    INET,
  loopback_ip      INET,
  loopback_ipv6    INET,
  bgp_as           BIGINT,
  tier             TEXT NOT NULL,
  category         TEXT,
  weather_zone     TEXT,
  coverage_class   TEXT,
  metadata         JSONB,
  generated_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_devices_site ON devices(site);
CREATE INDEX idx_devices_vendor ON devices(vendor);
CREATE INDEX idx_devices_role ON devices(role);

CREATE TABLE sites (
  id             TEXT PRIMARY KEY,
  name           TEXT,
  city           TEXT,
  country        TEXT,
  region         TEXT,
  latitude       DOUBLE PRECISION,
  longitude      DOUBLE PRECISION,
  weather_zone   TEXT,
  coverage_class TEXT,
  tier           TEXT
);

CREATE TABLE links (
  id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  device_a         TEXT NOT NULL REFERENCES devices(hostname),
  device_b         TEXT NOT NULL REFERENCES devices(hostname),
  local_interface  TEXT,
  remote_interface TEXT,
  link_type        TEXT NOT NULL,
  bandwidth_gbps   DOUBLE PRECISION,
  isis_metric      INTEGER,
  ospf_cost        INTEGER,
  ip_a             INET,
  ip_b             INET,
  metadata         JSONB,
  UNIQUE (device_a, device_b, local_interface)
);

CREATE INDEX idx_links_device_a ON links(device_a);
CREATE INDEX idx_links_device_b ON links(device_b);
CREATE INDEX idx_links_type ON links(link_type);
```

### Sync model

Sim writes to both Postgres and Neo4j at topology generation. Postgres `devices` table holds the **static topology mirror** (loaded at bootstrap, frozen for the lifetime of a topology generation) and is read at runtime with tenant-scoped filtering — see [04-tenant_propagation.md](04-tenant_propagation.md). Live mutating state (oper_status, link state, counters) flows through Twin → Neo4j and `raw_telemetry`, **not** through Postgres `devices`.

Postgres mirror invalidated when sim regenerates topology (truncated + reseeded).

---

## TMF-642 alarm persistence

The `raw_alarms` table in `data_model.md` holds the raw payload. The normalised TMF-642 shape is a JSON document embedded inside `raw_alarms.raw_payload` after normalisation:

```json
{
  "alarmId": "alarm_abc123",
  "alarmType": "EquipmentAlarm",
  "alarmedObjectType": "PhysicalInterface",
  "alarmedObject": {
    "@type": "PhysicalInterface",
    "id": "PE-FRA-03::HundredGigE 1/1/c1"
  },
  "perceivedSeverity": "critical",
  "probableCause": "lossOfSignal",
  "specificProblem": "interface_down",
  "alarmReportingTime": "2026-05-27T03:24:00.123Z",
  "ackState": "unacknowledged",
  "ackUserId": null,
  "ackSystemId": null,
  "stateChangeDefinition": [
    { "field": "oper-status", "from": "up", "to": "down" }
  ],
  "sourceSystemId": "sim",
  "@type": "Alarm",
  "@baseType": "BaseRootEntity"
}
```

Validation: Pydantic model `TMF642Alarm` (in `src/common/tmf_models.py`) enforces the shape. Normaliser output validates against the schema before insert.

### Query view

A view exposes the flat top-level fields:

```sql
CREATE VIEW v_alarms AS
SELECT
  id,
  detected_at,
  device,
  interface,
  alarm_type                                   AS specific_problem,
  severity                                     AS perceived_severity,
  raw_payload->>'alarmId'                      AS alarm_id,
  raw_payload->>'probableCause'                AS probable_cause,
  raw_payload->>'ackState'                     AS ack_state,
  raw_payload->>'ackUserId'                    AS ack_user_id,
  raw_payload                                  AS tmf642
FROM raw_alarms;
```

Used by Ingest UI and the `/alarms` endpoint.

---

## Audit single-writer enforcement

The audit chain must serialise writes. Two mechanisms layered:

### 1. Process-level singleton

Only the Agents process writes to `data/audit.db`. Every other process emits audit events via HTTP:

```
POST http://localhost:8105/audit/events
Headers: X-Inter-Service-Key: <key>
Body:
  {
    "event_type": "NAPI_EXECUTED",
    "situation_id": "...",
    "agent": "napi",
    "actor": "system",
    "payload": {...},
    "recorded_at": "..."
  }
```

The Agents process is the single SQLite writer.

### 2. Intra-process lock

Within Agents, multiple coroutines may emit audit events concurrently. A single `asyncio.Lock` serialises hash-chain writes:

```python
class AuditWriter:
    _lock = asyncio.Lock()

    async def write(self, event):
        async with self._lock:
            prev = await self._get_last_hash()
            this_hash = self._compute(prev, event)
            await self._insert(prev, event, this_hash)
```

### 3. SQLite WAL mode

```sql
PRAGMA journal_mode = WAL;
PRAGMA synchronous = NORMAL;
PRAGMA busy_timeout = 5000;
```

WAL allows readers (verifier, queries) concurrent with the writer. `synchronous = NORMAL` is durable enough for an append-only log; FULL would slow writes for marginal benefit.

### 4. Fsync on crash protection

Each insert commits and fsyncs implicitly via SQLite. On Agents crash mid-write, SQLite WAL rolls back the partial transaction — the chain stays consistent at the previous row.

### Endpoint guard

```python
@app.post("/audit/events")
async def write_audit(event, auth=Depends(verify_inter_service_key)):
    if request.client.host != "127.0.0.1":
        raise HTTPException(403, "audit writes only from localhost")
    return await audit_writer.write(event)
```

External writers cannot bypass.

---

## `plans` table

(Already specified in `approval_flow.md`. Referenced here for completeness.)

```sql
CREATE TABLE plans (
  plan_id          UUID PRIMARY KEY,
  situation_id     UUID NOT NULL REFERENCES situations(id),
  agent            TEXT NOT NULL,
  intent           TEXT NOT NULL,
  params           JSONB NOT NULL,
  rationale        TEXT NOT NULL,
  confidence       TEXT NOT NULL,
  safety_result    JSONB NOT NULL,
  rendered_commands JSONB NOT NULL,
  vendor           TEXT NOT NULL,
  device           TEXT NOT NULL,
  state            TEXT NOT NULL,
  approval_token   TEXT,
  approver_user_id UUID REFERENCES users(id),
  approval_reason  TEXT,
  created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
  expires_at       TIMESTAMPTZ NOT NULL,
  executed_at      TIMESTAMPTZ,
  confirmation_result JSONB,
  predecessor_plan_id UUID
);
```

---

## `counter_history`

Twin's view of historical counters, separate from `raw_telemetry` (which is sim's raw stream). Used by forecasting tools.

```sql
CREATE TABLE counter_history (
  device       TEXT NOT NULL,
  metric_name  TEXT NOT NULL,
  recorded_at  TIMESTAMPTZ NOT NULL,
  value        DOUBLE PRECISION,
  labels       JSONB,
  PRIMARY KEY (device, metric_name, recorded_at)
) PARTITION BY RANGE (recorded_at);

CREATE INDEX idx_counter_history_dt ON counter_history(device, recorded_at DESC);
```

Daily partitioned. Retention 90 days.

---

## `agent_runs`

Each agent invocation. Distinct from audit events — used for the Agents tab in UI.

```sql
CREATE TABLE agent_runs (
  id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  agent           TEXT NOT NULL,
  situation_id    UUID,
  trigger         JSONB,
  started_at      TIMESTAMPTZ NOT NULL,
  ended_at        TIMESTAMPTZ,
  outcome         TEXT,
  llm_token_prompt INTEGER,
  llm_token_completion INTEGER,
  tool_call_count INTEGER,
  error_message   TEXT
);

CREATE INDEX idx_agent_runs_agent ON agent_runs(agent, started_at DESC);
CREATE INDEX idx_agent_runs_situation ON agent_runs(situation_id);
```

---

## `topology_versions`

Tracks topology regenerations. Used for replay tests.

```sql
CREATE TABLE topology_versions (
  id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  seed          INTEGER NOT NULL,
  profile       TEXT NOT NULL,
  generated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
  device_count  INTEGER,
  link_count    INTEGER,
  customer_count INTEGER,
  service_count INTEGER,
  manifest_hash TEXT NOT NULL
);
```

---

## Indexes summary (additions only)

| Table | Index | Purpose |
|---|---|---|
| `idempotency_cache` | `(expires_at)` | Sweeper |
| `devices` | `(site)`, `(vendor)`, `(role)` | Filter queries |
| `links` | `(device_a)`, `(device_b)`, `(link_type)` | Neighbour lookups |
| `plans` | `(state)`, `(situation_id)` | UI queries |
| `counter_history` | `(device, recorded_at DESC)` | Time-series scans |
| `agent_runs` | `(agent, started_at DESC)`, `(situation_id)` | Dashboard |

---

## Migration order

Alembic versions including these additions:

```
007_idempotency_cache.py
008_topology_postgres_mirror.py
009_plans_table.py
010_counter_history.py
011_agent_runs.py
012_topology_versions.py
```

`007` and above applied after the core schema in `data_model.md`.
