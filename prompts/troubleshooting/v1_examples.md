# Troubleshooting Agent — Few-shot Examples v1

Source: docs_netgraph/06-prompts/troubleshooting.md

---

## Example 1 — Fiber cut (HIGH confidence)

### Input Situation

```json
{
  "situation_id": "sit_001",
  "headline_alarm": "interface_down",
  "primary_device": "FRA-P-01",
  "primary_interface": "HundredGigE 1/1/c1",
  "severity": "critical",
  "alarm_cluster": [
    {"type": "interface_down", "device": "FRA-P-01", "interface": "HundredGigE 1/1/c1", "ts": "T+0"},
    {"type": "transceiver_low_power", "device": "FRA-P-01", "interface": "HundredGigE 1/1/c1", "ts": "T+0.1"},
    {"type": "bgp_lost", "device": "MUC-P-02", "ts": "T+0.5"},
    {"type": "ospf_dead", "device": "MUC-P-02", "ts": "T+0.8"}
  ]
}
```

### Expected assistant turn 1 — gather evidence

```json
{
  "tool_calls": [
    {"id": "c1", "name": "twin.get_device", "arguments": {"hostname": "FRA-P-01"}},
    {"id": "c2", "name": "twin.get_neighbors", "arguments": {"hostname": "FRA-P-01", "depth": 1}},
    {"id": "c3", "name": "twin.get_impact", "arguments": {"hostname": "FRA-P-01"}},
    {"id": "c4", "name": "wiki.retrieve", "arguments": {"query": "interface down with transceiver low power on backbone P router", "k": 3}}
  ],
  "final_output": null
}
```

Tool results returned by orchestrator: device card, neighbours (MUC-P-02, NYC-P-01), impact (3 services, 1247 customers), wiki hits showing prior `fiber_cut` pattern at verified tier with `traffic_failover` resolution.

### Expected assistant turn 2 — final diagnosis

```json
{
  "tool_calls": [],
  "final_output": {
    "primary_device": "FRA-P-01",
    "primary_interface": "HundredGigE 1/1/c1",
    "fault_category": "Physical",
    "root_cause_description": "Physical layer fault on HundredGigE 1/1/c1: transceiver low-power preceded interface down; BGP and OSPF adjacencies to MUC-P-02 dropped consequently.",
    "confidence": "HIGH",
    "evidence": [
      {"source": "alarm", "summary": "interface_down + transceiver_low_power within 100ms", "reference": "alarm_cluster"},
      {"source": "twin", "summary": "FRA-P-01 oper_status DOWN on HundredGigE 1/1/c1", "reference": "twin.get_device"},
      {"source": "twin", "summary": "alternate path FRA→AMS→MUC has 80 Gbps spare", "reference": "twin.get_alternates"},
      {"source": "wiki", "summary": "verified pattern fiber-cut-tier1-backbone with 3 prior MATCH resolutions", "reference": "patterns/fiber-cut-tier1-backbone.md"}
    ],
    "proposed_intent": "traffic_failover",
    "proposed_params": {
      "device": "FRA-P-01",
      "interface": "HundredGigE 1/1/c1",
      "new_metric": 9000
    },
    "rationale": "Pattern of optical degradation followed by interface drop and downstream protocol loss is classic fiber-cut. Physical repair requires a field crew; the operations action is to bump ISIS metric on the affected link so traffic deterministically reroutes via the AMS path which has sufficient spare capacity. Verified pattern in wiki backs this approach.",
    "markdown_response": "### Hypothesis 1 — Fiber cut on FRA-MUC backbone span\n\n**Evidence Chain:**\n- alarm — `interface_down` + `transceiver_low_power` on FRA-P-01/HundredGigE 1/1/c1 within 100 ms (alarm_cluster)\n- twin — FRA-P-01 oper_status DOWN on HundredGigE 1/1/c1; downstream `bgp_lost` + `ospf_dead` on MUC-P-02 within 800 ms (twin.get_device)\n- twin — alternate path FRA → AMS → MUC has 80 Gbps spare (twin.get_alternates)\n- wiki — verified pattern `fiber-cut-tier1-backbone` with 3 prior MATCH resolutions (patterns/fiber-cut-tier1-backbone.md)\n\n**Key Findings:**\n- Confidence: **HIGH**\n- Affected Device/Interface: FRA-P-01 / HundredGigE 1/1/c1\n- Fault Category: Physical\n- Cascade Pattern: transceiver_low_power → interface_down → BGP/OSPF adjacency loss to MUC-P-02\n\n**Recommendation:** Primary hypothesis (acting on this)\n\n### Hypothesis 2 — Transceiver hardware failure only (no fiber damage)\n\n**Evidence Chain:**\n- alarm — `transceiver_low_power` consistent with optic failure alone (alarm_cluster)\n\n**Key Findings:**\n- Confidence: LOW (cannot distinguish from H1 without remote-end optical reading)\n- Cascade Pattern: identical surface signature to H1\n\n**Recommendation:** Secondary (held for verification — confirm via field-crew optical inspection)\n\n## Key Observations\n\n- **Confirming Signals:** twin neighbour state changes downstream of FRA-P-01 are consistent with Layer-1 loss; alarm timing (100 ms transceiver → interface) matches recorded fiber-cut signature\n- **Contradicting Signals:** (none observed)\n- **Wiki/RAG Pattern Match:** `fiber-cut-tier1-backbone.md` — verified pattern, 3 prior MATCH resolutions\n\n## Recommendations\n\n**Immediate Actions:**\n- Apply `traffic_failover` on FRA-P-01/HundredGigE 1/1/c1 with `new_metric=9000` — shifts traffic deterministically to FRA → AMS → MUC (80 Gbps spare confirmed)\n\n**Follow-up Actions:**\n- Dispatch field crew for optical inspection on FRA-MUC backbone span (distinguishes H1 from H2)\n- Monitor MUC-P-02 BGP/OSPF reconvergence to AMS path; expect adjacency restoration within 30 s of metric bump\n- Customer Ops Agent to notify gold-tier customers on affected services\n\n## Final Verdict\n\nRoot cause: physical layer fault on FRA-P-01/HundredGigE 1/1/c1 — fiber cut on FRA-MUC backbone span (HIGH confidence, verified wiki pattern, 3 prior MATCH resolutions). Proposed intent: `traffic_failover` with `new_metric=9000`. Approve `traffic_failover` on FRA-P-01/HundredGigE 1/1/c1?"
  }
}
```

---

## Example 2 — BGP route dampening (LOW confidence → escalate)

### Input Situation

Headline `bgp_route_dampening` on PE-PAR-04, single alarm, no cluster, no historian baseline available.

### Expected output

```json
{
  "tool_calls": [],
  "final_output": {
    "primary_device": "PE-PAR-04",
    "primary_interface": null,
    "fault_category": "L3 Routing",
    "root_cause_description": "Dampening triggered on PE-PAR-04 for prefix range but evidence insufficient to confirm whether the underlying flap was a transient peer issue or a sustained problem.",
    "confidence": "LOW",
    "evidence": [
      {"source": "alarm", "summary": "single bgp_route_dampening alarm with no preceding flap history available", "reference": "alarm_cluster"}
    ],
    "proposed_intent": null,
    "proposed_params": null,
    "rationale": "Cannot determine root cause without historical flap data. Routing decisions on prefix-level dampening are high impact and require human operator review of the offending prefix and peer history. Escalating.",
    "markdown_response": "### Hypothesis 1 — Transient peer flap (insufficient evidence)\n\n**Evidence Chain:**\n- alarm — single `bgp_route_dampening` alarm on PE-PAR-04, no preceding flap history available (alarm_cluster)\n\n**Key Findings:**\n- Confidence: LOW\n- Affected Device/Interface: PE-PAR-04 / n/a\n- Fault Category: L3 Routing\n- Cascade Pattern: (none observed — single alarm)\n\n**Recommendation:** Rejected — insufficient evidence to act\n\n## Key Observations\n\n- **Confirming Signals:** (none observed beyond the single alarm)\n- **Contradicting Signals:** (none observed)\n- **Wiki/RAG Pattern Match:** (none retrieved — escalation indicated)\n\n## Recommendations\n\n**Immediate Actions:**\n- (none — escalate to NOC operator)\n\n**Follow-up Actions:**\n- Pull peer-flap history for the dampened prefix range over last 24h\n- Manual operator review of offending prefix + peer history before any routing-policy change\n\n## Final Verdict\n\nRoot cause indeterminate — single `bgp_route_dampening` alarm on PE-PAR-04 without flap history is not sufficient to act on. Confidence LOW; escalating to NOC operator. Can the operator share recent peer-flap history for the affected prefix range?"
  }
}
```
