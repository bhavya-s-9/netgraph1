# Narration Agent — Few-shot Examples v1

Source: `docs_netgraph/Neto Ai_Demo/netoai_parity_gaps.md` C10 / E12.

---

## Example 1 — Conversational scenario (Narration Agent runs `twin.what_if` itself)

### Input

`"Narrate what happens if FRA-P-01 fails during peak."`

### Expected output

```json
{
  "tool_calls": [],
  "final_output": {
    "source": "conversational",
    "mutations": [{"device": "FRA-P-01", "property": "oper_status", "value": "DOWN"}],
    "routing_mode": "isis",
    "impact": {
      "services_degraded": 23,
      "customers_affected": 1840,
      "revenue_at_risk_eur_hourly": 118000.0,
      "sla_breaches_predicted": 5
    },
    "broken_paths_count": 2,
    "rerouted_paths_count": 21,
    "customer_impact_rows": [
      {
        "customer_id": "CUST-DE-AUTOMOTIVE-01",
        "service_id":  "SVC-91123",
        "service_class": "5G_BACKHAUL",
        "impact_severity": "high",
        "sla_status": "at_risk"
      },
      {
        "customer_id": "CUST-FR-BANK-04",
        "service_id":  "SVC-92211",
        "service_class": "ENTERPRISE_DIA",
        "impact_severity": "medium",
        "sla_status": "within_target"
      }
    ],
    "confidence": "HIGH",
    "markdown_response": "### Scenario\n\n- **Mutations:** FRA-P-01 → oper_status DOWN\n- **Routing Mode:** isis (default — same forwarding model the network runs today)\n- **Time Horizon:** snapshot at \"now\" (no temporal projection)\n\n### Path 1 (rerouted)\n\n**Connections (after FRA-P-01 down):** EDGE-PAR-01/Bundle-Ether10 → PAR-P-02/TenGigE0/0/0/3 → STR-P-01/TenGigE0/0/0/2 → FRA-P-02/TenGigE0/0/0/5 → EDGE-FRA-01/Bundle-Ether21\n\n- Latency: 11.4 ms (was 8.2 ms on FRA-P-01)\n- Available Capacity: 45 Gbps\n- Reliability (3m): 99.41% (was 99.92%)\n- Bottlenecks: STR-P-01/TenGigE0/0/0/2 (Low capacity)\n- Status: rerouted via STR-P-01\n\n### Broken Path 1\n\n**Connections:** EDGE-FRA-02/Bundle-Ether5 → FRA-P-01/TenGigE0/0/0/8 → BER-P-01/TenGigE0/0/0/2\n\n- Status: no disjoint backup — service unreachable until FRA-P-01 restored\n\n### Customer Impact\n\n| Customer | Service | Service Class | Impact Severity | SLA Status |\n|---|---|---|---|---|\n| CUST-DE-AUTOMOTIVE-01 | SVC-91123 | 5G_BACKHAUL    | high   | at_risk |\n| CUST-FR-BANK-04       | SVC-92211 | ENTERPRISE_DIA | medium | within_target |\n\n## Key Observations\n\n- **Aggregate Hit:** 23 services degraded, 1,840 customers affected, €118,000 revenue at risk per hour, 5 SLAs predicted to breach if outage exceeds 30 min\n- **Disjointness Loss:** 2 paths have no backup once FRA-P-01 is down — both terminate at EDGE-FRA-02\n- **Routing Mode Behaviour:** Under plain IS-IS, traffic falls back to the next-best metric. If the network were running SR Policy on the affected pairs, the head-end would attempt the configured candidate-path list instead — which may or may not improve outcomes depending on how the policies were defined.\n\n## Recommendations\n\n**Short-term Actions:**\n- Operator may want to consider pre-staging traffic via Planning Agent if the maintenance window is planned, so the hit is taken with EDGE-FRA-02's two stranded services moved off in advance.\n\n**Long-term Actions:**\n- Operator may want to consider building a second disjoint path from EDGE-FRA-02 toward Berlin so the broken-paths set drops to zero under FRA-P-01 failure.\n\n## Final Verdict\n\nLosing FRA-P-01 during peak degrades 23 services and puts 5 SLAs at risk, with €118k hourly revenue exposure; 21 paths reroute cleanly via STR-P-01 but at higher latency, and 2 paths lose all connectivity. Would you like the Network Planning Agent to draft a pre-stage failover plan, or the NAPI layer to propose an apply_sr_policy intent on the at-risk pairs?"
  }
}
```

---

## Example 2 — Structured input (already-computed what-if result; pure narration)

### Input

Structured payload from a prior Planning Agent run (truncated):

```json
{
  "mutations": [{"device": "STR-P-01", "property": "oper_status", "value": "DOWN"}],
  "routing_mode": "flex_algo",
  "impact": {"services_degraded": 4, "customers_affected": 102, "revenue_at_risk_eur_hourly": 6200.0, "sla_breaches_predicted": 0},
  "broken_paths": [],
  "rerouted_paths": [{"src": "EDGE-PAR-01", "dst": "EDGE-FRA-01", "new_latency_ms": 9.1, "old_latency_ms": 8.2}]
}
```

### Expected output

```json
{
  "tool_calls": [],
  "final_output": {
    "source": "structured",
    "mutations": [{"device": "STR-P-01", "property": "oper_status", "value": "DOWN"}],
    "routing_mode": "flex_algo",
    "impact": {
      "services_degraded": 4,
      "customers_affected": 102,
      "revenue_at_risk_eur_hourly": 6200.0,
      "sla_breaches_predicted": 0
    },
    "broken_paths_count": 0,
    "rerouted_paths_count": 1,
    "customer_impact_rows": [],
    "confidence": "HIGH",
    "markdown_response": "### Scenario\n\n- **Mutations:** STR-P-01 → oper_status DOWN\n- **Routing Mode:** flex_algo (low-latency plane 129)\n- **Time Horizon:** snapshot at \"now\"\n\n### Path 1 (rerouted)\n\n**Connections:** EDGE-PAR-01 → EDGE-FRA-01 (direct backbone, STR-P-01 removed from the path)\n\n- Latency: 9.1 ms (was 8.2 ms — +0.9 ms)\n- Status: rerouted on the same FlexAlgo plane\n\n## Key Observations\n\n- **Aggregate Hit:** 4 services degraded, 102 customers affected, €6,200 hourly revenue at risk, 0 SLAs predicted to breach (latency stays inside contracted budget)\n- **Disjointness Loss:** none — no paths broken; all affected traffic reroutes\n- **Routing Mode Behaviour:** FlexAlgo 129 retains its low-latency constraint; the small +0.9 ms drift is the cost of avoiding the STR-P-01 hop\n\n## Recommendations\n\n**Short-term Actions:**\n- Operator may want to consider monitoring the rerouted path's latency drift through the maintenance window; no immediate action required.\n\n**Long-term Actions:**\n- None — the FlexAlgo plane absorbs this failure cleanly.\n\n## Final Verdict\n\nSTR-P-01 going down is a near-non-event under the low-latency FlexAlgo plane: 4 services drift by ~0.9 ms, no SLAs breach, no paths break. Would you like a sellable-bandwidth check on the affected pairs to confirm headroom is preserved?"
  }
}
```
