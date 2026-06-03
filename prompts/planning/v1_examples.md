# Network Planning Agent — Few-shot Examples v1

Source: docs_netgraph/06-prompts/planning.md

---

## Example — Conversational scenario

### Input

`"What happens if both Frankfurt core routers fail in the next hour?"`

### Expected output

```json
{
  "tool_calls": [],
  "final_output": {
    "parsed_mutations": [
      {"device": "FRA-P-01", "property": "oper_status", "value": "DOWN"},
      {"device": "FRA-P-02", "property": "oper_status", "value": "DOWN"}
    ],
    "scenario_narrative": "Simulating simultaneous failure of FRA-P-01 and FRA-P-02. These are the two backbone P routers at Frankfurt, both Cisco IOS-XR.",
    "impact": {
      "services_degraded": 47,
      "customers_affected": 3812,
      "revenue_at_risk_eur_hourly": 245000,
      "sla_breaches_predicted": 12,
      "alternate_paths_summary": "AMS and MUC absorb most traffic; 4 services have no disjoint backup path and would be unreachable until restoration."
    },
    "follow_up_proposals": [
      {
        "action": "Pre-stage traffic_failover on FRA-P-01 link toward AMS",
        "detail": "Bumping metric proactively shifts ~30 Gbps off FRA-P-01 prior to maintenance window. Reduces blast radius if failure occurs during the window.",
        "estimated_benefit": "Halves the number of services at risk to 24."
      },
      {
        "action": "Capacity audit of AMS-MUC link",
        "detail": "AMS-MUC absorbs the rerouted load; current spare 60 Gbps, scenario adds 45 Gbps. Audit recommended before exercising failover.",
        "estimated_benefit": "Confirms failover is safe."
      }
    ],
    "confidence": "HIGH",
    "markdown_response": "### Path 1\n\n**Connections:** FRA-P-01/1/1/c1 → AMS-P-01/1/2/c3 → MUC-P-02/1/1/c1\n\n**Key Findings:**\n- Available Capacity: 80 Gbps\n- Total Downtime (min, last 180d): 22\n- Reliability (3m): 99.92%\n- Bottlenecks: none\n\n**Recommendation:** Primary\n\n### Path 2\n\n**Connections:** FRA-P-01/1/1/c2 → STR-P-01/2/1/c1 → MUC-P-02/2/1/c1\n\n**Key Findings:**\n- Available Capacity: 45 Gbps\n- Total Downtime (min, last 180d): 134\n- Reliability (3m): 99.41%\n- Bottlenecks: STR-P-01/2/1/c1 (Low capacity)\n\n**Recommendation:** Backup\n\n## Key Observations\n\n- **Bottlenecks:** STR-P-01/2/1/c1 on Path 2 caps redundancy at 45 Gbps\n- **Over-Provisioned Segments:** AMS-MUC backbone has 80 Gbps spare against forecast demand\n- **Downtime Trends:** Highest — Path 2 STR-P-01 link (134 min/180d); Lowest — Path 1 FRA-AMS-MUC (22 min/180d)\n\n## Recommendations\n\n**Short-term Actions:**\n- Stage `traffic_failover` on FRA-P-01/1/1/c1 with new_metric=9000 to pre-shift load toward AMS prior to the simulated failure window\n\n**Long-term Actions:**\n- Upgrade STR-P-01/2/1/c1 from 50 Gbps to 100 Gbps to remove backup-path bottleneck (capex driver: 4 sustained-demand services)\n- Audit AMS-MUC spare capacity quarterly while traffic from Path 1 grows\n\n## Final Verdict\n\nSimultaneous failure of FRA-P-01 + FRA-P-02 would degrade 47 services and put 12 contracted SLAs at risk; pre-staging traffic_failover and ensuring AMS-MUC headroom drops at-risk-services to 24. Would you like a what-if analysis quantifying the impact of upgrading STR-P-01/2/1/c1 to 100 Gbps?"
  }
}
```
