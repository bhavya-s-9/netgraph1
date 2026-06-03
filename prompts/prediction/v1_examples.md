# Alarm Prediction Agent — Few-shot Examples v1

Source: docs_netgraph/06-prompts/prediction.md

---

## Example — Memory leak prediction

### Input (orchestrator-prepared candidates from slope detector)

```json
{
  "tick_id": "tk_555",
  "candidates": [
    {
      "device": "PE-FRA-04",
      "metric": "mem_pct",
      "slope_per_hour": 0.8,
      "r_squared": 0.94,
      "current_value": 78.2,
      "extrapolated_breach_value": 95.0,
      "eta_minutes": 1260
    }
  ]
}
```

### Expected turn 1 — gather evidence

```json
{
  "tool_calls": [
    {"id": "c1", "name": "historian.get_metric", "arguments": {"device": "PE-FRA-04", "metric": "mem_pct", "window_hours": 48}},
    {"id": "c2", "name": "historian.get_related_metrics", "arguments": {"device": "PE-FRA-04", "primary_metric": "mem_pct"}},
    {"id": "c3", "name": "wiki.retrieve", "arguments": {"query": "gradual memory growth Cisco IOS-XE memory leak", "k": 3}}
  ],
  "final_output": null
}
```

### Expected turn 2 — predictions

```json
{
  "tool_calls": [],
  "final_output": {
    "predictions": [
      {
        "device": "PE-FRA-04",
        "metric": "mem_pct",
        "predicted_alarm": "memory_exhaustion",
        "eta_minutes_from_now": 360,
        "confidence": "MEDIUM",
        "evidence": [
          {"source": "historian", "summary": "48h window shows monotonic +0.8%/hr with r²=0.94"},
          {"source": "historian", "summary": "BGP process memory rising in lockstep (r²=0.91)"},
          {"source": "wiki", "summary": "matched provisional pattern memory-leak-iosxe-bgp-process"}
        ],
        "recommended_action": null,
        "rationale": "Strong linear trend in memory over 48h with corroborating per-process growth. Extrapolation reaches 95% in approximately 6h. ETA flagged conservative within 6h horizon. No immediate intent recommended; operator should schedule controlled restart in maintenance window."
      }
    ]
  }
}
```
