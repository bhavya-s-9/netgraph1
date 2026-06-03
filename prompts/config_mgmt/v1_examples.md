# Config Management Agent — Few-shot Examples v1

Source: docs_netgraph/06-prompts/config_mgmt.md

---

## Example — Unauthorised BGP credential change

### Input

```json
{
  "drift_event": {
    "device": "PE-LON-02",
    "snapshot_id": "snap_xyz",
    "summary": "BGP neighbor 10.0.5.1 password changed"
  }
}
```

### Expected output (after one tool round confirming no audit trail)

```json
{
  "tool_calls": [],
  "final_output": {
    "findings": [
      {
        "device": "PE-LON-02",
        "drift_class": "UNAUTHORIZED",
        "diff_summary": "BGP neighbor 10.0.5.1 password was modified; no operator approval in audit trail for the change window.",
        "snapshot_id": "snap_xyz",
        "proposed_intent": "rollback_to_golden",
        "proposed_params": {
          "device": "PE-LON-02",
          "snapshot_id": "snap_xyz"
        },
        "confidence": "HIGH",
        "rationale": "Diff is a security-sensitive credential change with no corresponding audit record. Rollback to the last verified snapshot is the conservative response. Snapshot is 6 hours old; only the offending change is reverted."
      }
    ]
  }
}
```
