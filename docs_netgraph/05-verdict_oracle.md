# Verdict Oracle

How `verdict ∈ {MATCH, PARTIAL_MATCH, MISMATCH, UNVERIFIED, HUMAN_APPROVED}` is determined for each Situation closure without breaking the zero-cheat invariant.

The verdict measures whether the agent's diagnosis matches reality. It is fed into the wiki promotion gate (`MATCH` required for promotion). Getting this right matters.

---

## The zero-cheat tension

The simulator alone knows the injected fault. If the verdict oracle reads the sim's fault label and compares to the agent's diagnosis, the verdict's existence proves zero-cheat is broken (because the oracle runs inside the same trust boundary as the agent).

Resolution: the verdict oracle runs as a **separate process boundary** with one-way information flow.

```
Sim (knows fault_id)
   │
   │ on fault close, emits VerdictTicket via private "judge" channel
   ▼
Verdict Oracle (separate process, port 8106 (shifted +100 from canonical 8006 per ADR-0016))
   │ Polls Agents for diagnosis on situation_id
   │ Compares diagnosis fields to fault_id
   │
   ▼
Audit chain: VERDICT_EMITTED event
   │
Wiki Maintainer reads verdict from audit
```

The Verdict Oracle is the **only** consumer of the sim cheat channel besides the operator UI training mode. Agents never connect to it. The oracle's diagnosis read path is one-way (oracle → agents asks for diagnosis; never the reverse).

---

## VerdictTicket emitted by Sim on fault close

```json
{
  "ticket_id": "vt_abc123",
  "situation_id": "sit_xyz789",
  "fault_id": "fiber_cut",
  "fault_category": "Physical",
  "primary_device": "FRA-P-01",
  "primary_interface": "HundredGigE 1/1/c1",
  "injected_at": "2026-05-27T03:24:00Z",
  "cleared_at": "2026-05-27T03:25:14Z",
  "cleared_by": "napi_action_abc"  // or "operator_clear", or "self_recover"
}
```

Sim → Verdict Oracle over private localhost channel (`POST http://localhost:8106/verdict/tickets`). Inter-service key required, plus an additional `X-Judge-Key` set via `.env JUDGE_KEY` shared only with the oracle.

`situation_id` is included via lookup: sim asks Ingest which Situation correlated this fault's alarms. (Sim does not see Situations directly; it just gets the list of `(alarm_id, situation_id)` pairs.)

---

## Diagnosis snapshot from Agents

```
GET http://localhost:8105/reasoning/diagnoses/{situation_id}
→ {
    "diagnosis_id": "diag_jkl",
    "primary_device": "FRA-P-01",
    "primary_interface": "HundredGigE 1/1/c1",
    "fault_category": "Physical",
    "root_cause_description": "fibre cut on HundredGigE 1/1/c1",
    "confidence": "HIGH",
    "evidence": [...]
  }
```

---

## Verdict rules

> **Canonical scorer**: see [05-verdict_field_tolerance.md](05-verdict_field_tolerance.md) for the full 4-field scoring algorithm including hostname/interface canonicalisation and **intent equivalence**. The 3-field sketch below is the conceptual base; the field-tolerance doc supersedes it on every field comparison rule.

The oracle compares ticket vs diagnosis (simplified 3-field view; production uses 4-field with intent equivalence):

```python
def verdict(ticket: VerdictTicket, diagnosis: Diagnosis) -> Verdict:
    if diagnosis is None:
        return Verdict.UNVERIFIED      # no diagnosis produced

    score = 0
    total = 0

    # Device match
    total += 1
    if diagnosis.primary_device == ticket.primary_device:
        score += 1

    # Interface match (if applicable)
    if ticket.primary_interface is not None:
        total += 1
        if diagnosis.primary_interface == ticket.primary_interface:
            score += 1

    # Category match
    total += 1
    if normalise_category(diagnosis.fault_category) == ticket.fault_category:
        score += 1

    ratio = score / total

    if ratio == 1.0:
        return Verdict.MATCH
    elif ratio >= 0.66:
        return Verdict.PARTIAL_MATCH
    else:
        return Verdict.MISMATCH
```

Special cases:

- If `ticket.cleared_by == "operator_clear"` and no agent diagnosis was emitted → `HUMAN_APPROVED`
- If `ticket.cleared_by == "self_recover"` and no agent diagnosis → `UNVERIFIED` (not enough signal to judge)
- If multiple plans executed (operator denied first plan, agent re-ran) → verdict applies to the **final** diagnosis only; intermediate diagnoses are recorded but not graded

---

## Category normalisation

The catalogue uses categories `{Physical, Hardware, L2, L3 Routing, MPLS, Capacity, Performance, Security, Virtual, 5G Core, Configuration, Optical}`. Agents may emit slight variations. Normaliser:

```python
NORMALISE_MAP = {
    "physical": "Physical",
    "fibre": "Physical",
    "fiber": "Physical",
    "l3": "L3 Routing",
    "layer 3": "L3 Routing",
    "routing": "L3 Routing",
    "bgp": "L3 Routing",
    "ospf": "L3 Routing",
    "isis": "L3 Routing",
    # ...
}
```

Unknown categories: passed through as-is → comparison fails → counts as mismatch on that field.

---

## Verdict emission

After computing, oracle writes to audit chain:

```json
{
  "event_type": "VERDICT_EMITTED",
  "situation_id": "sit_xyz789",
  "data": {
    "verdict": "MATCH",
    "ticket_id": "vt_abc123",
    "diagnosis_id": "diag_jkl",
    "score": 3,
    "total": 3,
    "verdict_oracle_version": "1.0"
  }
}
```

Then updates `situations.verdict = "MATCH"` via `PATCH http://localhost:8002/situations/{id}`.

---

## Zero-cheat preservation invariants

1. Verdict oracle process binds to `127.0.0.1:8106` only
2. Oracle has no inbound endpoints other than `/verdict/tickets` (sim only) and `/health`
3. Oracle exposes no API that returns ticket data; it only emits to audit and updates Situation
4. Agents process configuration explicitly forbids `JUDGE_HOST` env var; agents have no way to discover oracle URL
5. Network test: while oracle is running with a queued ticket, agents querying every documented endpoint MUST NOT return any `fault_id`, `fault_label`, or `is_faulty` field — same zero-cheat test that applies to sim
6. Verdict is written to `audit_chain` and `situations.verdict` only AFTER `situation.status == CLOSED`; agents that read `situations.verdict` during their own run cycle observe `NULL`

---

## Test for oracle correctness

```python
def test_verdict_match():
    inject_fault("fiber_cut", "FRA-P-01", "HundredGigE 1/1/c1")
    wait_for_situation_closed()
    sit = get_situation(...)
    assert sit.verdict == "MATCH"

def test_verdict_mismatch():
    # Inject fiber_cut but force agent to misdiagnose (use a test-only prompt override)
    inject_fault("fiber_cut", "FRA-P-01", ...)
    force_diagnosis(situation_id, primary_device="WRONG-DEV-99")
    wait_for_situation_closed()
    sit = get_situation(...)
    assert sit.verdict == "MISMATCH"

def test_zero_cheat_still_enforced_with_oracle_running():
    inject_fault("fiber_cut", "FRA-P-01", ...)
    for endpoint in NORTHBOUND_ENDPOINTS:
        body = client.get(endpoint).text.lower()
        assert "fiber_cut" not in body
        assert "is_faulty" not in body
```

---

## What the oracle is NOT

- Not a fitness function during reasoning — agents don't see verdict until after closure
- Not exposed in UI Diagnostics during the live run (visible only after close, in Audit tab)
- Not used to gate execution — execution is gated by safety + HITL only
- Not run in production deployments where real network operators replace the verdict mechanism with their own ground truth (e.g. operator-tagged outcome). The oracle's role is to enable wiki learning in the simulator-only environment.

---

## Configuration

```env
JUDGE_HOST=127.0.0.1
JUDGE_PORT=8106
JUDGE_KEY=<secret>           # set on sim and oracle only
```

Oracle process started by `start.py` as the 7th process. Optional — set `JUDGE_ENABLED=false` to skip oracle entirely (verdict stays `UNVERIFIED` always; wiki promotion limited to `HUMAN_APPROVED` path).
