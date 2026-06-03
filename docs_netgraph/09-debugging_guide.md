# Debugging Guide

Common issues and how to diagnose them.

---

## Health checklist

When anything is wrong, check in this order:

1. Health strip in UI — which process is red?
2. `curl http://localhost:8001/health` (and 8002, 8003, 8004, 8105, 8106 per ADR-0016)
3. `logs/{process_name}.log` — last 100 lines
4. Process terminal output — error stack traces visible
5. Prometheus metrics — `curl http://localhost:8105/metrics`
6. Postgres + Neo4j connectivity

---

## Process won't start

### Symptom: `start.py` shows an error for one process

**Check the process's terminal window for stack trace.**

| Error pattern | Likely cause | Fix |
|---|---|---|
| `OSError: [Errno 48] Address already in use` | Port still held by previous instance | `start.py` should kill it; if not, manually kill via taskkill / pkill |
| `psycopg.OperationalError: connection ... failed` | Postgres not running or wrong DSN | Start Postgres; check `.env` `POSTGRES_DSN` |
| `neo4j.exceptions.ServiceUnavailable` | Neo4j not running or wrong creds | Start Neo4j; check `.env` `NEO4J_*` |
| `ModuleNotFoundError` | Dependency not installed | `uv sync` or `poetry install` |
| `pydantic.ValidationError` on settings | Missing env var | Check `.env.example` for required vars |

### Process boots but `/ready` returns 503

The process loaded but failed health-check. Look in its `logs/` file. Common causes:

- Sim: topology generation failed — check `SIM_SEED` and `SIM_PROFILE`
- Twin: Neo4j schema not loaded — run `python scripts/apply_migrations.py`
- Agents: LLM unreachable — verify `LITELLM_BASE_URL` and key

---

## Sim issues

### No telemetry events arriving at Ingest

```
# Verify Sim is emitting:
curl http://localhost:8001/sim/info

# Verify Ingest is listening:
curl http://localhost:8002/health

# Check sim adapter is targeting the right Ingest URL:
grep INGEST_URL .env
```

Sim adapter pushes events to Ingest. If those URLs are wrong, no events flow.

### Fault injected but no Situation appears

1. Check Ingest received the events:
   ```
   curl http://localhost:8002/alarms?since=2m
   ```
2. Check the correlator promoted them:
   ```
   curl http://localhost:8002/situations?status=PROMOTED
   ```
3. If alarms exist but no Situation, the correlator may have suppressed them as duplicates of an active Situation. Check dedup window.

### Sim CLI grader returns 422 for valid-looking command

Sim grader is strict. Check the vendor grammar YAML:

```
src/sim/grader/templates/{vendor}.yaml
```

The command must match the regex exactly. Common issues:
- Whitespace differences
- Quote style (single vs double quotes around interface names — Nokia uses double)
- Missing required tokens (e.g. forgetting `commit` for Nokia)

The 422 response includes the specific reason:

```json
{ "graded": "INVALID", "reason": "command 2 of 3 did not match any known pattern" }
```

---

## Ingest issues

### Dedup eating all events

If dedup window is too wide, legitimate distinct alarms get suppressed.

```
# Reduce window for testing
INGEST_DEDUP_WINDOW_SEC=10
```

Re-run.

### Correlator promotes the wrong headline

The primacy table is in `src/ingest/primacy.py`. If a symptom keeps winning over the root, raise the root's primacy or lower the symptom's.

Look at the situation's `promotion_history` for trace.

---

## Twin issues

### `MATCH (n:Device) RETURN count(n)` returns 0

Twin has no data. Re-load:

```
python scripts/load_twin.py --purge
```

### Topology queries return stale state

Twin oper_status sync happens on every PROMOTED Situation. If it's not updating:

1. Check Ingest is calling Twin: search Ingest logs for `POST /twin/sync`
2. Check Twin received: search Twin logs for `sync_alarm`
3. Verify Neo4j connectivity from Twin

### What-if returns errors

What-if subgraph mutation is sensitive to topology completeness. If a referenced device is missing, mutation fails. Verify:

```
curl http://localhost:8003/twin/topology/device/{hostname}
```

---

## NAPI issues

### NAPI render returns "vendor not supported"

Check the device's vendor matches one of the supported six (Cisco IOS-XE, Cisco IOS-XR, Nokia SR-OS, Juniper Junos, Huawei VRP, Ericsson).

Check `src/napi/templates/` for the YAML file matching the vendor.

### NAPI confirmation timeout

After execution, NAPI polls Twin for reconvergence. If it times out:

1. Was the command actually applied at sim? Check sim grader response.
2. Did Twin's oper_status update? Check `/twin/topology/device/{hostname}`.
3. Is convergence SLA realistic? Adjust `TWIN_RECONVERGE_SLA_SEC`.

### Backup-restore mismatch

If a restore doesn't return device to expected state:

```
curl http://localhost:8004/napi/snapshots/{device}
```

Verify a snapshot exists with the expected timestamp. Check device's `running_config` after restore.

---

## Agents issues

### LLM call failures

Common errors:

| Error | Cause | Fix |
|---|---|---|
| `429 Too Many Requests` | LLM rate-limited | Wait; reduce concurrent agents |
| `connection refused` | LiteLLM proxy down | Restart LiteLLM |
| `JSONDecodeError` parsing LLM response | Model returned non-JSON | Inspect `llm_traces` — adjust prompt's JSON enforcement |
| `pydantic.ValidationError` on LLM output | Response schema mismatch | Check `prompts/{agent}/v?_schema.json` |

### Agent stuck in tool loop

Check `MAX_TOOL_ROUNDS` config. If hit, agent should escalate. If not, look at tool responses in audit:

```
curl http://localhost:8105/audit/situation/{sid} | jq '.events[] | select(.event_type=="TOOL_CALL")'
```

### Plan rejected by safety gate

Look at `napi/safety/constraints.yaml`. The reason field in the 422 response tells you which constraint failed:

```
{
  "graded": "BLOCKED",
  "reason": "constraint 'alternate_paths >= 1' failed for device FRA-P-01"
}
```

Verify the precondition (e.g. alternate paths exist) by querying Twin directly.

### HITL approval not firing

UI subscribes to `plan.awaiting_approval` WebSocket event. If the banner doesn't show:

1. Verify the agent emitted the event — check Agents logs for `plan.awaiting_approval`
2. Verify UI WebSocket connection is up — browser console for WebSocket errors
3. Click "Reconnect" if shown in UI

---

## UI issues

### Blank screen on `localhost:3030` (Operator Console)

1. Is the operator dev server running? Check terminal 7
2. Open browser dev tools — Console tab — any errors?
3. Try hard-reload (Ctrl+Shift+R)
4. Check WebSocket connections in Network tab

### Blank screen on `localhost:3001` (Sim Console)

1. Is the sim dev server running? Check terminal 6
2. Console tab errors? CORS rejection from the operator backends means the sim console is mis-pointed — it must only call `localhost:8001`
3. Hard-reload (Ctrl+Shift+R)

### Operator console shows CORS errors when calling `/sim/...`

Expected. The operator origin is deliberately not allowed by sim's CORS policy — that is the zero-cheat boundary working. If the operator UI is attempting these calls, that's a bug in the operator code, not a config issue. Grep `ui/operator/` for the offending URL.

### Map tab renders nothing

1. Verify Twin returns topology: `curl http://localhost:8003/topology/devices?limit=5`
2. Check Cytoscape rendering errors in browser console
3. Try with smaller dataset by filtering by site

### Operations tab shows no Situations even though they exist

1. Check the filter in the UI — by default it shows recent only
2. Check WebSocket subscription is active
3. Manual refresh button (or reload page)

---

## Audit issues

### Verifier reports "BROKEN at seq N"

The audit chain has been tampered or corrupted at row N.

1. Check `data/audit.db` modification time — was something writing to it outside the audit writer?
2. Restore from filesystem backup if available
3. As last resort, accept the break and start a new chain from N+1 (loses tamper-evidence for past rows)

This should never happen in normal operation.

### `data/audit.db` growing very fast

Expected: ~10 KB per Situation including all events. Faster growth indicates excessive logging.

```
sqlite3 data/audit.db "SELECT event_type, COUNT(*) FROM audit_chain GROUP BY event_type ORDER BY 2 DESC"
```

If one event type dominates unexpectedly, identify the source and rate-limit.

---

## Wiki issues

### Wiki Maintainer Agent never writes anything

Check the promotion gates — they're strict:

```
curl http://localhost:8105/audit/situation/{sid}
```

Look for `WIKI_PROMOTED` event. If absent, look for the reason — likely one of:
- confidence < HIGH at close
- verdict != MATCH
- rollback_count > 0
- safety_override_count > 0
- twin did not reconverge within SLA

Loosening gates is dangerous — fix the underlying issue instead.

### Wiki retrieval returns no results

1. Verify `wiki_embeddings` table has rows:
   ```
   SELECT COUNT(*) FROM wiki_embeddings;
   ```
2. Verify embedding model loaded — check Agents startup logs
3. Try retrieval with broader query — symptom set may not match anything yet

### Wiki contradicts itself

Run the lint pass:

```
curl -X POST http://localhost:8105/wiki/lint
```

Lint will report contradictions. LLM proposes resolutions; operator must approve via UI before applying.

---

## Performance issues

### Sim slow / high CPU

1. Reduce telemetry rate — `SIM_TELEMETRY_INTERVAL_MS=1000` (default 100)
2. Reduce device count — switch profile: `SIM_PROFILE=lite`
3. Disable counter drift for inactive devices

### Postgres slow queries

```
EXPLAIN ANALYZE SELECT ... FROM situations WHERE ...;
```

Check indexes are being used. Add indexes as needed.

### Neo4j slow queries

```
PROFILE MATCH (n:Device {hostname: 'FRA-P-01'})-[:CONNECTED_TO]-(m) RETURN m;
```

Ensure constraints + indexes exist:

```
SHOW CONSTRAINTS;
SHOW INDEXES;
```

### LLM latency high

1. Check LiteLLM proxy logs for queue depth
2. Reduce token usage — shorter prompts
3. Cache repeated queries — same input should reuse last response in a short window

---

## When totally stuck

1. Take a snapshot of state: `git status`, `git diff`, recent logs
2. Restart everything: stop all processes, `python start.py`
3. Reset to clean: see Setup Guide → "Reset to clean state"
4. Open an issue with reproduction steps + logs

---

## Useful one-liners

```
# Live Situation feed (tail)
curl -N "http://localhost:8002/situations/active"

# Latest 10 alarms
curl "http://localhost:8002/alarms?limit=10"

# Twin device state
curl "http://localhost:8003/topology/device/FRA-P-01" | jq

# Agent runs
curl "http://localhost:8105/agents/troubleshooting/runs?limit=5" | jq

# Audit verify
curl -X POST "http://localhost:8105/audit/verify" | jq

# Wiki page list
curl "http://localhost:8105/wiki/pages?kind=situation&limit=10" | jq

# Metrics summary
for p in 8001 8002 8003 8004 8105 8106; do
  echo "Port $p:"
  curl -s http://localhost:$p/metrics | grep -E "situation|alarm|llm" | head -5
done
```
