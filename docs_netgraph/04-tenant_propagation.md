# Tenant Propagation

How `tenant_id` flows through every request, every persisted row, and every cross-process call. For v1 the system runs single-tenant — but the propagation contract is wired everywhere so multi-tenant is a configuration switch later, not a refactor.

---

## Tenant model

Each tenant is a logical isolation boundary:

```sql
CREATE TABLE tenants (
  id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  name        TEXT NOT NULL,
  display_name TEXT,
  created_at  TIMESTAMPTZ DEFAULT now(),
  status      TEXT CHECK (status IN ('active','suspended','archived')) DEFAULT 'active',
  metadata    JSONB
);
```

V1 ships with a single seeded row:

```sql
INSERT INTO tenants (id, name, display_name) VALUES
  ('00000000-0000-0000-0000-000000000001', 'default', 'Default Tenant');
```

All v1 operations use `tenant_id = 00000000-0000-0000-0000-000000000001`.

---

## Where `tenant_id` lives

### Database columns

Every operational table includes `tenant_id`:

| Table | Has `tenant_id` |
|---|---|
| `tenants` | (is the table) |
| `users` | ✓ |
| `situations` | ✓ |
| `raw_alarms` | ✓ |
| `raw_telemetry` | ✓ |
| `customers` | ✓ |
| `services` | ✓ |
| `tickets` | ✓ |
| `notifications` | ✓ |
| `napi_actions` | ✓ |
| `napi_snapshots` | ✓ |
| `plans` | ✓ |
| `llm_traces` | ✓ |
| `maintenance_windows` | ✓ |
| `agent_runs` | ✓ |
| `counter_history` | ✓ |
| `wiki_embeddings` | ✓ |
| `rag_documents` | ✓ |
| `idempotency_cache` | ✓ |
| `audit_chain` (SQLite) | ✓ |
| `topology_versions` | ✓ |
| `devices` | ✓ |
| `sites` | (cross-tenant — see "shared resources" below) |
| `links` | ✓ (inherits from devices) |

Every column declared as:

```sql
tenant_id UUID NOT NULL REFERENCES tenants(id) DEFAULT '00000000-0000-0000-0000-000000000001'
```

Indexed wherever it's used in WHERE clauses (which is everywhere).

### Neo4j

Every node and relationship carries `tenant_id` as a property:

```cypher
(:Device {hostname: ..., tenant_id: "00000000-..."})
[:CONNECTED_TO {tenant_id: "00000000-..."}]
```

Every Cypher query in twin code filters by tenant:

```cypher
MATCH (d:Device {hostname: $hostname, tenant_id: $tenant_id})
RETURN d
```

Constraint at startup:

```cypher
CREATE INDEX device_tenant IF NOT EXISTS FOR (d:Device) ON (d.tenant_id);
```

### Wiki filesystem

Wiki pages live under `wiki/<tenant_id>/...`. V1 ships everything under `wiki/default/`. The Wiki Maintainer Agent computes paths from the situation's `tenant_id`:

```python
def situation_page_path(sit):
    return f"wiki/{sit.tenant_id}/situations/{sit.detected_at.date()}_{slugify(sit.headline)}.md"
```

For v1 this is `wiki/default/...`. Multi-tenant just changes the directory.

`wiki/<tenant>/` is each tenant's submodule. V1: one submodule `wiki/default/`.

---

## Where `tenant_id` flows

### HTTP requests

Every inter-service HTTP request includes:

```
X-Tenant-Id: <uuid>
X-Inter-Service-Key: <shared>
```

Middleware in every FastAPI process:

```python
@app.middleware("http")
async def tenant_context_middleware(request, call_next):
    if request.url.path in PUBLIC_PATHS:
        return await call_next(request)

    tenant_id = request.headers.get("X-Tenant-Id")
    if not tenant_id:
        return JSONResponse({"error": "tenant_required"}, status_code=400)

    try:
        tenant_uuid = UUID(tenant_id)
    except ValueError:
        return JSONResponse({"error": "invalid_tenant"}, status_code=400)

    # Verify tenant exists and is active
    tenant = await db.fetch_one("SELECT * FROM tenants WHERE id=$1 AND status='active'", tenant_uuid)
    if not tenant:
        return JSONResponse({"error": "unknown_tenant"}, status_code=403)

    # Bind tenant to request state for downstream handlers
    request.state.tenant_id = tenant_uuid
    return await call_next(request)
```

Public paths exempted (`/health`, `/ready`, `/metrics`).

### WebSocket connections

WebSocket query param `?tenant_id=<uuid>` on connect. Server validates before upgrade.

### Event bus

In-process event payloads carry `tenant_id`:

```python
@dataclass
class Event:
    topic: str
    payload: dict
    tenant_id: UUID
    published_at: datetime
```

Each agent's handler signature receives the full event including tenant_id. Tenant flows into every downstream operation.

### LangGraph agent state

```python
class AgentState(TypedDict):
    tenant_id: UUID
    situation: dict
    # ...
```

Every tool call constructed within the agent injects tenant_id implicitly:

```python
async def twin_get_neighbors(state, hostname, depth=1):
    return await twin_client.neighbors(
        tenant_id=state["tenant_id"],
        hostname=hostname,
        depth=depth
    )
```

### LLM prompts

`tenant_id` is **NOT** included in LLM prompts. The model doesn't need it; reasoning is tenant-scoped via the data fed in. This avoids accidental cross-tenant leakage in prompt logs.

`llm_traces.tenant_id` is set from the agent state at trace-write time.

### NAPI execution

`plans.tenant_id` set at create. NAPI verifies on execute that:

1. `plan.tenant_id == request.tenant_id` (request tenant matches plan)
2. `plan.device.tenant_id == plan.tenant_id` (device belongs to same tenant)

Cross-tenant execution: 403.

### Audit chain

Audit events carry `tenant_id`. Verifier can filter:

```sql
SELECT * FROM audit_chain WHERE tenant_id = $1 ORDER BY seq ASC
```

For v1, all rows have the same tenant_id — query equivalent to no filter.

### Wiki retrieval

`POST /wiki/retrieve` requires `X-Tenant-Id`. pgvector query filters:

```sql
SELECT page_path, embedding <=> $2 AS distance
FROM wiki_embeddings
WHERE tenant_id = $1
  AND page_kind IN ('situation', 'pattern')
ORDER BY distance ASC LIMIT $3
```

A tenant never retrieves another tenant's wiki content.

### RAG retrieval

Same pattern. `rag_documents.tenant_id` set at ingest.

**Exception**: tenant-neutral reference docs (RFCs, public CVEs) can be marked `tenant_id = NULL` to be visible across all tenants. The retrieval query:

```sql
WHERE (tenant_id = $1 OR tenant_id IS NULL)
```

Operator decides per-document whether it's tenant-scoped or shared.

### BSS / CRM

Customers belong to one tenant. Notifications, tickets, services all inherit. No cross-tenant operations supported.

---

## Shared (cross-tenant) resources

Some data is naturally shared:

| Resource | Reason for sharing |
|---|---|
| `sites` (geographic) | A site is a physical place; doesn't belong to one tenant |
| Vendor templates (`napi/templates/*.yaml`) | Vendor knowledge is universal |
| Fault catalogue (`data/fault_catalogue.json`) | Fault definitions are global |
| Safety constraints (`napi/safety/constraints.yaml`) | Policy is platform-wide |
| RFCs in RAG (with `tenant_id IS NULL`) | Public knowledge |
| CVE advisories | Public |

Devices ARE per-tenant (different tenants run different virtual fleets). But they reference shared sites by `site_id`.

---

## Cross-process tenant flow

```
UI (browser cookie has tenant_id) 
  ↓ HTTP header X-Tenant-Id
Agents process
  ↓ HTTP header X-Tenant-Id to Twin, NAPI, etc.
Twin/NAPI/Ingest
  ↓ Database query: WHERE tenant_id = $1
Result returned scoped to tenant
```

Sim is a slight special case: faults can be injected by an operator for a specific tenant's devices. The injection request includes `tenant_id`; sim looks up the target device's tenant and verifies match.

---

## Default tenant for sim-only deployments

For single-user development:

```bash
# .env
DEFAULT_TENANT_ID=00000000-0000-0000-0000-000000000001
SINGLE_TENANT_MODE=true
```

When `SINGLE_TENANT_MODE=true`:

- Middleware auto-injects `X-Tenant-Id` if missing
- UI doesn't require tenant selection
- Audit and retrieval queries still filter (no shortcut)

For multi-tenant mode (deferred):

- UI shows tenant selector at login
- User can be member of multiple tenants (`user_tenant_memberships` table)
- Session token includes selected tenant
- Switching tenants requires re-login

---

## Tenant-scoped operator authorisation

`users.tenant_id` is the user's home tenant. For multi-tenant, the `user_tenant_memberships` join table:

```sql
CREATE TABLE user_tenant_memberships (
  user_id    UUID REFERENCES users(id),
  tenant_id  UUID REFERENCES tenants(id),
  role       TEXT CHECK (role IN ('operator','auditor','admin')),
  PRIMARY KEY (user_id, tenant_id)
);
```

V1 doesn't need this — single tenant. Schema present for forward compatibility.

---

## Row-level security (RLS) — deferred

Postgres supports RLS:

```sql
ALTER TABLE situations ENABLE ROW LEVEL SECURITY;

CREATE POLICY situations_tenant_isolation ON situations
USING (tenant_id = current_setting('app.current_tenant')::uuid);
```

V1 enforces tenant filtering at the application layer (in queries). RLS would add a defence-in-depth layer.

Deferred to multi-tenant rollout per ADR.

---

## Migration

```python
# migrations/postgres/013_tenant_id_columns.py

def upgrade():
    # All operational tables get tenant_id column
    for table in ALL_TENANT_TABLES:
        op.add_column(table, sa.Column('tenant_id', UUID(), nullable=False,
                                       server_default='00000000-0000-0000-0000-000000000001'))
        op.create_foreign_key(f'fk_{table}_tenant', table, 'tenants', ['tenant_id'], ['id'])
        op.create_index(f'idx_{table}_tenant', table, ['tenant_id'])
```

Applied as part of initial schema (Iteration 0 scaffold).

---

## Testing tenant isolation

For each operational endpoint:

```python
def test_endpoint_tenant_isolation(endpoint):
    create_tenant("tenant_a")
    create_tenant("tenant_b")
    insert_data_for_tenant("tenant_a")

    # Query as tenant_a
    response = client.get(endpoint, headers={"X-Tenant-Id": "tenant_a_uuid"})
    assert tenant_a_data in response.json()

    # Query as tenant_b
    response = client.get(endpoint, headers={"X-Tenant-Id": "tenant_b_uuid"})
    assert tenant_a_data not in response.json()
```

Parametrized over every read endpoint. Required for any PR touching tenant-scoped tables.

Write endpoints tested analogously — writes from tenant_a never appear in tenant_b queries.

---

## Audit cross-tenant attempts

If a request attempts to access another tenant's data:

```python
if requested_resource.tenant_id != request.state.tenant_id:
    audit.write(CROSS_TENANT_ACCESS_DENIED,
                user=current_user.id,
                requested_tenant=requested_resource.tenant_id,
                actor_tenant=request.state.tenant_id)
    raise HTTPException(403, "cross_tenant_access_denied")
```

This event is high-severity and surfaced in operator UI alerts.

---

## Backup / restore

Per-tenant backup:

```bash
python scripts/backup.py --tenant 00000000-... --output tenant-backup.tgz
```

Captures Postgres rows, Neo4j subgraph (`MATCH (n {tenant_id: $tenant})`), wiki submodule, audit rows filtered by tenant.

Restore tested for round-trip: backup A → restore to fresh instance → verify identical content for that tenant.

---

## Tenant lifecycle

Operations supported per tenant:

| Operation | Endpoint | Effect |
|---|---|---|
| Create | `POST /admin/tenants` | Adds row + bootstraps default wiki submodule |
| Suspend | `PATCH /admin/tenants/{id}` body `{status: "suspended"}` | Blocks all auth for that tenant |
| Archive | `PATCH /admin/tenants/{id}` body `{status: "archived"}` | Suspends + marks for retention review |
| Delete | (Not supported in v1; data archived only) | — |

Admin endpoints require global admin role; not per-tenant.

---

## Out-of-scope for v1

- Cross-tenant analytics
- Tenant resource quotas (CPU, LLM tokens, audit storage)
- Tenant-specific theming in UI
- Federated identity per tenant
- Per-tenant LLM provider configuration

These appear in the multi-tenant rollout ADR when the time comes.

---

## V1 simplification — what actually runs

In v1 single-tenant mode:

- One tenant row: `00000000-0000-0000-0000-000000000001` ("default")
- All tables have `tenant_id` column but always the same value
- Middleware accepts missing `X-Tenant-Id` and auto-fills the default
- UI doesn't render a tenant picker
- Wiki lives at `wiki/default/`
- All Cypher queries use the constant tenant

The propagation pattern is established. Activating multi-tenant later requires:

1. Insert additional `tenants` rows
2. Set `SINGLE_TENANT_MODE=false`
3. Build the tenant picker into UI
4. Enable RLS policies in Postgres

No code refactor.
