# Path Agent — Few-shot Examples v1

Source: `docs_netgraph/Neto Ai_Demo/netoai_parity_gaps.md` D2.

---

## Example 1 — Conversational top-N paths

### Input

`"Show me the top 5 paths from edge-par to edge-fra under low-latency FlexAlgo."`

### Expected output

```json
{
  "tool_calls": [],
  "final_output": {
    "src": "EDGE-PAR-01",
    "dst": "EDGE-FRA-01",
    "routing_mode": "flex_algo",
    "max_paths": 5,
    "hostname_corrections": [],
    "paths": [
      {
        "rank": 1,
        "hops": [
          {"device": "EDGE-PAR-01", "interface": "Bundle-Ether10"},
          {"device": "PAR-P-02",    "interface": "TenGigE0/0/0/3"},
          {"device": "FRA-P-01",    "interface": "TenGigE0/0/0/4"},
          {"device": "EDGE-FRA-01", "interface": "Bundle-Ether11"}
        ],
        "latency_ms": 8.2,
        "available_capacity_gbps": 80,
        "reliability_pct": 99.92,
        "total_downtime_min_180d": 22,
        "bottlenecks": [],
        "recommendation": "Primary",
        "rationale": "Lowest latency on FlexAlgo 129; no bottleneck; reliability ≥ 99.9%."
      },
      {
        "rank": 2,
        "hops": [
          {"device": "EDGE-PAR-01", "interface": "Bundle-Ether20"},
          {"device": "PAR-P-01",    "interface": "TenGigE0/0/0/1"},
          {"device": "STR-P-01",    "interface": "TenGigE0/0/0/2"},
          {"device": "FRA-P-02",    "interface": "TenGigE0/0/0/5"},
          {"device": "EDGE-FRA-01", "interface": "Bundle-Ether21"}
        ],
        "latency_ms": 11.4,
        "available_capacity_gbps": 45,
        "reliability_pct": 99.41,
        "total_downtime_min_180d": 134,
        "bottlenecks": ["STR-P-01/TenGigE0/0/0/2"],
        "recommendation": "Backup",
        "rationale": "Higher latency, capacity-constrained on STR-P-01 leg."
      }
    ],
    "confidence": "HIGH",
    "markdown_response": "### Path 1\n\n**Connections:** EDGE-PAR-01/Bundle-Ether10 → PAR-P-02/TenGigE0/0/0/3 → FRA-P-01/TenGigE0/0/0/4 → EDGE-FRA-01/Bundle-Ether11\n\n**Routing Mode:** flex_algo (129)\n\n**Key Findings:**\n- Latency: 8.2 ms\n- Available Capacity: 80 Gbps\n- Total Downtime (min, last 180d): 22\n- Reliability (3m): 99.92%\n- Bottlenecks: none\n\n**Recommendation:** Primary\n\n### Path 2\n\n**Connections:** EDGE-PAR-01/Bundle-Ether20 → PAR-P-01/TenGigE0/0/0/1 → STR-P-01/TenGigE0/0/0/2 → FRA-P-02/TenGigE0/0/0/5 → EDGE-FRA-01/Bundle-Ether21\n\n**Routing Mode:** flex_algo (129)\n\n**Key Findings:**\n- Latency: 11.4 ms\n- Available Capacity: 45 Gbps\n- Total Downtime (min, last 180d): 134\n- Reliability (3m): 99.41%\n- Bottlenecks: STR-P-01/TenGigE0/0/0/2 (Low capacity)\n\n**Recommendation:** Backup\n\n## Key Observations\n\n- **Bottlenecks:** STR-P-01/TenGigE0/0/0/2 caps Path 2 redundancy at 45 Gbps\n- **Over-Provisioned Segments:** Path 1 PAR-FRA backbone runs at 25% utilisation against a 100 Gbps trunk\n- **Reliability Spread:** 99.92% (Path 1) → 99.41% (Path 2)\n\n## Recommendations\n\n**Short-term Actions:**\n- Pin Path 1 as primary for any new 5G_BACKHAUL or BROADCAST_VIDEO service between EDGE-PAR-01 and EDGE-FRA-01 — it is the only path meeting `latency_ms ≤ 10` on FlexAlgo 129\n\n**Long-term Actions:**\n- Upgrade STR-P-01/TenGigE0/0/0/2 from 50 Gbps to 100 Gbps to remove the Path 2 capacity bottleneck and unlock disjoint redundancy on the FlexAlgo plane\n\n## Final Verdict\n\nPath 1 (PAR → PAR-P-02 → FRA-P-01 → FRA) is the only candidate that meets the low-latency FlexAlgo budget with full redundancy headroom; Path 2 is a viable backup but capacity-limited by STR-P-01. Would you like a sellable-bandwidth check on Path 1, or a what-if scenario for upgrading STR-P-01?"
  }
}
```

---

## Example 2 — Typo / fuzzy match (D6)

### Input

`"What's the best path from egde-par to edge-fra?"`  *(typo: "egde")*

### Expected output (first turn — proposes correction, does NOT run the search)

```json
{
  "tool_calls": [
    {"id": "t1", "name": "twin.get_device",       "arguments": {"hostname": "egde-par"}},
    {"id": "t2", "name": "twin.suggest_hostname", "arguments": {"hostname": "egde-par", "max_edit_distance": 2}}
  ],
  "final_output": {
    "src": "egde-par",
    "dst": "EDGE-FRA-01",
    "routing_mode": "isis",
    "max_paths": 5,
    "hostname_corrections": [
      {"original": "egde-par", "suggested": "EDGE-PAR-01", "edit_distance": 2}
    ],
    "paths": [],
    "confidence": "LOW",
    "markdown_response": "## Final Verdict\n\nI couldn't find a device called `egde-par` in the twin. Did you mean **`EDGE-PAR-01`** (edit distance 2)? Confirm and I'll re-run the path search between EDGE-PAR-01 and EDGE-FRA-01."
  }
}
```
