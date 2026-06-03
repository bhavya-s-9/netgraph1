# Algorithm Notes

Graph algorithms, routing logic, simulation math, and other non-obvious algorithmic choices.

---

## Shortest-path routing (path engine)

Used by: Twin (impact queries), Sim (path-based fault propagation), NAPI (reroute validation).

**Algorithm**: Dijkstra's shortest-path with weighted edges.

**Weight source**: `isis_metric` on each `CONNECTED_TO` relationship by default. Falls back to `ospf_cost`, then to hop-count if neither set.

**Implementation**: `networkx` for in-process queries; Neo4j shortest-path procedure for KG queries. Both must produce identical results — tested per release.

```python
def shortest_path(graph, src, dst, weight='isis_metric'):
    return nx.shortest_path(graph, source=src, target=dst, weight=weight)
```

**Multi-path**: When asked for alternate paths, return up to K disjoint shortest paths via Suurballe's algorithm or simplified k-shortest-path. K defaults to 3.

**Asymmetric weights**: Real networks have asymmetric ISIS metrics. Sim models both directions independently.

---

## Primacy correlation

Used by: Ingest correlator.

When N alarms arrive from one device or a connected cluster, one alarm is the **root**; others are **symptoms**. The correlator must promote the root and suppress symptoms.

**Primacy table** (~14 levels, physical-up-the-stack):

| Level | Alarm class | Examples |
|---|---|---|
| 95 | `transceiver_low_power` | Optical degradation |
| 90 | `interface_down` | Physical link loss |
| 85 | `chassis_fault` | Hardware failure |
| 80 | `power_supply_fail` | PSU loss |
| 75 | `fan_failure` | Cooling loss |
| 70 | `linecard_crash` | Card failure |
| 60 | `lsp_down` | MPLS LSP failure |
| 55 | `bgp_session_drop` | Direct BGP session loss |
| 50 | `ospf_adjacency_loss` | IGP adjacency |
| 45 | `isis_adjacency_loss` | IGP adjacency |
| 40 | `mac_flap` | L2 churn |
| 35 | `stp_topology_change` | L2 reconvergence |
| 30 | `bgp_lost` | BGP propagation loss (symptom) |
| 25 | `route_loop` | Routing problem (often symptom) |
| 20 | `qos_drops` | Side effect of congestion |
| 15 | `interface_congestion` | Often symptom |
| 10 | `cpu_spike` | Side effect of many things |
| 5 | `interface_up` | State change (not always alarming) |

**Correlation rule**: within a 60-second window, alarms from the same device cluster — promote the highest-primacy alarm as the Situation headline. Suppress lower-primacy alarms as evidence.

**Cluster rules**: alarms are in the same cluster if they share a device or are on devices within 2 graph-hops of each other and same site.

---

## Dedup

Used by: Ingest dedup.

Key: `(device, alarm_type, interface)`.

Window: 60 seconds default, configurable per alarm type.

State: rolling cache with TTL. Postgres-backed for cross-restart durability. In-memory bloom filter for hot path.

```python
key = (alarm.device, alarm.type, alarm.interface or '*')
if key in dedup_cache and (now() - dedup_cache[key]) < window:
    return DROPPED
dedup_cache[key] = now()
return KEEP
```

---

## Flap detection

Used by: Ingest situation state machine.

A Situation is marked `FLAPPING` if its primary alarm transitions UP↔DOWN ≥ 5 times within 120 seconds.

Flapping Situations bypass the standard pipeline and route to flap-specific handling (configurable timer-based stabilisation).

---

## Slope detection (Alarm Prediction Agent)

Used by: Alarm Prediction Agent.

For each device + metric, compute linear regression slope over the trailing window.

**Window**: 24 hours.
**Sample interval**: 1 minute.
**Slope unit**: change per hour.

```python
slope, intercept, r_value, p_value, stderr = scipy.stats.linregress(
    timestamps_hours, metric_values
)
```

**Triggers an alarm prediction when**:
1. `slope` exceeds a metric-specific threshold (e.g. CPU rising > 5% per hour for 4 consecutive hours)
2. `r_value ** 2 > 0.7` (strong linear trend, not noise)
3. Extrapolated value crosses alarm threshold within the next 6 hours

Output: predicted alarm with ETA and confidence (`max(0, min(1, r_value ** 2))`).

---

## Capacity forecasting (Capacity Management Agent)

Used by: Capacity Management Agent.

For each link or device counter:

1. Fetch trailing 7 days of historian data
2. Linear extrapolation (same slope detection logic as above)
3. Detect breach: when does extrapolated curve hit 85% utilisation?
4. Output: device/link + predicted breach date + recommended action

Recommended action chosen from:
- `expand_capacity` — link expansion
- `re_engineer_traffic` — reroute traffic via metric bump
- `redistribute_services` — move services to underloaded paths
- `schedule_maintenance` — early intervention window

---

## Hash chain (audit)

Used by: Audit writer.

Each row chains to the previous via SHA-256.

```python
def write(event):
    prev = db.execute("SELECT this_hash FROM audit_chain ORDER BY seq DESC LIMIT 1").fetchone()
    prev_hash = prev[0] if prev else "0" * 64
    seq = next_seq()
    payload_json = json.dumps(event.payload, sort_keys=True)
    material = f"{prev_hash}|{seq}|{event.type}|{event.sid or ''}|{event.agent or ''}|{event.actor or ''}|{payload_json}|{event.timestamp_iso}"
    this_hash = hashlib.sha256(material.encode()).hexdigest()
    db.execute(
        "INSERT INTO audit_chain (seq, prev_hash, event_type, situation_id, agent, actor, payload, recorded_at, this_hash) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (seq, prev_hash, event.type, event.sid, event.agent, event.actor, payload_json, event.timestamp_iso, this_hash)
    )
```

### Verification

```python
def verify():
    prev_hash = "0" * 64
    for row in db.execute("SELECT * FROM audit_chain ORDER BY seq ASC"):
        material = f"{prev_hash}|{row['seq']}|{row['event_type']}|{row['situation_id'] or ''}|{row['agent'] or ''}|{row['actor'] or ''}|{row['payload']}|{row['recorded_at']}"
        expected = hashlib.sha256(material.encode()).hexdigest()
        if expected != row['this_hash']:
            return ("BROKEN", row['seq'])
        prev_hash = row['this_hash']
    return ("OK", db.execute("SELECT MAX(seq) FROM audit_chain").fetchone()[0])
```

---

## Vector similarity (wiki retrieval)

Used by: Wiki retrieval tool.

**Embedding model**: T-VEC, 768-dim.

**Distance metric**: cosine similarity. pgvector index: `ivfflat` with `vector_cosine_ops`.

**Query construction**: embed the symptom summary + primary device + fault category + vendor mix:

```python
def query_text(sit):
    return f"""
    Symptoms: {', '.join(sit.alarm_types)}
    Primary device: {sit.primary_device} (vendor: {sit.vendor})
    Fault category: {sit.fault_category}
    Layer: {sit.affected_layer}
    """

embedding = tvec.encode(query_text(situation))
```

**Search**:

```sql
SELECT page_path, page_title, metadata, embedding <=> $1 AS distance
FROM wiki_embeddings
WHERE page_kind IN ('situation', 'pattern')
ORDER BY distance ASC
LIMIT 5;
```

**Filters applied before vector search** (where possible) for performance: vendor mix, layer, recency window.

**Re-ranking**: after top-K, LLM-rerank if K > 5, otherwise use raw vector order.

---

## Decay score (wiki maintenance)

Used by: Weekly lint pass.

Each wiki entry has `decay_score` from 0.0 (fresh) to 1.0 (stale).

Update rule per week:
```
new_decay = old_decay + 0.02 if not used_in_last_30d else max(0, old_decay - 0.05)
```

When `decay_score >= 0.7`, entry is moved from `verified` → `provisional` tier. When `>= 0.9`, archived.

---

## Confidence calibration (Troubleshooting Agent)

> **Canonical algorithm**: the **100-point numeric scorer** defined in [06-confidence_numeric_scoring.md](06-confidence_numeric_scoring.md). The rule-cap table below is **deprecated** but kept for historical context — both functions used to share the name `deterministic_cap` and that ambiguity is resolved in favour of the numeric scorer.

LLM emits one of: `HIGH`, `MEDIUM`, `LOW`. Post-processing computes a numeric score (0–100) per the canonical doc and buckets:
- ≥ 70 → HIGH
- ≥ 40 → MEDIUM
- else → LOW

The original rule-cap formulation (kept here only to disambiguate referenced PRs):

| Condition | Override (DEPRECATED) |
|---|---|
| `root_cause_device` not in twin | Forces LOW + reject |
| `fault_category` not in catalogue | Forces LOW + reject |
| Evidence chain < 3 items | Caps at MEDIUM |
| Tool round count > 5 | Caps at MEDIUM |
| All evidence items resolved by twin queries | Allows HIGH |

Confidence enters the safety gate. `LOW` always routes to escalation, never executes.

---

## Reroute path validation

Used by: NAPI safety + Twin alternate-path queries.

Given a proposed reroute (bump ISIS metric on link `A↔B`):

1. Recompute paths in twin assuming metric change
2. Verify all primary-path services still have an active path
3. Verify alternate path has spare capacity ≥ rerouted traffic
4. Verify no service breaches latency budget
5. Verify no resulting loops
6. Return `usable_for_reroute: bool` and `reroute_note: str`

Deterministic — no LLM in this validation.

---

## SHACL-style safety evaluation

Used by: NAPI safety gate.

Constraints defined in YAML (`napi/safety/constraints.yaml`):

```yaml
- intent: interface_reset
  preconditions:
    - device.oper_status == "UP"
    - alternate_paths(device) >= 1
    - fault_category == "Physical"
  postconditions_check: false  # check intent matches symptoms
  blocked_by:
    - device.in_maintenance_window
    - device.tier == "5g_core" and customer_count > 10000

- intent: bgp_reset
  preconditions:
    - device.bgp_neighbor_count > 0
  blocked_by:
    - active_situations_on_neighbors > 3
```

**Evaluator**: walks the YAML, queries twin for each condition, returns `OK` or `BLOCKED { reason }`.

Defense-in-depth: same check runs again at NAPI execution time (in case state changed between approval and execution).

---

## Idempotency

Used by: All write endpoints.

Client supplies `Idempotency-Key` header. Server:

1. Look up by **`(key, endpoint)` composite key** in `idempotency_cache` table — per [04-schema_addenda.md](04-schema_addenda.md). The same key against a different endpoint is treated as a fresh request (operators may legitimately reuse keys across distinct operations).
2. If found within TTL (24h) AND request_hash matches → return cached response
3. If found AND request_hash differs → return 422 `idempotency-key-conflict`
4. Otherwise → execute, store result with `(key, endpoint, request_hash)`, return

Critical for NAPI — a duplicate command execution would be catastrophic.

---

## Convergence detection (NAPI confirmation)

After executing a plan:

1. Poll twin every N seconds (default 5s)
2. Check oper_status on affected devices/interfaces
3. Expected post-state derived from intent (e.g. `interface_reset` expects `oper_status=UP` within 60s)
4. If expected state reached within SLA window → return `CONVERGED`
5. If timeout → return `TIMEOUT` and trigger rollback proposal

```python
async def confirm(action, sla_sec=60, poll_sec=5):
    deadline = time.time() + sla_sec
    while time.time() < deadline:
        state = await twin.get_device_state(action.device)
        if expected_postcondition(action.intent).matches(state):
            return CONVERGED
        await asyncio.sleep(poll_sec)
    return TIMEOUT
```

---

## What-if subgraph mutation

Used by: Twin what-if engine + Network Planning Agent.

Pure deterministic simulation:

1. Clone affected subgraph (avoid mutating live KG)
2. Apply each mutation: `set device.oper_status = DOWN`, `set link.metric = 9000`, etc.
3. Recompute paths for all services touching the subgraph
4. For each service: identify if primary path is now broken
5. For each broken service: compute alternate path (if any)
6. Aggregate: customer impact, revenue at risk, SLA breach predictions
7. Return structured result + optional LLM narration

No LLM in the simulation core. LLM only narrates the result for chat.

---

## Wiki promotion gate

Used by: Wiki Maintainer Agent.

A Situation is eligible for wiki promotion iff ALL:

```python
def is_promotable(situation):
    return (
        situation.status == "CLOSED"
        and situation.confidence_at_close == "HIGH"
        and situation.verdict in ("MATCH", "HUMAN_APPROVED")
        and all(action.graded_status == "VALID" for action in situation.napi_actions)
        and situation.twin_reconverged_within_sla
        and situation.rollback_count == 0
        and situation.safety_override_count == 0
    )
```

If false → no wiki entry, but Situation logged in `wiki/meta/failures-log.md` for forensic value.

---

## Three-tier promotion

```python
def promote_tier(pattern):
    if pattern.successful_resolutions >= 3:
        pattern.tier = "verified"
    elif pattern.successful_resolutions >= 1:
        pattern.tier = "provisional"
    # "golden" only via explicit operator action
```

---

## Telemetry baseline drift

Used by: Sim telemetry emitter.

Even with no faults, devices "breathe" — counters drift slightly. Without drift, the predictive agents have nothing to forecast against.

Formula per metric per device:

```python
def next_value(prev_value, baseline, noise_std):
    # Mean-reverting random walk
    target = baseline + sin(t / day_period) * daily_amplitude
    drift = (target - prev_value) * 0.1
    noise = random.gauss(0, noise_std)
    return prev_value + drift + noise
```

`baseline` and `daily_amplitude` chosen realistically per metric (e.g. CPU 30% baseline, ±15% daily; interface utilisation 40% baseline, ±20%).

Faults override drift with explicit step changes.
