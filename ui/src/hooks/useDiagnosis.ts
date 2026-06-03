// Diagnosis loader for the Diagnostics tab. Iter 6 ships the data
// model (Troubleshooting Agent emits the `final_output` block per
// prompts/troubleshooting/v1_schema.json) but the read endpoint
// (`GET /agents/situations/{id}/diagnosis`) lands during Iter 7.
//
// Until that endpoint is wired, this hook returns a deterministic
// fixture so the UI shell can be laid out + the chat-pane scope rule
// (Diagnostics → drill-down situation + evidence-chain devices) can
// be exercised. The fixture is keyed by situation id so different
// rows render distinct shells; the markdown_response satisfies the
// schema's "≥ 1 ### Hypothesis + ## Final Verdict" constraint.

import { useEffect, useState } from "react";

import type {
  AuditEvent,
  Diagnosis,
  EvidenceStep,
  Plan,
  SafetyResult,
  Situation,
} from "../lib/types";

export interface DiagnosisState {
  situation: Situation | null;
  evidence_chain: EvidenceStep[];
  diagnosis: Diagnosis | null;
  plan: Plan | null;
  safety: SafetyResult | null;
  audit_events: AuditEvent[];
  loading: boolean;
  source: "fixture" | "live";
}

function fixtureDiagnosis(sid: string, primary: string): Diagnosis {
  return {
    primary_device: primary,
    primary_interface: "HundredGigE 1/1/c1",
    fault_category: "Physical",
    root_cause_description:
      "Transceiver low TX power threshold breached on the backbone-facing port; matches the historical fiber-cut signature for this site.",
    confidence: "HIGH",
    evidence: [
      {
        source: "twin",
        summary:
          "Link `latency_ms` rose from 14 ms baseline to 71 ms over 90 seconds before signal loss.",
        reference: `twin://link/${primary}/HundredGigE1-1-c1`,
      },
      {
        source: "historian",
        summary:
          "Optical RX power dropped from -3.2 dBm to -28.7 dBm; DDM transceiver alarm raised.",
        reference: `historian://optical/${primary}`,
      },
      {
        source: "wiki",
        summary:
          "Pattern `fiber-cut-tier1-backbone` (3 prior cases, all resolved via traffic_failover).",
        reference: "wiki://patterns/fiber-cut-tier1-backbone",
      },
    ],
    proposed_intent: "traffic_failover",
    proposed_params: {
      from_link: `${primary}__HundredGigE1-1-c1`,
      via: "alt-backbone",
      isis_metric_boost: 1000,
    },
    rationale:
      "Alt-path FRA→MUC carries 80 Gbps free capacity. ISIS metric boost moves traffic deterministically; reverses cleanly via `restore_isis_metric` once optical signal returns. Aligns with prior wiki cases at this tier.",
    markdown_response: [
      `## Situation ${sid}`,
      "",
      `Primary device: \`${primary}\`. Headline category: **Physical / Optical**.`,
      "",
      "### Hypothesis 1 — Fiber cut on backbone link",
      "",
      "Optical RX power dropped from `-3.2 dBm` → `-28.7 dBm` in under 90 s, ",
      "consistent with a physical fiber cut on the upstream backbone span.",
      "",
      "| Signal | Baseline | Observed | Threshold |",
      "|---|---|---|---|",
      "| RX power (dBm) | -3.2 | -28.7 | -22.0 |",
      "| Latency (ms) | 14 | 71 | 50 |",
      "| Loss (pkt/s) | 0 | 41,200 | — |",
      "",
      "### Hypothesis 2 — Transceiver hardware fault",
      "",
      "TX-side optics could match the same alarm shape. Rejected: ",
      "remote-end RX confirmed loss on the *same* span, ruling out a one-sided ",
      "optic fault.",
      "",
      "## Final Verdict",
      "",
      "Root cause: fiber cut on the backbone span carrying ",
      `\`${primary}\` → backbone-facing interface. `,
      "Recommendation: execute `traffic_failover` to shift traffic onto the ",
      "FRA→MUC alt-path (80 Gbps free). Reverse with `restore_isis_metric` ",
      "after the optical-signal-restored alarm clears.",
    ].join("\n"),
  };
}

function fixtureEvidence(sid: string): EvidenceStep[] {
  const t0 = Date.now() - 90_000;
  const at = (off: number) => new Date(t0 + off).toISOString();
  return [
    {
      step: 1,
      node: "entry",
      started_at: at(0),
      ended_at: at(200),
      details: { situation_id: sid, trigger: "SITUATION_PROMOTED" },
    },
    {
      step: 2,
      node: "prefetch",
      started_at: at(200),
      ended_at: at(1200),
      details: { tools: ["twin.impact", "twin.neighbours", "twin.site"] },
    },
    {
      step: 3,
      node: "reasoning",
      started_at: at(1200),
      ended_at: at(8400),
      details: { model: "opus-4-7", tokens_in: 7821, tokens_out: 412 },
      tool_calls: [
        { name: "twin.alternate_paths", arguments: { k: 3 } },
        { name: "historian.optical_trend", arguments: { window_s: 300 } },
      ],
    },
    {
      step: 4,
      node: "tool_exec",
      started_at: at(8400),
      ended_at: at(9100),
      details: { calls_succeeded: 2 },
    },
    {
      step: 5,
      node: "reasoning",
      started_at: at(9100),
      ended_at: at(14_200),
      details: { model: "opus-4-7", tokens_in: 9011, tokens_out: 1840 },
    },
    {
      step: 6,
      node: "validation",
      started_at: at(14_200),
      ended_at: at(14_500),
      details: { schema_ok: true, confidence: "HIGH" },
    },
    {
      step: 7,
      node: "safety",
      started_at: at(14_500),
      ended_at: at(15_100),
      details: { shacl_constraint_version: "0.4.0", verdict: "OK" },
    },
    {
      step: 8,
      node: "approval",
      started_at: at(15_100),
      ended_at: at(15_200),
      details: { status: "AWAITING_APPROVAL" },
    },
  ];
}

function fixturePlan(sid: string, device: string): Plan {
  return {
    plan_id: `plan_${sid}_001`,
    intent: "traffic_failover",
    device,
    vendor: "cisco_iosxr",
    params: {
      from_link: `${device}__HundredGigE1-1-c1`,
      via: "alt-backbone",
      isis_metric_boost: 1000,
    },
    rendered_commands: [
      "configure terminal",
      "router isis 1",
      ` interface HundredGigE0/1/0/1`,
      "  metric 1000 level 2",
      " commit",
      "end",
    ],
    reversal_intent: "restore_isis_metric",
    non_rollbackable: false,
    expires_at: new Date(Date.now() + 12 * 60_000).toISOString(),
  };
}

function fixtureSafety(): SafetyResult {
  return {
    status: "OK",
    preconditions_checked: [
      { expression: "alt_path_exists(device, link)", passed: true },
      { expression: "alt_path_spare_gbps(device, link) >= 40", passed: true },
      { expression: "device_in_maintenance_window(device) == false", passed: true },
    ],
    blocked_by: [
      { expression: "service_count_on_link(link) > 5000", triggered: false },
    ],
    warnings: [
      "Plan will increase ISIS metric on a tier-1 backbone link — operators should expect short-lived convergence churn (≤ 15 s) on adjacent peers.",
    ],
    constraint_version: "0.4.0",
  };
}

function fixtureAuditEvents(sid: string): AuditEvent[] {
  const t0 = Date.now() - 90_000;
  const at = (off: number) => new Date(t0 + off).toISOString();
  const events: Array<[string, string | null, Record<string, unknown>]> = [
    ["SITUATION_NEW", "ingest", { headline: "interface_down" }],
    ["AGENT_STARTED", "troubleshooting", {}],
    ["LLM_CALL", "troubleshooting", { tokens_in: 7821, tokens_out: 412 }],
    ["TOOL_CALL", "troubleshooting", { tool: "twin.alternate_paths" }],
    ["TOOL_CALL", "troubleshooting", { tool: "historian.optical_trend" }],
    ["LLM_CALL", "troubleshooting", { tokens_in: 9011, tokens_out: 1840 }],
    ["DIAGNOSIS_EMITTED", "troubleshooting", { confidence: "HIGH" }],
    ["PLAN_PROPOSED", "planning", { intent: "traffic_failover" }],
    ["SAFETY_CHECK", "planning", { status: "OK" }],
    ["APPROVAL_REQUESTED", "planning", {}],
  ];
  return events.map(([event_type, agent, payload], i) => ({
    seq: i + 1,
    prev_hash: i === 0 ? "0".repeat(64) : `mock_hash_${i}`,
    event_type,
    situation_id: sid,
    agent,
    actor: null,
    payload,
    recorded_at: at(i * 1500),
    this_hash: `mock_hash_${i + 1}`,
  }));
}

export function useDiagnosis(
  situation: Situation | null,
): DiagnosisState {
  const [state, setState] = useState<DiagnosisState>({
    situation: null,
    evidence_chain: [],
    diagnosis: null,
    plan: null,
    safety: null,
    audit_events: [],
    loading: false,
    source: "fixture",
  });

  useEffect(() => {
    if (!situation) {
      setState((s) => ({ ...s, situation: null, loading: false }));
      return;
    }
    setState({
      situation,
      evidence_chain: fixtureEvidence(situation.id),
      diagnosis: fixtureDiagnosis(situation.id, situation.primaryDevice),
      plan: fixturePlan(situation.id, situation.primaryDevice),
      safety: fixtureSafety(),
      audit_events: fixtureAuditEvents(situation.id),
      loading: false,
      source: "fixture",
    });
  }, [situation]);

  return state;
}
