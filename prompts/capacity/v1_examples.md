# Capacity Management Agent — Few-shot Examples v1

Source: docs_netgraph/06-prompts/capacity.md

---

## Example — Link capacity expansion (organic growth)

### Input

```json
{
  "tick_id": "tk_888",
  "candidates": [
    {
      "subject": "link_FRA-AMS_01",
      "subject_type": "link",
      "metric": "utilization_pct",
      "slope_per_day": 0.4,
      "r_squared": 0.88,
      "current_value": 62.0,
      "extrapolated_breach_value": 85.0,
      "eta_days": 57
    }
  ]
}
```

### Expected output

```json
{
  "tool_calls": [],
  "final_output": {
    "forecasts": [
      {
        "subject": "link_FRA-AMS_01",
        "subject_type": "link",
        "metric": "utilization_pct",
        "current_value": 62.0,
        "predicted_breach_value": 85.0,
        "eta_days_from_now": 57,
        "confidence": "MEDIUM",
        "recommended_action": "expand_capacity",
        "impact_summary": "12 gold services traverse this link; 187 customers depend on its primary path.",
        "rationale": "Sustained 0.4%/day growth over 7 days with r²=0.88. ETA 57 days within capacity planning horizon. Trend appears organic (no sudden step) — capacity expansion recommended over traffic re-engineering."
      }
    ]
  }
}
```
