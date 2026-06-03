// Chat-pane types. Per docs_netgraph/00-iteration_status.md § Iter 13 +
// netoai_parity_gaps.md Layer E. Wire shape mirrors what Iter 12
// /agents/chat returns (D7 NetoAI Markdown template).

import type {
  ImpactedCustomerRow,
  ImpactReport,
  ISOString,
  RoutingMode,
  SlaRenegotiationProposal,
} from "../lib/types";

export type ChatRole = "user" | "assistant" | "system";

export type ChatModel = "concise" | "explainable";

export type ChatIntent =
  // E12 — what-if narration renderer.
  | "whatif_narration"
  // E13 — sellable-bandwidth verdict renderer.
  | "sellable_bandwidth"
  // E15 — customer-impact table renderer.
  | "customer_impact"
  // Plain Markdown bubble for everything else (PathAgent / Planning /
  // Diagnosis / generic NL replies).
  | "markdown";

export interface ChatScopeRef {
  devices?: string[];
  services?: string[];
  situations?: string[];
  customers?: string[];
  link?: { device_a: string; device_b: string };
}

// Shape MUST match src/agents/routes/chat.py:ChatRequest. The
// previous shape ({model, scope, route}) tripped a 422 on every chat
// call (audit 2026-06-02 CRITICAL).
export interface ChatRequest {
  prompt: string;
  // Flat device list. Backend currently scopes by device only; the
  // richer ChatScopeRef (services/customers/link) stays UI-side until
  // the backend learns the wider shape.
  scope_devices: string[];
  // UUID format — undefined lets the backend mint a fresh session.
  session_id?: string;
  reasoning_mode?: ChatModel;
  // Per-tab hint; backend uses it to bias the router toward the
  // intent appropriate for the active tab.
  tab?: string;
}

// D7 Markdown response carries optional structured blocks that drive
// specialised renderers. The base case (intent="markdown") needs only
// `markdown_response`. The other intents attach typed payloads so the
// renderer can defer to E12/E13/E15 instead of dumping JSON.
export interface ChatAssistantPayload {
  intent: ChatIntent;
  markdown_response: string;
  whatif?: {
    report: ImpactReport;
    narration_sections: { heading: string; body_md: string }[];
  };
  sellable_bandwidth?: {
    source: string;
    destination: string;
    routing_mode: RoutingMode;
    headline_gbps: number;
    per_class_gbps: Record<string, number>;
    bottleneck_link: { device_a: string; device_b: string } | null;
    final_verdict: string;
  };
  customer_impact?: {
    impacted: ImpactedCustomerRow[];
    proposals: SlaRenegotiationProposal[];
  };
}

export interface ChatMessage {
  id: string;
  role: ChatRole;
  ts: number;
  // For user messages: just text. For assistant: parsed payload.
  text?: string;
  payload?: ChatAssistantPayload;
  // Streaming + retrieval flags rendered as bubble decorations.
  streaming?: boolean;
  error?: string;
  // E7 feedback state — local-only until /agents/feedback lands.
  feedback?: "up" | "down" | null;
}

export interface ChatSession {
  id: string;          // session_id (route, scope-hash)
  route: string;
  scopeKey: string;
  createdAt: ISOString;
  messages: ChatMessage[];
}

export interface StreamEvent {
  type: "token" | "intent" | "payload" | "done" | "error";
  // token deltas append to the in-flight assistant message text.
  delta?: string;
  intent?: ChatIntent;
  payload?: ChatAssistantPayload;
  error?: string;
}

export interface TrustSignal {
  key: string;
  label: string;
  value: string;
  hint?: string;
  goodHigh: boolean;
  numeric: number; // 0..1
}
