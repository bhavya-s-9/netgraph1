# Testing Strategy

What to test, how, and with what tools.

---

## Test pyramid

```
                    /\
                   /  \      Manual / Exploratory
                  /────\
                 / E2E  \    End-to-end (slow, few)
                /────────\
               /Integration\ Cross-process (medium, some)
              /────────────\
             /     Unit      \  Per-module (fast, many)
            /─────────────────\
```

Goal: 70% unit, 20% integration, 8% E2E, 2% manual.

---

## Unit tests

**Scope**: single module or function. No I/O. No external services.

**Frameworks**: pytest + pytest-asyncio + hypothesis.

**Naming**: `tests/{layer}/test_{module}.py`

**Examples**:

| Test | Module |
|---|---|
| Vendor syslog regex extracts correct fields | `tests/ingest/test_normalizer.py` |
| Primacy table promotes interface_down over bgp_lost | `tests/ingest/test_correlator.py` |
| Dijkstra returns correct shortest path | `tests/sim/test_path_engine.py` |
| Vendor template renders interface_reset correctly | `tests/napi/test_renderer.py` |
| Hash chain links correctly | `tests/agents/test_audit_chain.py` |
| Wiki promotion gate rejects MEDIUM confidence | `tests/agents/test_wiki_maintainer.py` |
| Pydantic models validate TMF-639 shape | `tests/twin/test_tmf639.py` |

**Property-based tests** (hypothesis):

- Round-trip property: `parse(emit(alarm))) == alarm`
- Idempotency: `apply(commands) == apply(apply(commands))` for idempotent intents
- Path symmetry where expected
- Hash chain integrity under random sequences

---

## Integration tests

**Scope**: two or more modules. Real database connections to ephemeral containers.

**Framework**: pytest + testcontainers.

**Examples**:

- Inject fault into sim → check Ingest produces Situation → check Twin updates oper_status
- NAPI renders + sim grades + applies → device state matches expected
- Wiki promotion flow: closed Situation → wiki entry created → embedding indexed
- Audit chain across multi-agent run: every event linked, verifier returns OK

**Pattern**:

```python
@pytest.fixture(scope="session")
def postgres():
    with testcontainers.postgres.PostgresContainer("postgres:16") as c:
        yield c

@pytest.fixture(scope="session")
def neo4j():
    with testcontainers.neo4j.Neo4jContainer("neo4j:5") as c:
        yield c

async def test_fiber_cut_end_to_end(postgres, neo4j):
    # Start sim + ingest + twin in-process
    # Inject fiber_cut
    # Assert Situation emerges
    # Assert Twin reflects DOWN
```

---

## End-to-end (E2E) tests

**Scope**: full stack, all seven processes running (five backends + Sim Console + Operator Console), real LLM, both UIs.

**Framework**: pytest + Playwright (driving both UIs in parallel browser contexts) + httpx (for APIs).

**Examples**:

1. Playwright opens Sim Console at :3001, injects `fiber_cut` via the Fault Injection tab; second Playwright context at :3030 (Operator Console) sees Situation in UI within 5 seconds
2. Operator approves plan in operator context → NAPI executes → Twin reconverges → Situation closes; sim context shows the fault cleared in active-faults table
3. Wiki retrieval returns past similar case for repeated fault
4. Audit chain verifier returns OK after a complete run
5. CORS boundary test: scripted fetch from operator origin (`http://localhost:3030`) to `http://localhost:8001/sim/faults/inject` must be rejected by sim's CORS policy

**When to run**: pre-release. Not on every PR — too slow.

---

## Contract tests

**Scope**: inter-process API contracts.

**Tooling**: simple pytest + httpx + json schema validation.

For every inter-process API:
- Provider serializes a sample response
- Consumer deserializes it
- Schema match enforced

Catches breakage when one team updates a service contract without notifying the consumer.

---

## Replay tests

**Scope**: real-shaped scenarios run against current pipeline.

**Mechanism**: Fixtures in `tests/fixtures/vendor_syslogs/` contain real vendor syslog samples. `tests/fixtures/fault_scenarios/` contains scripted multi-step fault sequences with expected outcomes.

```python
def test_replay_fiber_cut_scenario():
    scenario = load_fixture("scenarios/fiber_cut_fra_p_01.yaml")
    apply_scenario(scenario)
    assert pipeline_state() matches scenario.expected_state
```

Replay tests catch regressions when ingest, correlation, or agent logic changes.

---

## Chaos tests

**Scope**: resilience under stress and failure.

**Frequency**: pre-release.

**Scenarios**:

- Kill the LLM proxy mid-diagnosis → agent must escalate cleanly
- Drop 50% of telemetry → ingest must not crash, dedup unaffected, situations still promote
- Postgres goes away for 30 seconds → audit writer queues, recovers on reconnect
- Neo4j goes away → Twin returns 503, callers retry with backoff
- Hash chain row deleted → verifier detects and reports

**Tools**:

- `toxiproxy` for network-level chaos (latency, drops, partitions)
- Manual kill of processes
- Database disconnection scripts

---

## Load tests

**Scope**: scale validation.

**Frequency**: pre-release.

**Tool**: `locust`.

**Scenarios**:

- 10,000 telemetry events/sec sustained for 5 minutes
- 100 concurrent Situations active
- 50 concurrent operator approvals
- 1000 wiki retrievals/sec

Pass criteria documented in `project_requirements.md` → NF1.

---

## LLM testing

**Challenge**: LLM responses are non-deterministic.

**Approach**:

1. **Schema validation** — every LLM response validated against Pydantic schema. Test that schema is met.
2. **Golden examples** — for each agent, a set of canonical input → expected output structures. Test the structure, not exact text.
3. **Confidence calibration** — for a set of known cases, the LLM should produce HIGH confidence. Hit rate > 80% across the test set.
4. **Hallucination tests** — feed scenarios where root cause device does not exist. LLM should refuse or escalate, not invent.
5. **Tool loop bounds** — test that MAX_TOOL_ROUNDS is respected.
6. **Prompt regression** — versioned prompts; if you change a prompt version, re-run the canonical set.

LLM tests run against a fixed model snapshot (not a moving target).

---

## Wiki testing

**Promotion gate tests**:

- Resolve a fault with all gates passing → wiki entry created
- Resolve with MEDIUM confidence → no entry
- Resolve with rollback → no entry
- Resolve with safety override → no entry

**Retrieval tests**:

- Resolve fault X three times → pattern emerges as `verified`
- Inject similar fault → retrieval returns the verified pattern
- Inject unrelated fault → no false-positive retrieval

**Lint tests**:

- Inject a contradiction into the wiki → lint detects it
- Wiki with orphan pages → lint flags them
- Stale wiki entries → decay score increases over time

---

## Zero-cheat tests

**Critical**: agents must never see fault_id.

- Query every northbound API while a fault is active
- Assert no response contains `fault_id`, `fault_label`, `is_faulty`, or the literal fault name
- Run for all ~50 fault types

```python
@pytest.mark.parametrize("fault_id", ALL_FAULTS)
def test_zero_cheat_no_leakage(fault_id):
    inject(fault_id, "FRA-P-01")
    for endpoint in NORTHBOUND_ENDPOINTS:
        response = client.get(endpoint)
        assert fault_id not in response.text.lower()
        assert "is_faulty" not in response.text.lower()
```

---

## Safety gate tests

For each safety constraint in `napi/safety/constraints.yaml`:

- Construct a scenario that satisfies the constraint → plan approved
- Construct a scenario that violates → plan blocked with correct reason

---

## Audit chain tests

- Write 10,000 events → verify chain integrity
- Modify one row → verifier reports break at that row
- Concurrent writes from multiple agents → chain stays linear (single writer enforced)

---

## Test coverage targets

| Layer | Coverage target |
|---|---|
| `src/common/` | 90% |
| `src/sim/` | 80% |
| `src/ingest/` | 85% |
| `src/twin/` | 80% |
| `src/napi/` | 90% (safety-critical) |
| `src/agents/` | 75% (LLM code less coverable) |
| `ui/` | 60% |

Enforced via `pytest-cov` and CI gate.

---

## CI pipeline

Pre-commit (local, every commit):
- ruff lint
- mypy strict
- pytest fast tests (only those marked `@pytest.mark.fast`)

GitHub Actions (when dev #2 joins, on every PR):
- Full pytest suite
- Integration tests against testcontainers
- Coverage report

Pre-release (manual or scheduled):
- E2E tests
- Load tests
- Chaos tests

---

## Fixtures and test data

```
tests/fixtures/
├── topology_seed_1337.json       # Reference topology for tests
├── vendor_syslogs/
│   ├── cisco_iosxe.txt
│   ├── cisco_iosxr.txt
│   ├── nokia_sros.txt
│   ├── juniper.txt
│   ├── huawei.txt
│   └── ericsson.txt
├── fault_scenarios/
│   ├── fiber_cut_fra_p_01.yaml
│   ├── bgp_flap_par_pe_03.yaml
│   ├── upf_dataplane_drop.yaml
│   └── ...
└── llm_golden/
    ├── troubleshooting_fiber_cut.json
    └── ...
```

Fixtures are deterministic and committed to version control.

---

## What we explicitly do NOT test

- LLM output text exactly (only structure)
- Real device CLI execution (no real devices)
- Cross-region failover (single-region build)
- Multi-tenant isolation (single tenant)
- OIDC/mTLS flows (skipped)

These align with `project_requirements.md` → "Out of scope".
