# Sellable Bandwidth Agent — Few-shot Examples v1

Source: `docs_netgraph/Neto Ai_Demo/netoai_parity_gaps.md` D3 / C2 / B2.

---

## Example 1 — Full-redundancy quote

### Input

`"How much can I sell from edge-par to edge-fra with full redundancy?"`

### Expected output

```json
{
  "tool_calls": [],
  "final_output": {
    "src": "EDGE-PAR-01",
    "dst": "EDGE-FRA-01",
    "redundancy": "full",
    "latency_max_ms": null,
    "service_class": null,
    "hostname_corrections": [],
    "max_sellable_gbps": 45.0,
    "binding_constraint": "backup_path_capacity",
    "bottleneck_leg": {"device": "STR-P-01", "interface": "TenGigE0/0/0/2"},
    "paths_used": [
      {
        "role": "primary",
        "hops": [
          {"device": "EDGE-PAR-01", "interface": "Bundle-Ether10"},
          {"device": "PAR-P-02",    "interface": "TenGigE0/0/0/3"},
          {"device": "FRA-P-01",    "interface": "TenGigE0/0/0/4"},
          {"device": "EDGE-FRA-01", "interface": "Bundle-Ether11"}
        ],
        "available_capacity_gbps": 80.0,
        "latency_ms": 8.2,
        "reliability_pct": 99.92
      },
      {
        "role": "backup",
        "hops": [
          {"device": "EDGE-PAR-01", "interface": "Bundle-Ether20"},
          {"device": "PAR-P-01",    "interface": "TenGigE0/0/0/1"},
          {"device": "STR-P-01",    "interface": "TenGigE0/0/0/2"},
          {"device": "FRA-P-02",    "interface": "TenGigE0/0/0/5"},
          {"device": "EDGE-FRA-01", "interface": "Bundle-Ether21"}
        ],
        "available_capacity_gbps": 45.0,
        "latency_ms": 11.4,
        "reliability_pct": 99.41
      }
    ],
    "marginal_upgrade": {
      "leg": {"device": "STR-P-01", "interface": "TenGigE0/0/0/2"},
      "from_gbps": 50.0,
      "to_gbps": 100.0,
      "unlocks_gbps": 35.0
    },
    "confidence": "HIGH",
    "markdown_response": "### Sellable Bandwidth: 45.0 Gbps\n\n- **Redundancy Regime:** full (disjoint primary + backup)\n- **Latency Budget:** none specified\n- **Binding Constraint:** backup_path_capacity\n- **Bottleneck Leg:** STR-P-01/TenGigE0/0/0/2\n\n### Path 1 (Primary)\n\n**Connections:** EDGE-PAR-01/Bundle-Ether10 → PAR-P-02/TenGigE0/0/0/3 → FRA-P-01/TenGigE0/0/0/4 → EDGE-FRA-01/Bundle-Ether11\n\n- Available Capacity: 80 Gbps\n- Latency: 8.2 ms\n- Reliability (3m): 99.92%\n\n### Path 2 (Backup)\n\n**Connections:** EDGE-PAR-01/Bundle-Ether20 → PAR-P-01/TenGigE0/0/0/1 → STR-P-01/TenGigE0/0/0/2 → FRA-P-02/TenGigE0/0/0/5 → EDGE-FRA-01/Bundle-Ether21\n\n- Available Capacity: 45 Gbps\n- Latency: 11.4 ms\n- Reliability (3m): 99.41%\n\n## Key Observations\n\n- **Binding Constraint Detail:** Backup path is the gating leg — 45 Gbps spare on STR-P-01/TenGigE0/0/0/2 caps the redundant quote\n- **Disjointness Check:** Pass — primary and backup share no link or device\n- **Worst Leg Headroom:** STR-P-01/TenGigE0/0/0/2 at 45 Gbps spare against a 50 Gbps physical\n\n## Recommendations\n\n**Short-term Actions:**\n- Sales may commit up to **45 Gbps** between EDGE-PAR-01 and EDGE-FRA-01 with full redundancy. For any commit above 45 Gbps, redundancy must drop to `none` or wait for the backup-leg upgrade.\n\n**Long-term Actions:**\n- Upgrade STR-P-01/TenGigE0/0/0/2 from 50 Gbps to 100 Gbps. Marginal unlock: +35 Gbps of sellable redundant capacity.\n\n## Final Verdict\n\nThe network can sell **45.0 Gbps** redundantly between EDGE-PAR-01 and EDGE-FRA-01 today; the bottleneck is STR-P-01/TenGigE0/0/0/2 on the backup leg, and upgrading that interface to 100 Gbps would lift the figure to 80 Gbps. Would you like a what-if scenario for staging that upgrade in the next maintenance window?"
  }
}
```

---

## Example 2 — Disjointness violation (no backup path exists)

### Input

`"Max sellable from edge-mar to edge-tlv with full redundancy?"`

### Expected output

```json
{
  "tool_calls": [],
  "final_output": {
    "src": "EDGE-MAR-01",
    "dst": "EDGE-TLV-01",
    "redundancy": "full",
    "latency_max_ms": null,
    "service_class": null,
    "hostname_corrections": [],
    "max_sellable_gbps": 0.0,
    "binding_constraint": "disjointness_violation",
    "bottleneck_leg": {"device": "MED-X-01", "interface": "submarine-cable-1"},
    "paths_used": [
      {
        "role": "primary",
        "hops": [
          {"device": "EDGE-MAR-01", "interface": "Bundle-Ether1"},
          {"device": "MED-X-01",    "interface": "submarine-cable-1"},
          {"device": "EDGE-TLV-01", "interface": "Bundle-Ether1"}
        ],
        "available_capacity_gbps": 100.0,
        "latency_ms": 32.1,
        "reliability_pct": 99.10
      }
    ],
    "marginal_upgrade": {
      "leg": {"device": "MED-X-01", "interface": "submarine-cable-2"},
      "from_gbps": 0.0,
      "to_gbps": 100.0,
      "unlocks_gbps": 100.0
    },
    "confidence": "HIGH",
    "markdown_response": "### Sellable Bandwidth: 0.0 Gbps\n\n- **Redundancy Regime:** full (disjoint primary + backup)\n- **Latency Budget:** none specified\n- **Binding Constraint:** disjointness_violation\n- **Bottleneck Leg:** MED-X-01/submarine-cable-1 (sole crossing)\n\n### Path 1 (Primary)\n\n**Connections:** EDGE-MAR-01/Bundle-Ether1 → MED-X-01/submarine-cable-1 → EDGE-TLV-01/Bundle-Ether1\n\n- Available Capacity: 100 Gbps\n- Latency: 32.1 ms\n- Reliability (3m): 99.10%\n\n## Key Observations\n\n- **Binding Constraint Detail:** No disjoint backup path exists — only one submarine cable carries MAR ↔ TLV traffic today\n- **Disjointness Check:** Fail — primary and would-be backup share the same physical span\n- **Worst Leg Headroom:** N/A (no backup leg to compare)\n\n## Recommendations\n\n**Short-term Actions:**\n- Cannot quote redundantly. If sales can drop the redundancy requirement to `none`, up to **100 Gbps** is sellable on the single primary cable today.\n\n**Long-term Actions:**\n- Provision a second submarine path via MED-X-01/submarine-cable-2 (currently unlit). Marginal unlock: 100 Gbps of redundant sellable capacity.\n\n## Final Verdict\n\nFull redundancy is not available between EDGE-MAR-01 and EDGE-TLV-01 — the route depends on a single submarine cable, so the disjointness check fails and `max_sellable_gbps = 0.0`. Lighting the second cable would unlock 100 Gbps. Would you like the Network Planning Agent to draft a rollout plan for cable-2 activation?"
  }
}
```
