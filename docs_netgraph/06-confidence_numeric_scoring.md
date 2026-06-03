# Confidence Numeric Scoring

The numeric mapping from evidence and tool-trail signals to confidence `HIGH | MEDIUM | LOW`. The LLM emits qualitative confidence; deterministic scoring at validation time can demote (cap), never promote.

This is the operational rule. Strict, auditable, replayable.

Stored at runtime as `src/agents/troubleshooting/confidence_scoring.yaml`.

---

## Output rule

```
final_confidence = min(llm_emitted_confidence, deterministic_cap)
```

LLM can claim HIGH; deterministic logic can only cap it down. LLM cannot claim higher than its own emission.

---

## Deterministic cap function

```python
def deterministic_cap(diagnosis, tool_audit) -> Confidence:
    score = compute_score(diagnosis, tool_audit)

    if score >= 90:
        return Confidence.HIGH
    elif score >= 60:
        return Confidence.MEDIUM
    else:
        return Confidence.LOW
```

---

## Score components (0–100)

| Component | Max points | Rule |
|---|---|---|
| **Device existence in twin** | 20 | `+20` if primary_device exists in twin; `0` otherwise; if missing → score=0 immediate |
| **Interface existence (if applicable)** | 10 | `+10` if primary_interface specified AND exists on device; `0` if specified but missing; `+10` if not applicable |
| **Fault category in catalogue** | 10 | `+10` if `fault_category` ∈ catalogue; `0` otherwise |
| **Evidence chain length** | 15 | `+5 × min(3, count)`. 3+ evidence items → full 15. Fewer → proportional. |
| **Evidence source mix** | 15 | `+10` if ≥ 2 distinct sources; `+5` more if ≥ 1 source is twin or historian. Wiki-only evidence → 0 here. |
| **Cascade fits known pattern** | 10 | `+10` if alarm cluster shape (set of alarm_types) matches a known fault's expected cascade ≥ 80% (set Jaccard); else 0 |
| **Tool round economy** | 10 | `+10` if tool_round_count ≤ 3; `+5` if ≤ 5; `0` if > 5 |
| **No contradictions** | 5 | `+5` if no evidence item contradicts another; `0` otherwise (LLM-detected contradiction OR validator-detected) |
| **Twin reachable during run** | 5 | `+5` if all twin tool calls succeeded; `0` if any failed |

**Total possible: 100.**

Threshold table:

| Score | Cap |
|---|---|
| 90–100 | HIGH |
| 60–89 | MEDIUM |
| 0–59 | LOW |

---

## Component algorithms

### Device existence

```python
def device_score(diagnosis, twin):
    device = twin.get_device(diagnosis.primary_device)
    if device is None:
        return 0, "device_not_in_twin"   # immediate score = 0
    return 20, None
```

If device missing → entire score returned as 0 immediately. Cannot recover via other components.

### Interface existence

```python
def interface_score(diagnosis, twin):
    if diagnosis.primary_interface is None:
        return 10, None      # not applicable; full credit
    iface = twin.get_interface(diagnosis.primary_device, diagnosis.primary_interface)
    if iface is None:
        return 0, "interface_not_on_device"
    return 10, None
```

### Fault category

```python
KNOWN_CATEGORIES = {"Physical","Hardware","L2","L3 Routing","MPLS","Capacity","Performance","Security","Virtual","5G Core","Configuration","Optical"}

def category_score(diagnosis):
    return 10 if diagnosis.fault_category in KNOWN_CATEGORIES else 0
```

### Evidence chain length

```python
def evidence_length_score(diagnosis):
    return 5 * min(3, len(diagnosis.evidence))   # 0, 5, 10, or 15
```

### Evidence source mix

```python
def evidence_mix_score(diagnosis):
    sources = {e.source for e in diagnosis.evidence}
    if not sources:
        return 0
    score = 0
    if len(sources) >= 2:
        score += 10
    if sources & {"twin", "historian"}:
        score += 5
    return score
```

Wiki-only evidence chain receives 0 here — wiki is hint, not authority.

### Cascade fit

```python
def cascade_fit_score(diagnosis, alarm_cluster, fault_catalogue):
    cluster_types = {a.alarm_type for a in alarm_cluster}
    best_jaccard = 0
    for fault in fault_catalogue:
        expected = {fault.primary_alarm.type} | {step.alarm for step in fault.cascade}
        jaccard = len(cluster_types & expected) / max(1, len(cluster_types | expected))
        best_jaccard = max(best_jaccard, jaccard)
    return 10 if best_jaccard >= 0.8 else 0
```

### Tool round economy

```python
def tool_round_score(tool_audit):
    n = len(tool_audit.tool_calls)
    if n <= 3: return 10
    if n <= 5: return 5
    return 0
```

Discourages exhaustive tool-walking — strong diagnoses come from targeted evidence gathering.

### Contradiction detection

```python
def contradiction_score(diagnosis):
    # Validator runs simple checks: do any two evidence items reference contradictory states for the same object?
    for a, b in pairwise(diagnosis.evidence):
        if same_subject(a, b) and opposite_observation(a, b):
            return 0
    return 5
```

### Twin reachability

```python
def twin_reachable_score(tool_audit):
    twin_calls = [tc for tc in tool_audit.tool_calls if tc.name.startswith("twin.")]
    if not twin_calls:
        return 0
    if any(not tc.result.ok for tc in twin_calls):
        return 0
    return 5
```

---

## Worked example — fibre cut HIGH

Diagnosis:
- primary_device = FRA-P-01 (in twin: yes)
- primary_interface = HundredGigE 1/1/c1 (on device: yes)
- fault_category = "Physical" (known)
- evidence = 4 items, sources = {twin, alarm, twin, wiki}
- alarm cluster: {interface_down, transceiver_low_power, bgp_lost, ospf_dead}
- tool_round_count = 3
- no contradictions
- all twin calls succeeded

Score:
- Device existence: 20
- Interface existence: 10
- Category: 10
- Evidence length: 15 (4 items, capped at 3)
- Evidence mix: 15 (2 distinct sources + twin in sources)
- Cascade fit: 10 (matches fiber_cut expected cascade Jaccard 1.0)
- Tool rounds: 10
- No contradictions: 5
- Twin reachable: 5

**Total: 100. Cap = HIGH.**

If LLM emitted HIGH → final HIGH.
If LLM emitted MEDIUM → final MEDIUM (cap can demote, not promote).

---

## Worked example — single-alarm BGP LOW

Diagnosis:
- primary_device = METRO-PE-07 (in twin: yes)
- primary_interface = null
- fault_category = "L3 Routing"
- evidence = 1 item (single alarm)
- tool_round_count = 6
- no twin calls
- no contradictions

Score:
- Device existence: 20
- Interface: 10 (n/a)
- Category: 10
- Evidence length: 5 (1 item)
- Evidence mix: 0 (single source: alarm)
- Cascade fit: 0 (no cluster)
- Tool rounds: 0 (> 5)
- No contradictions: 5
- Twin reachable: 0 (no twin calls)

**Total: 50. Cap = LOW.**

LLM might emit MEDIUM. Final = LOW. Routes to escalation per `06-agent_orchestration.md` confidence gate.

---

## Worked example — ghost device

Diagnosis:
- primary_device = FRA-P-99 (NOT in twin)

`device_not_in_twin` → score = 0 immediate → cap = LOW.

Validation node also rejects diagnosis with reason `ghost_device`; agent re-runs with constraint stated in next prompt.

---

## Confidence in audit

Audit event payload includes both:

```json
{
  "event_type": "DIAGNOSIS_VALIDATED",
  "data": {
    "llm_confidence": "HIGH",
    "deterministic_cap": "MEDIUM",
    "final_confidence": "MEDIUM",
    "score_breakdown": {
      "device_existence": 20,
      "interface_existence": 10,
      "category": 10,
      "evidence_length": 15,
      "evidence_mix": 15,
      "cascade_fit": 0,
      "tool_rounds": 5,
      "contradictions": 5,
      "twin_reachable": 5,
      "total": 85
    }
  }
}
```

Operators can investigate why a diagnosis was capped.

---

## Tuning

Scoring weights are knobs. Adjustments require:

1. ADR documenting rationale
2. Replay test against canonical fixtures showing the new weights produce expected outcomes
3. PR review with metrics demonstrating no regression on the test set

Default weights chosen so that:
- Hallucinated devices always cap to LOW (immediate 0)
- Single-alarm Situations cap to LOW or MEDIUM
- Multi-source 3-evidence Situations with clean cluster reach HIGH

---

## Override for predictive agent

Alarm Prediction outputs are inherently lower-evidence (haven't happened yet). The cap function is **bypassed** for predictive agents: their confidence is set entirely by the R² of the trend regression, mapped:

| R² | Confidence |
|---|---|
| ≥ 0.90 | HIGH |
| 0.75–0.89 | MEDIUM |
| < 0.75 | LOW (filtered out — not emitted) |

This is a separate code path, audited as `PREDICTION_CONFIDENCE_SET` (not `DIAGNOSIS_VALIDATED`).

---

## File location

```
src/agents/troubleshooting/confidence_scoring.py    # implementation
src/agents/troubleshooting/confidence_scoring.yaml  # weights + thresholds (hot-reloadable)
tests/agents/test_confidence_scoring.py             # 20+ fixtures across HIGH/MEDIUM/LOW outcomes
```
