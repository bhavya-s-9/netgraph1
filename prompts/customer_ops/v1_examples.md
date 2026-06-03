# Customer Ops Agent — Few-shot Examples v1

Source: docs_netgraph/06-prompts/customer_ops.md

---

## Example 1 — Fiber cut customer notification (on PROMOTED)

### Input

```json
{
  "trigger": "situation.promoted",
  "situation": {
    "id": "sit_001",
    "primary_device": "FRA-P-01",
    "severity": "critical",
    "confidence": "HIGH"
  }
}
```

### Expected output (after impact + customer lookups)

```json
{
  "tool_calls": [],
  "final_output": {
    "notifications": [
      {
        "customer_id": "cust_a1b2c3d4",
        "channel": "voice",
        "template": "outage_initial",
        "language": "de",
        "scheduled_at": "2026-05-27T03:30:00Z",
        "payload": {
          "service_id": "svc_p1q2",
          "estimated_impact": "Datenverkehr wird über Backup-Pfad umgeleitet; Beeinträchtigung möglich für die nächsten 30 Minuten."
        }
      },
      {
        "customer_id": "cust_a1b2c3d4",
        "channel": "email",
        "template": "outage_initial",
        "language": "de",
        "scheduled_at": "2026-05-27T03:24:30Z",
        "payload": {
          "service_id": "svc_p1q2",
          "incident_ref": "sit_001",
          "ack_link": "https://ops.example/notifications/cust_a1b2c3d4/sit_001"
        }
      }
    ],
    "ticket_actions": [
      {
        "action": "open",
        "ticket_id": null,
        "customer_id": "cust_a1b2c3d4",
        "details": {
          "priority": "1",
          "summary": "Service degradation due to backbone fiber event",
          "related_situation": "sit_001"
        }
      }
    ],
    "sla_credits": []
  }
}
```

---

## Example 2 — Worst-case projection with SLA risk (A9 + D11)

Triggered on PROMOTED for a fiber-cut situation that pushed two services onto a degraded backup path. Twin reliability projection flagged 5G_BACKHAUL service `svc_5g_x4` as breaching its contracted latency target during failover.

```json
{
  "tool_calls": [],
  "final_output": {
    "notifications": [
      {
        "customer_id": "cust_o2_de",
        "channel": "email",
        "template": "outage_initial",
        "language": "de",
        "scheduled_at": "2026-05-27T03:25:00Z",
        "payload": {
          "service_id": "svc_5g_x4",
          "incident_ref": "sit_044",
          "estimated_impact": "Anrufabbrüche während des Failovers (~10 Minuten)"
        }
      }
    ],
    "ticket_actions": [
      {
        "action": "open",
        "ticket_id": null,
        "customer_id": "cust_o2_de",
        "details": {
          "priority": "1",
          "summary": "5G backhaul latency breach during fiber-cut failover",
          "related_situation": "sit_044"
        }
      }
    ],
    "sla_credits": [],
    "impacted_customers": [
      {
        "customer_id": "cust_o2_de",
        "service_id": "svc_5g_x4",
        "service_class": "5G_BACKHAUL",
        "impact_severity": "high",
        "severity_rationale": "5G_BACKHAUL has latency_warn=10ms (data/service_classes.yaml); worst-case backup-path latency 14.2ms exceeds threshold"
      },
      {
        "customer_id": "cust_contentflix",
        "service_id": "svc_cdn_p2",
        "service_class": "CDN",
        "impact_severity": "medium",
        "severity_rationale": "CDN latency_warn=20ms; projected 23ms during peak only — within warn band, not critical band"
      }
    ],
    "sla_renegotiation_proposals": [
      {
        "service_id": "svc_5g_x4",
        "current_target": {
          "latency_ms": 10,
          "availability_pct": 99.999,
          "monthly_budget_minutes": 4.32
        },
        "suggested_target": {
          "latency_ms": 15,
          "availability_pct": 99.99,
          "monthly_budget_minutes": 43.2
        },
        "justification": "Reliability projection over 3 months shows backup path engages ~3% of the time at 14.2ms latency; current 10ms target unsustainable without capacity expansion on FRA-MUC backbone (see twin upgrade-roadmap link bb-fra-muc-02)."
      }
    ],
    "markdown_response": "### Customer cust_o2_de (O2-Telefonica DE)\n\n**Services Affected:**\n- svc_5g_x4 (5G_BACKHAUL)\n\n**Key Findings:**\n- Impact Severity: **high**\n- Outage Window: ~10 minutes during failover\n- Worst-Case Latency: 14.2 ms (target 10 ms)\n- SLA Status: **breach** — latency target exceeded by 4.2 ms\n\n**Recommended Notification:** email + voice (gold-tier, 03:25 local — voice deferred until 08:00) — template `outage_initial` in `de`\n\n### Customer cust_contentflix\n\n**Services Affected:**\n- svc_cdn_p2 (CDN)\n\n**Key Findings:**\n- Impact Severity: **medium**\n- Outage Window: ~10 minutes during failover\n- Worst-Case Latency: 23 ms (warn band; target 50 ms)\n- SLA Status: **within target**\n\n**Recommended Notification:** email — template `outage_initial` in `en`\n\n## Key Observations\n\n- **Customers at Highest Severity:** cust_o2_de (5G_BACKHAUL latency breach)\n- **Services Flagged for SLA Breach:** svc_5g_x4 (latency target 10 ms < projected 14.2 ms)\n- **Notification Coverage:** 1 email + 1 deferred voice (cust_o2_de); 1 email (cust_contentflix); 0 SMS\n\n## Recommendations\n\n**Short-term Actions:**\n- Open P1 ticket against cust_o2_de citing latency breach during fiber-cut failover\n- Send `outage_initial` email immediately to both customers; queue voice for cust_o2_de at 08:00 local\n\n**Long-term Actions:**\n- Propose SLA renegotiation for svc_5g_x4: latency 10 → 15 ms, availability 99.999 → 99.99% (justification: FRA-MUC backbone reliability projection)\n- Escalate to account team — backbone upgrade on bb-fra-muc-02 would restore original 10 ms target\n\n## Final Verdict\n\nCurrent situation creates no immediate SLA credit exposure (outage within budget) but worst-case projection shows svc_5g_x4 will accumulate latency breaches at the contracted 10 ms target across the next quarter. Renegotiation proposal queued; would the account team like an estimated revenue impact comparison between renegotiation vs FRA-MUC backbone upgrade?"
  }
}
```

---

## Example 3 — SLA credit calculation (on CLOSED)

```json
{
  "tool_calls": [],
  "final_output": {
    "notifications": [],
    "ticket_actions": [],
    "sla_credits": [
      {
        "customer_id": "cust_a1b2c3d4",
        "service_id": "svc_p1q2",
        "outage_minutes": 14,
        "credit_eur": 466.66,
        "calculation": {
          "monthly_contract_eur": 100000,
          "sla_tier": "gold",
          "sla_budget_minutes_for_month": 4.32,
          "outage_minutes": 14,
          "penalty_factor": 2.0,
          "formula": "100000 * min(1, 14/4.32) * 2.0 / 30",
          "note": "Daily proration of monthly contract; outage exceeded gold-tier monthly budget so full credit applied at penalty factor 2x."
        }
      }
    ]
  }
}
```
