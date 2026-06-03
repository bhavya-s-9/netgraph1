# Agent Orchestration

How the seven agents are dispatched, what events trigger them, how the LangGraph tool loop interleaves with the LLM, and how tool calls are typed.

---

## Architecture

```
                 ┌──────────────────────────────────┐
                 │   Event bus (in-process)         │
                 │   asyncio.Queue per topic        │
                 └──────────────────────────────────┘
                          ▲             │
        (publish)         │             │ (consume per agent)
                          │             ▼
   ┌──────────┐  ┌──────────┐  ┌──────────┐ ┌──────────┐
   │ Ingest   │  │ Twin     │  │ Sched    │ │ Operator │
   │ events   │  │ events   │  │ timer    │ │ trigger  │
   └──────────┘  └──────────┘  └──────────┘ └──────────┘

   Subscribers (one per agent):
   - Troubleshooting → topic "situation.promoted"
   - Customer Ops    → topic "situation.promoted" filtered on service_impact
   - Network Planning→ topic "what_if.requested"
   - Alarm Prediction→ topic "tick.5min"
   - Capacity Mgmt   → topic "tick.5min"
   - Config Mgmt     → topic "tick.5min" + "drift.detected"
   - Wiki Maintainer → topic "situation.closed"
```

Event bus lives in the Agents process. No external broker. Backed by `asyncio.Queue` per topic.

---

## Topic catalogue

| Topic | Publisher | Subscribers | Payload |
|---|---|---|---|
| `situation.new` | Ingest WS | (none in agents; UI only) | Situation header |
| `situation.promoted` | Ingest WS bridge | Troubleshooting, Customer Ops | Full Situation |
| `situation.closed` | Ingest WS bridge | Wiki Maintainer | Situation + verdict |
| `tick.5min` | Internal scheduler | Alarm Prediction, Capacity Mgmt, Config Mgmt | `{tick_id, at}` |
| `tick.weekly` | Internal scheduler | Wiki Maintainer (lint pass) | `{tick_id, at}` |
| `drift.detected` | Config Mgmt internal | Customer Ops (if high-impact) | Drift descriptor |
| `what_if.requested` | UI via HTTP | Network Planning | Scenario spec |
| `plan.denied` | Approval flow | Troubleshooting (re-run trigger) | `{plan_id, reason}` |

A small bridge subscribes to Ingest's WebSocket and republishes situation events onto the in-process bus. Same for Twin events.

---

## Subscription contract

Each agent registers a handler at startup:

```python
bus.subscribe("situation.promoted", troubleshooting.handle, queue_size=100)
```

Per-subscription queue. If queue full: oldest dropped, ERROR metric incremented, audit `EVENT_DROPPED` recorded. This keeps a slow agent from blocking event delivery to others.

Ordering: per-topic FIFO. Cross-topic ordering not guaranteed.

---

## Agent run lifecycle

```python
async def run_agent(agent, event):
    run_id = uuid4()
    audit.write(AGENT_STARTED, agent=agent.name, run_id=run_id, trigger=event)
    state = AgentState(situation=event.payload, ...)

    try:
        async with timeout(agent.run_timeout_sec):
            result = await agent.run(state)
        audit.write(AGENT_COMPLETED, agent=agent.name, run_id=run_id, result=result.summary())
    except TimeoutError:
        audit.write(AGENT_TIMEOUT, agent=agent.name, run_id=run_id)
        result = AgentResult.timeout()
    except Exception as e:
        audit.write(AGENT_FAILED, agent=agent.name, run_id=run_id, error=str(e))
        result = AgentResult.error(e)
        if agent.escalate_on_error:
            escalate(state.situation)

    return result
```

Per-agent timeout defaults (seconds):

| Agent | Timeout |
|---|---|
| Troubleshooting | 180 |
| Alarm Prediction | 60 |
| Capacity Mgmt | 60 |
| Config Mgmt | 90 |
| Customer Ops | 60 |
| Network Planning | 300 |
| Wiki Maintainer | 120 |

---

## LangGraph integration

Each agent that uses an LLM is structured as a LangGraph graph with nodes:

```
[entry] → [prefetch] → [planning] → [reasoning ⇄ tool_exec] → [validation] → [exit]
                                          ↑___ loop ___↓
```

Per node:

- **entry**: validates input event, builds initial state
- **prefetch**: pulls deterministic context from Twin (topology, impact, site, vendor) — no LLM
- **planning**: first LLM call; emits a plan structure (which tools to use, in what order)
- **reasoning ⇄ tool_exec**: loop. LLM emits tool calls; tool_exec runs them; result returned to LLM; LLM either finalises or requests more
- **validation**: schema check on final output; deterministic confidence override
- **exit**: persists result, emits event, writes audit

State is checkpointed via LangGraph at every node transition. Checkpoint store: SQLite at `data/checkpoints.db`. Allows restart-mid-flight without re-running expensive tool calls.

---

## Tool-call protocol

LLM is instructed to emit JSON conforming to the OpenAI-compatible function-call schema:

```json
{
  "tool_calls": [
    {
      "id": "call_001",
      "name": "twin.get_neighbors",
      "arguments": { "hostname": "FRA-P-01", "depth": 2 }
    },
    {
      "id": "call_002",
      "name": "twin.get_impact",
      "arguments": { "hostname": "FRA-P-01" }
    }
  ],
  "final_output": null
}
```

Or, if reasoning is complete:

```json
{
  "tool_calls": [],
  "final_output": { ...agent-specific schema... }
}
```

The tool loop:

```python
async def tool_loop(state, agent_schema, max_rounds: int = MAX_TOOL_ROUNDS):
    for round_idx in range(max_rounds):
        llm_response = await llm.complete(state.messages, response_format="json", schema=tool_call_schema)
        if llm_response.final_output is not None:
            return llm_response.final_output
        results = await asyncio.gather(*(tool_exec(call) for call in llm_response.tool_calls))
        state.messages.append({"role": "tool", "content": json.dumps(results)})
        audit.write(TOOL_CALL, calls=llm_response.tool_calls, results=results)
    # Loop exhausted
    raise ToolLoopExhausted(round_idx)
```

`MAX_TOOL_ROUNDS` defaults to 8 (configurable per agent via env `LLM_MAX_TOOL_ROUNDS_{agent}`). On exhaustion: agent transitions to escalation.

---

## Tool registry

Tools are declared per agent. Each tool has a JSON schema for arguments and a typed Python implementation.

```python
@tool(schema={
    "name": "twin.get_neighbors",
    "description": "Get direct or N-hop neighbours of a device",
    "parameters": {
        "type": "object",
        "properties": {
            "hostname": {"type": "string"},
            "depth": {"type": "integer", "minimum": 1, "maximum": 4, "default": 1}
        },
        "required": ["hostname"]
    }
})
async def get_neighbors(hostname: str, depth: int = 1) -> dict:
    return await twin_client.neighbors(hostname, depth)
```

Tool schemas are flattened into the system prompt at agent startup. LLM sees one JSON `tools` block listing all available tools.

### Tool list per agent

| Agent | Tools |
|---|---|
| Troubleshooting | twin.get_device, twin.get_neighbors, twin.get_impact, twin.get_paths, twin.get_alternates, twin.get_site, wiki.retrieve, historian.get_metric, ingest.get_alarms_for_situation |
| Alarm Prediction | historian.get_metric, historian.get_slope, twin.get_device |
| Capacity Mgmt | historian.get_metric, historian.get_slope, twin.get_paths, twin.what_if |
| Config Mgmt | twin.get_device, napi.snapshot_diff, wiki.retrieve |
| Customer Ops | twin.get_impact, bss.get_customer, bss.get_service, bss.send_notification |
| Network Planning | twin.what_if, twin.get_paths, twin.get_alternates, wiki.retrieve |
| Wiki Maintainer | wiki.read_page, wiki.write_page, wiki.list_pages, wiki.embed_page, audit.get_situation_events |

---

## Tool execution mechanics

Each tool call is a synchronous Python call into a local client. No HTTP retries here — the client class handles retries with `tenacity`:

```python
@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=8))
async def twin.neighbors(hostname, depth=1):
    response = await httpx_client.get(f"{TWIN_BASE}/topology/neighbors/{hostname}?depth={depth}")
    response.raise_for_status()
    return response.json()
```

Circuit breaker (via `circuitbreaker` library) per backend service:

```python
@circuit(failure_threshold=5, recovery_timeout=30, expected_exception=httpx.HTTPError)
```

After 5 failures in 30s, the breaker opens — all subsequent calls fail-fast for 30s, then half-open for one trial. Open breaker forces the agent to escalate.

---

## Tool result return format

Standardised across all tools:

```json
{
  "ok": true,
  "data": { ...tool-specific... },
  "fetched_at": "iso8601"
}
```

Or on failure:

```json
{
  "ok": false,
  "error": "TwinUnreachable: connection refused after 3 attempts",
  "fetched_at": "iso8601"
}
```

LLM sees these directly; can recover by trying a different tool or escalating.

---

## Schema enforcement on final output

Every agent's final output is validated against a Pydantic schema before persistence:

```python
class TroubleshootingOutput(BaseModel):
    primary_device: str
    primary_interface: str | None
    fault_category: Literal["Physical","Hardware","L2","L3 Routing","MPLS","Capacity","Performance","Security","Virtual","5G Core","Configuration","Optical"]
    confidence: Literal["HIGH","MEDIUM","LOW"]
    rationale: str = Field(min_length=20, max_length=4000)
    proposed_intent: str | None
    proposed_params: dict | None
    evidence: list[EvidenceItem] = Field(min_items=1)
```

Validation failure → caps confidence to LOW and routes to escalation.

---

## Confidence override (post-processing)

> **Canonical implementation**: the **100-point numeric scorer** in [06-confidence_numeric_scoring.md](06-confidence_numeric_scoring.md). The rule-cap function below is historical and **deprecated** — both used to share the name `deterministic_cap`. The numeric scorer supersedes for two reasons: (1) tunable per-evidence weights instead of binary caps, (2) requires ≥ 2 evidence sources for HIGH (rule-caps allowed all-twin → HIGH which proved too permissive in practice).

```python
# DEPRECATED — kept only to disambiguate older references in PRs and audit notes.
def adjust_confidence_DEPRECATED(diagnosis, audit_trail) -> Confidence:
    if diagnosis.primary_device not in twin.devices:
        return Confidence.LOW
    if diagnosis.fault_category not in CATEGORY_SET:
        return Confidence.LOW
    if len(diagnosis.evidence) < 3:
        return min(diagnosis.confidence, Confidence.MEDIUM)
    if audit_trail.tool_round_count > 5:
        return min(diagnosis.confidence, Confidence.MEDIUM)
    if all(e.source == "twin" for e in diagnosis.evidence):
        return diagnosis.confidence  # used to allow HIGH; numeric scorer no longer does
    return diagnosis.confidence
```

Result written to `situations.confidence` and to audit by the numeric scorer.

---

## Concurrency limits

| Limit | Default |
|---|---|
| Concurrent troubleshooting agents | 4 |
| Concurrent network planning agents | 2 |
| Concurrent wiki maintainer agents | 1 |
| Concurrent other agents | 8 |
| Concurrent LLM calls total | 16 |

Enforced via `asyncio.Semaphore` per agent class + a global LLM semaphore. Excess work queued behind the semaphore.

---

## Scheduler

Internal scheduler runs in the Agents process:

```python
async def scheduler():
    while True:
        await sleep_until_next_5min_boundary()
        bus.publish("tick.5min", {"tick_id": uuid4(), "at": now()})
        if is_weekly_boundary():
            bus.publish("tick.weekly", {...})
```

Boundaries align to wall clock (00:00, 00:05, 00:10, ...). Weekly tick: Sunday 02:00 UTC.

---

## Observability

Prometheus metrics per agent:

- `agent_runs_total{agent, outcome}` — count by outcome (`completed`, `timeout`, `failed`, `escalated`)
- `agent_run_duration_seconds{agent}` — histogram
- `agent_llm_tokens_total{agent, kind}` — prompt vs completion
- `agent_tool_calls_total{agent, tool}` — count per tool
- `agent_event_queue_depth{agent}` — gauge
- `agent_event_drops_total{agent}` — counter

Exposed at `GET /metrics` on port 8105 (shifted +100 from canonical 8005 per ADR-0016).

---

## Failure modes

| Failure | Detection | Behaviour |
|---|---|---|
| LLM returns invalid JSON | `JSONDecodeError` in tool loop | Retry up to 2× with stricter prompt, then fail |
| LLM returns valid JSON failing schema | Pydantic raises | Same: 2 retries, then fail |
| Tool call returns 5xx | tenacity exhausted | Tool result marks `ok: false`; LLM may recover |
| Circuit breaker open for Twin | Tool calls fail-fast | Agent escalates |
| Tool loop exceeds MAX_TOOL_ROUNDS | Loop guard | Agent escalates with reason |
| Run timeout | asyncio timeout | Agent run marked `timeout`; escalate |
| LangGraph checkpoint corruption | Load fails | Drop checkpoint, re-run from entry |
