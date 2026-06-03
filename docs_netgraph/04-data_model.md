# Data Model

Node/edge/graph data structures and schemas.

Stores: Postgres + Neo4j + SQLite + filesystem (wiki).

---

## Postgres schema

Relational data, telemetry partitions, embeddings.

### tenants

Single-row table reserved for future multi-tenant work.

```sql
CREATE TABLE tenants (
  id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  name        TEXT NOT NULL,
  created_at  TIMESTAMPTZ DEFAULT now()
);
```

### users (operator accounts)

```sql
CREATE TABLE users (
  id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id   UUID REFERENCES tenants(id),
  username    TEXT UNIQUE NOT NULL,
  role        TEXT CHECK (role IN ('operator', 'auditor', 'admin')),
  created_at  TIMESTAMPTZ DEFAULT now()
);
```

### situations

The central state machine.

```sql
CREATE TABLE situations (
  id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id         UUID REFERENCES tenants(id),
  status            TEXT CHECK (status IN ('NEW','ENRICHING','PROMOTED','AWAITING_APPROVAL','APPROVED','EXECUTING','CLOSED','ESCALATED')),
  severity          TEXT CHECK (severity IN ('critical','high','medium','low')),
  headline_alarm    TEXT,
  primary_device    TEXT,
  primary_interface TEXT,
  alarm_count       INTEGER DEFAULT 0,
  affected_layer    TEXT,
  detected_at       TIMESTAMPTZ NOT NULL,
  promoted_at       TIMESTAMPTZ,
  closed_at         TIMESTAMPTZ,
  confidence        TEXT CHECK (confidence IN ('HIGH','MEDIUM','LOW')),
  verdict           TEXT CHECK (verdict IN ('MATCH','PARTIAL_MATCH','MISMATCH','UNVERIFIED','HUMAN_APPROVED')),
  promotion_history JSONB,
  evidence          JSONB,
  metadata          JSONB
);

CREATE INDEX idx_situations_status ON situations(status);
CREATE INDEX idx_situations_detected ON situations(detected_at DESC);
```

### raw_alarms

Pre-correlation alarms. Daily partitioned.

```sql
CREATE TABLE raw_alarms (
  id           UUID DEFAULT gen_random_uuid(),
  tenant_id    UUID,
  device       TEXT NOT NULL,
  interface    TEXT,
  alarm_type   TEXT NOT NULL,
  severity     TEXT,
  primacy      INTEGER,
  raw_payload  JSONB,
  detected_at  TIMESTAMPTZ NOT NULL,
  situation_id UUID,
  PRIMARY KEY (id, detected_at)
) PARTITION BY RANGE (detected_at);
```

### raw_telemetry

Continuous counter/metric stream. Daily partitioned for retention.

```sql
CREATE TABLE raw_telemetry (
  device        TEXT NOT NULL,
  metric_name   TEXT NOT NULL,
  metric_value  DOUBLE PRECISION,
  recorded_at   TIMESTAMPTZ NOT NULL,
  labels        JSONB,
  PRIMARY KEY (device, metric_name, recorded_at)
) PARTITION BY RANGE (recorded_at);

CREATE INDEX idx_telemetry_device_time ON raw_telemetry(device, recorded_at DESC);
```

### customers (BSS)

```sql
CREATE TABLE customers (
  id                     TEXT PRIMARY KEY,
  name                   TEXT NOT NULL,
  region                 TEXT,
  language               TEXT CHECK (language IN ('en','fr','de','es','ja','zh','pt')),
  sla_tier               TEXT CHECK (sla_tier IN ('gold','silver','bronze')),
  contact_methods        JSONB,
  contract_state         TEXT,
  contract_monthly_eur   NUMERIC(10, 2) NOT NULL,  -- per 01-bss_generator.md and revenue_at_risk() in 05-safety_constraints.md
  current_nps            INTEGER,
  metadata               JSONB
);
```

### services (BSS)

```sql
CREATE TABLE services (
  id                  TEXT PRIMARY KEY,
  customer_id         TEXT REFERENCES customers(id),
  service_type        TEXT,
  primary_path        TEXT[],
  backup_path         TEXT[],
  sla_target_avail    DOUBLE PRECISION,
  current_sla_state   TEXT,
  bandwidth_gbps      DOUBLE PRECISION,
  metadata            JSONB
);
```

### tickets (TMF-676)

```sql
CREATE TABLE tickets (
  id           TEXT PRIMARY KEY,
  customer_id  TEXT REFERENCES customers(id),
  situation_id UUID REFERENCES situations(id),
  status       TEXT,
  priority     TEXT,
  opened_at    TIMESTAMPTZ DEFAULT now(),
  closed_at    TIMESTAMPTZ,
  notes        JSONB
);
```

### notifications

Customer Ops Agent output.

```sql
CREATE TABLE notifications (
  id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  customer_id  TEXT REFERENCES customers(id),
  situation_id UUID REFERENCES situations(id),
  channel      TEXT CHECK (channel IN ('sms','email','voice')),
  template     TEXT,
  payload      JSONB,
  sent_at      TIMESTAMPTZ DEFAULT now(),
  delivered_at TIMESTAMPTZ,
  ack_at       TIMESTAMPTZ,
  status       TEXT
);
```

### napi_actions

Every NAPI command set executed.

```sql
CREATE TABLE napi_actions (
  id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  situation_id        UUID REFERENCES situations(id),
  device              TEXT NOT NULL,
  vendor              TEXT,
  protocol            TEXT,
  intent              TEXT,
  commands            JSONB,
  snapshot_before_id  UUID,
  graded_status       TEXT,
  graded_reason       TEXT,
  approved_by         UUID REFERENCES users(id),
  approved_at         TIMESTAMPTZ,
  executed_at         TIMESTAMPTZ,
  result              JSONB,
  rollback_at         TIMESTAMPTZ
);
```

### napi_snapshots

Config backups before NAPI writes.

```sql
CREATE TABLE napi_snapshots (
  id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  device        TEXT NOT NULL,
  vendor        TEXT,
  config_json   JSONB,
  captured_at   TIMESTAMPTZ DEFAULT now()
);
```

### llm_traces

Every LLM call.

```sql
CREATE TABLE llm_traces (
  id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  situation_id    UUID REFERENCES situations(id),
  agent           TEXT,
  prompt          TEXT,
  response        TEXT,
  tool_calls      JSONB,
  prompt_tokens   INTEGER,
  completion_tokens INTEGER,
  called_at       TIMESTAMPTZ DEFAULT now(),
  latency_ms      INTEGER,
  prompt_version  TEXT
);
```

### maintenance_windows

Operator-scheduled windows; safety gate consults these.

```sql
CREATE TABLE maintenance_windows (
  id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  device_glob TEXT,
  starts_at   TIMESTAMPTZ NOT NULL,
  ends_at     TIMESTAMPTZ NOT NULL,
  reason      TEXT,
  created_by  UUID REFERENCES users(id)
);
```

### wiki_embeddings (pgvector)

```sql
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE wiki_embeddings (
  page_id      TEXT PRIMARY KEY,
  page_path    TEXT NOT NULL,
  page_kind    TEXT CHECK (page_kind IN ('node','situation','pattern','fault','vendor','customer','runbook')),
  page_title   TEXT,
  content_hash TEXT,
  embedding    VECTOR(768),
  metadata     JSONB,
  updated_at   TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX idx_wiki_embedding ON wiki_embeddings USING ivfflat (embedding vector_cosine_ops);
```

Embeddings produced by T-VEC. 768-dim.

### rag_documents (pgvector)

Reference docs (runbooks, RFCs, vendor manuals) embedded for retrieval.

```sql
CREATE TABLE rag_documents (
  id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  source_type  TEXT CHECK (source_type IN ('runbook','rfc','vendor_doc','sop','cve')),
  source_path  TEXT,
  title        TEXT,
  chunk_index  INTEGER,
  content      TEXT,
  embedding    VECTOR(768),
  metadata     JSONB
);

CREATE INDEX idx_rag_embedding ON rag_documents USING ivfflat (embedding vector_cosine_ops);
```

### scenarios (Network Planning Agent)

Saved what-if scenarios.

```sql
CREATE TABLE scenarios (
  id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  name        TEXT,
  mutation    JSONB,
  outcome     JSONB,
  created_by  UUID REFERENCES users(id),
  created_at  TIMESTAMPTZ DEFAULT now()
);
```

---

## Neo4j schema

Graph store for topology + services + customers.

### Node labels

**Device**
```cypher
CREATE (d:Device {
  hostname:        STRING,    // primary identifier
  id:              STRING,
  site:            STRING,
  region:          STRING,
  vendor:          STRING,
  role:            STRING,    // P, PE, CE, RR, AGG_SW, ROADM, AMF, SMF, UPF, ...
  device_type:     STRING,    // same as role, retained for backwards-compat
  os_version:      STRING,
  oper_status:     STRING,    // UP, DOWN, DEGRADED
  admin_status:    STRING,
  bgp_session_status:  STRING,
  bgp_last_updated:    TIMESTAMP,
  oper_status_last_updated: TIMESTAMP,
  management_ip:   STRING,
  loopback_ip:     STRING,
  loopback_ipv6:   STRING,
  bgp_as:          INTEGER,
  tier:            STRING,    // 1, 2, 5g_core, branch
  category:        STRING,
  anomaly_score:   FLOAT,
  weather_zone:    STRING,
  coverage_class:  STRING
});
```

**Site**
```cypher
CREATE (s:Site {
  id:              STRING,
  name:            STRING,
  city:            STRING,
  country:         STRING,
  region:          STRING,
  latitude:        FLOAT,
  longitude:       FLOAT,
  weather_zone:    STRING,
  coverage_class:  STRING,
  tier:            STRING
});
```

**Customer**
```cypher
CREATE (c:Customer {
  id:           STRING,
  name:         STRING,
  sla_tier:     STRING,
  region:       STRING,
  language:     STRING
});
```

**Service**
```cypher
CREATE (sv:Service {
  id:             STRING,
  service_type:   STRING,
  bandwidth_gbps: FLOAT,
  sla_target:     FLOAT,
  current_state:  STRING
});
```

**Link** — modelled as a relationship, not a node

### Relationships

```cypher
(:Device)-[:LOCATED_AT]->(:Site)
(:Device)-[:CONNECTED_TO {
  link_type:        STRING,   // backbone, metro, optical, ibgp_rr, 5g_n3, ...
  local_interface:  STRING,
  remote_interface: STRING,
  ip_a:             STRING,
  ip_b:             STRING,
  bandwidth_gbps:   FLOAT,
  utilization_pct:  FLOAT,
  isis_metric:      INTEGER,
  ospf_cost:        INTEGER,
  oper_status:      STRING
}]->(:Device)
(:Customer)-[:SUBSCRIBES_TO]->(:Service)
(:Service)-[:RUNS_ON]->(:Device)
(:Service)-[:PRIMARY_PATH]->(:Device)
(:Service)-[:BACKUP_PATH]->(:Device)
```

### Constraints

```cypher
CREATE CONSTRAINT device_hostname IF NOT EXISTS FOR (d:Device) REQUIRE d.hostname IS UNIQUE;
CREATE CONSTRAINT site_id IF NOT EXISTS FOR (s:Site) REQUIRE s.id IS UNIQUE;
CREATE CONSTRAINT customer_id IF NOT EXISTS FOR (c:Customer) REQUIRE c.id IS UNIQUE;
CREATE CONSTRAINT service_id IF NOT EXISTS FOR (sv:Service) REQUIRE sv.id IS UNIQUE;
```

### Indexes

```cypher
CREATE INDEX device_role IF NOT EXISTS FOR (d:Device) ON (d.role);
CREATE INDEX device_site IF NOT EXISTS FOR (d:Device) ON (d.site);
CREATE INDEX device_vendor IF NOT EXISTS FOR (d:Device) ON (d.vendor);
CREATE INDEX device_oper IF NOT EXISTS FOR (d:Device) ON (d.oper_status);
```

### Property ban

Devices in Neo4j must NEVER store: `fault_id`, `fault_label`, `is_faulty`, `active_fault`. Only operational state observable from telemetry.

---

## SQLite audit schema

Single file `data/audit.db`. Hash-chained.

```sql
CREATE TABLE audit_chain (
  seq           INTEGER PRIMARY KEY AUTOINCREMENT,
  prev_hash     TEXT NOT NULL,
  event_type    TEXT NOT NULL,
  situation_id  TEXT,             -- UUID stored as TEXT (SQLite has no native UUID type);
                                  -- must match Postgres situations.id UUID format
  agent         TEXT,
  actor         TEXT,
  payload       TEXT NOT NULL,    -- JSON
  recorded_at   TEXT NOT NULL,    -- ISO 8601
  this_hash     TEXT NOT NULL
);

CREATE INDEX idx_audit_situation ON audit_chain(situation_id);
CREATE INDEX idx_audit_event_type ON audit_chain(event_type);
CREATE INDEX idx_audit_recorded_at ON audit_chain(recorded_at);
```

### Hash construction

```
this_hash = sha256(prev_hash || seq || event_type || situation_id || agent || actor || payload || recorded_at)
```

First row uses `prev_hash = '0' * 64` (genesis).

### Event types

| Type | Emitted when |
|---|---|
| `SITUATION_NEW` | First alarm correlates into a Situation |
| `SITUATION_PROMOTED` | Situation transitions to PROMOTED |
| `LLM_CALL` | Any agent calls the LLM |
| `TOOL_CALL` | Agent executes a tool |
| `DIAGNOSIS_EMITTED` | Troubleshooting Agent produces diagnosis |
| `PLAN_PROPOSED` | Plan generated |
| `SAFETY_CHECK` | SHACL gate evaluated |
| `APPROVAL_REQUESTED` | Plan presented to operator |
| `APPROVAL_GRANTED` | Operator approves |
| `APPROVAL_DENIED` | Operator denies |
| `NAPI_RENDERED` | Commands generated by NAPI |
| `NAPI_GRADED` | Sim grader evaluated commands |
| `NAPI_EXECUTED` | Commands applied |
| `TWIN_RECONVERGED` | Confirmation poll succeeded |
| `ROLLBACK` | Reversal triggered |
| `NOTIFICATION_SENT` | Customer notification dispatched |
| `SITUATION_CLOSED` | Situation closes |
| `SITUATION_ESCALATED` | Operator escalates |
| `WIKI_PROMOTED` | Wiki entry created |
| `AGENT_PREDICTION` | Alarm Prediction / Capacity output |

---

## Wiki schema (filesystem + markdown)

Files live in `wiki/` directory, git-versioned. Embedded in pgvector for retrieval.

### Directory layout

```
wiki/
├── index.md
├── log.md
├── nodes/
│   └── <hostname>.md
├── situations/
│   └── <date>_<slug>.md
├── patterns/
│   └── <pattern_slug>.md
├── faults/
│   └── <fault_id>.md
├── vendors/
│   └── <vendor_id>.md
├── customers/
│   └── <customer_id>.md
├── runbooks/
│   └── <slug>.md
└── meta/
    ├── schema.md
    ├── lint-rules.md
    └── failures-log.md
```

### Page frontmatter (YAML)

Every page starts with frontmatter:

```yaml
---
type: situation                    # node | situation | pattern | fault | vendor | customer | runbook
status: CLOSED                     # for situations
confidence_at_close: HIGH
verdict: MATCH
tier: provisional                  # provisional | verified | golden — for patterns
linked_nodes: ["FRA-P-01", "MUC-P-01"]
linked_situations: []
fault_type: fiber-cut
vendor_mix: [nokia_sros, cisco_iosxr]
created_at: 2026-05-27T03:24:00Z
updated_at: 2026-05-27T04:15:00Z
reconfirmation_count: 0
decay_score: 0.0
human_approved: false
---
```

### Index file structure

```markdown
# Wiki Index

## Recent situations
- 2026-05-27_fra-p-01_fiber-cut — Physical, HIGH confidence

## Patterns
- fiber-cut-tier1-backbone (verified, 3 cases)
- bgp-flap-route-churn (provisional, 1 case)

## Nodes (active)
- FRA-P-01
- MUC-P-01

## Faults
- fiber-cut
- bgp-flap
- transceiver-degraded
```

LLM maintains this on every promotion.

### Log file structure

```markdown
## [2026-05-27T03:24:00Z] ingest | sit_abc123 fiber-cut at FRA-P-01
## [2026-05-27T03:24:47Z] resolved | sit_abc123 traffic_failover, twin reconverged
## [2026-05-27T03:25:00Z] promoted | situations/2026-05-27_fra-p-01_fiber-cut.md
## [2026-05-27T03:25:02Z] linked  | nodes/FRA-P-01.md, patterns/fiber-cut-tier1-backbone.md
```

Append-only. Parseable by simple line scan.

---

## Schema versioning

| Store | Migration tool |
|---|---|
| Postgres | Alembic |
| Neo4j | Custom migration scripts in `migrations/neo4j/` |
| SQLite (audit) | Manual schema version table; in practice, append-only — no schema migrations |
| Wiki | No schema migrations — markdown is forgiving; meta/schema.md is the contract |

---

## Data retention

| Store | Retention |
|---|---|
| `situations` | Indefinite |
| `raw_alarms` | 30 days (partitions dropped) |
| `raw_telemetry` | 30 days |
| `llm_traces` | 90 days |
| `napi_actions` | Indefinite |
| `napi_snapshots` | 30 days |
| `notifications` | Indefinite |
| `audit_chain` | Indefinite (never deleted) |
| `wiki_*` | Indefinite (git history) |
