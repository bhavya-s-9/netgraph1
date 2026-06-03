# Transport Contracts

How telemetry flows from Sim into Ingest, and how live state flows from Ingest into Twin. Defines the wire protocols, ports, push/pull direction, and authentication for every inter-process link.

---

## Topology

```
Sim (8001)
  ├── HTTP push   ──→  Ingest /ingest/*   (port 8002)
  ├── SNMP trap UDP   ──→  Sim trap forwarder ──→ Ingest /ingest/snmp
  ├── Syslog UDP/TCP  ──→  Sim syslog forwarder ──→ Ingest /ingest/syslog
  └── gNMI gRPC server (port 50051)  ←── Ingest (gNMI subscriber pulls)

Ingest (8002)
  ├── HTTP POST   ──→  Twin /twin/sync         (oper-status, BGP state)
  └── HTTP POST   ──→  Twin /twin/historian    (counter samples)

Twin (8003)
  └── WebSocket   ──→  UI                       (state-change events)

Ingest, Agents, NAPI
  └── WebSocket per process   ──→  UI           (situation, agent, napi events)
```

---

## Decision: push vs pull per stream

| Stream | Direction | Transport | Reason |
|---|---|---|---|
| Syslog | Sim pushes | UDP 514 → local forwarder → HTTP POST | Real-world syslog is push; forwarder converts UDP to ingestion-friendly HTTP |
| SNMP traps | Sim pushes | UDP 162 → local forwarder → HTTP POST | Same model as syslog |
| gNMI streaming | Ingest pulls | gRPC subscribe | Real gNMI is subscription-based; matches OpenConfig semantics |
| Counter samples (low-rate) | Sim pushes | HTTP POST batch | High-volume; HTTP batching simpler than gRPC for sim-internal generation |
| Topology snapshot | Twin pulls at startup | HTTP GET | One-time bootstrap |
| Oper-state change | Ingest pushes | HTTP POST | Single-writer simplicity |
| UI live events | All processes push | WebSocket | Per-tab subscriptions |

---

## Sim → Ingest: syslog

Sim emits real-format syslog over UDP 514. A small forwarder inside Sim's process listens on `127.0.0.1:514` (configurable) and forwards each line as HTTP POST.

**Wire format on UDP**: RFC 5424 / RFC 3164 per vendor (see `vendor_specs.md`).

**Forwarder behaviour**:

```
listen UDP 514 (or SIM_SYSLOG_UDP_PORT)
read datagram → line
batch up to 100 lines or 100ms whichever first
POST http://localhost:8002/ingest/syslog
  Body: { "lines": [str, ...], "received_at": iso8601 }
```

**Ingest endpoint**:

```
POST /ingest/syslog
Headers:
  X-Inter-Service-Key: <shared>
Body:
  { "lines": [str, ...], "received_at": "..." }
Response: 202 Accepted
```

If forwarder cannot reach Ingest, lines buffered to disk (`data/sim_outbox/syslog_*.jsonl`), retried with exponential backoff (1s, 2s, 4s, max 30s).

---

## Sim → Ingest: SNMP traps

Sim emits via `pysnmp` to `127.0.0.1:162`. Local forwarder converts:

```
listen UDP 162
decode trap PDU → {oid, varbinds, source_ip}
resolve source_ip → hostname via topology
POST http://localhost:8002/ingest/snmp
  Body: {
    "trap_oid": "1.3.6.1.6.3.1.1.5.3",
    "varbinds": { "ifIndex": 12, "ifAdminStatus": 2, ... },
    "source_hostname": "PE-FRA-03",
    "received_at": iso8601
  }
```

Trap decoding uses real MIB definitions vendored under `src/sim/mibs/`.

---

## Sim → Ingest: counter samples

High-volume counter stream. Posted in batches:

```
POST /ingest/telemetry
Body:
  {
    "samples": [
      { "device": "PE-FRA-03", "metric": "cpu_pct", "value": 32.1, "ts": "..." },
      { "device": "PE-FRA-03", "metric": "interface_in_bps", "value": 1.2e9, "ts": "...", "labels": {"interface": "Gig0/0/1"} },
      ...
    ]
  }
Batch cadence: every 10 seconds or 5000 samples whichever first.
Response: 202 Accepted
```

Ingest writes directly to `raw_telemetry` table.

---

## Sim → Ingest: gNMI

Sim runs an OpenConfig-compatible gNMI server on `127.0.0.1:50051`. Insecure channel (localhost-only).

**Supported paths**: those listed in `vendor_specs.md`.

**Subscribe modes**:

- `STREAM SAMPLE` — periodic sampling, default 10s interval
- `STREAM ON_CHANGE` — change-triggered for state paths
- `ONCE` — snapshot query

**Ingest gNMI subscriber**:

```python
async def subscribe():
    async for update in gnmi_client.subscribe(paths=OPENCONFIG_PATH_SET, mode="STREAM"):
        await ingest_update(update)
```

Subscription list configured in `src/ingest/gnmi_subscriptions.yaml`. Default subscription on Ingest startup: all devices, all standard paths.

---

## Ingest → Twin: oper-status sync

When a Situation is `PROMOTED` and the headline alarm implies a state change:

```
POST http://localhost:8003/twin/sync
Headers:
  X-Inter-Service-Key: <shared>
  Idempotency-Key: <alarm_id>
Body:
  {
    "device": "PE-FRA-03",
    "property": "oper_status",        # or bgp_session_status, etc.
    "value": "DOWN",
    "observed_at": iso8601,
    "source_alarm_id": "alarm_xyz"
  }
Response: 200 OK
```

Idempotent on `(device, property, observed_at)`.

---

## Ingest → Twin: historian

Counter samples written to Twin's historian (separate from sim raw_telemetry — historian holds Twin's view used by forecasting):

```
POST http://localhost:8003/twin/historian/batch
Body:
  {
    "samples": [
      { "device": "...", "metric": "...", "value": ..., "ts": "..." },
      ...
    ]
  }
Cadence: every 60 seconds, batch of all unsent samples since last batch.
```

Twin persists into a `counter_history` Neo4j-adjacent Postgres table for fast time-series queries.

---

## Twin → UI: live state events

WebSocket at `ws://localhost:8003/twin/events`. Client subscribes; server pushes events as state changes occur.

```json
{ "event": "twin.state_changed",
  "ts": "...",
  "data": { "device": "PE-FRA-03", "property": "oper_status", "old": "UP", "new": "DOWN" } }
```

Auto-reconnect on client side with exponential backoff (1s, 2s, 4s, max 30s, jitter ±20%).

---

## Per-process WebSocket endpoints

| Process | Endpoint | Events |
|---|---|---|
| Sim | `ws://localhost:8001/sim/telemetry/stream` | Raw telemetry (dev debug) |
| Sim | `ws://localhost:8001/sim/cheat-channel` | Fault injection events (operator only) |
| Ingest | `ws://localhost:8002/situations/stream` | `situation.new`, `situation.promoted`, `situation.closed` |
| Twin | `ws://localhost:8003/twin/events` | `twin.state_changed` |
| NAPI | `ws://localhost:8004/napi/stream` | `napi.executing`, `napi.confirmed`, `napi.rollback` |
| Agents | `ws://localhost:8105/reasoning/stream` | `agent.started`, `agent.tool_call`, `agent.diagnosis`, `plan.*` (port shifted +100, see ADR-0016) |

---

## Authentication

All inter-service HTTP requires header:

```
X-Inter-Service-Key: <value from .env INTER_SERVICE_KEY>
```

Constant-time comparison server-side. Missing or wrong key → 401.

WebSocket auth: query parameter `?key=<INTER_SERVICE_KEY>` on connect (server validates before upgrade).

UI to backends: cookie session; cookies set on UI login. UI process holds the inter-service key in env, does not forward to browser.

---

## Reconnect backoff (any WebSocket)

```python
backoff_seconds = min(30, base * 2 ** attempt) * uniform(0.8, 1.2)
# base = 1.0, attempt resets on successful connect
```

Visual indicator in UI Health strip when any WebSocket is disconnected. Manual "Reconnect" button forces immediate retry.

---

## Buffering and durability

| Path | Buffer | Loss behaviour |
|---|---|---|
| Sim syslog forwarder → Ingest | Disk outbox, 1 GB cap | Drop-oldest with WARN log on cap |
| Sim SNMP forwarder → Ingest | Same | Same |
| Ingest → Twin sync | In-memory queue, 10000 entries | Drop-newest with ERROR log, surfaces in UI health |
| Ingest → Twin historian | In-memory queue, 100000 samples | Same |
| Agent → Plan persist | Postgres (no buffer; synchronous) | Operation fails, agent retries |
| Audit writes | Disk SQLite (synchronous) | Operation fails, caller retries |

---

## Port assignments

| Port | Service | Bind |
|---|---|---|
| 514/UDP | Sim syslog listener | 127.0.0.1 |
| 162/UDP | Sim SNMP trap listener | 127.0.0.1 |
| 50051/TCP | Sim gNMI server | 127.0.0.1 |
| 8001 | Sim HTTP | 127.0.0.1 |
| 8002 | Ingest HTTP | 127.0.0.1 |
| 8003 | Twin HTTP | 127.0.0.1 |
| 8004 | NAPI HTTP | 127.0.0.1 |
| 8105 | Agents HTTP (shifted +100 from doc-canonical 8005, see ADR-0016) | 127.0.0.1 |
| 8106 | Verdict Oracle HTTP (shifted +100 from doc-canonical 8006, see ADR-0016) | 127.0.0.1 |
| 3001 | Sim Console dev server (Vite) | 127.0.0.1 |
| 3030 | Operator Console dev server (Vite) | 127.0.0.1 |

All bound to localhost. No external interfaces.

CORS per backend:
- **Sim (8001)** allows only `http://localhost:3001` (the Sim Console). The operator origin is **rejected** — this is the network-layer enforcement of the zero-cheat boundary.
- **Ingest / Twin / NAPI / Agents** (8002, 8003, 8004, 8105 per ADR-0016) allow only `http://localhost:3030` (the Operator Console). Verdict Oracle (8106) has no operator-facing endpoints — see [05-verdict_oracle.md](05-verdict_oracle.md).

---

## Wire-format validation

Tests assert wire format conformance:

- Syslog lines round-trip: `parse(emit(alarm)) == alarm` for every fault × vendor
- SNMP trap PDU decodes to expected varbind set
- gNMI subscribe returns OpenConfig-conformant updates
- All HTTP request/response bodies validate against Pydantic models
