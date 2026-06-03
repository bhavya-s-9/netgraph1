// Shared TypeScript types per docs_netgraph/10-ui_component_contracts.md.

export type ISOString = string;
export type UUID = string;

export type Severity = "critical" | "high" | "medium" | "low";

export type SituationStatus =
  | "NEW"
  | "ENRICHING"
  | "PROMOTED"
  | "AWAITING_APPROVAL"
  | "APPROVED"
  | "EXECUTING"
  | "CLOSED"
  | "ESCALATED"
  | "REOPENED";

export type Confidence = "HIGH" | "MEDIUM" | "LOW";

export type Verdict =
  | "MATCH"
  | "PARTIAL_MATCH"
  | "MISMATCH"
  | "UNVERIFIED"
  | "HUMAN_APPROVED";

export interface Situation {
  id: string;
  status: SituationStatus;
  severity: Severity;
  headlineAlarm: string;
  primaryDevice: string;
  primaryInterface: string | null;
  alarmCount: number;
  affectedLayer: string | null;
  detectedAt: ISOString;
  promotedAt: ISOString | null;
  closedAt: ISOString | null;
  confidence: Confidence | null;
  verdict: Verdict | null;
  metadata: Record<string, unknown>;
}

export interface SituationFilters {
  statuses?: SituationStatus[];
  limit?: number;
}

// Twin topology — `/topology/devices`, `/topology/sites`,
// `/topology/device/{hostname}` (per src/twin/routes/topology.py).
// Field names mirror what Neo4j returns; lat/lon adapted from
// `latitude`/`longitude` server-side.

export interface Device {
  hostname: string;
  site: string | null;
  region: string | null;
  vendor: string;
  role: string;
  oper_status: "UP" | "DOWN" | "DEGRADED";
  admin_status: "UP" | "DOWN";
  os_version: string | null;
  management_ip: string | null;
  loopback_ip: string | null;
}

export interface Link {
  device_a: string;
  device_b: string;
  link_type: string;
  bandwidth_gbps: number;
  local_interface: string | null;
  remote_interface: string | null;
  oper_status: "UP" | "DOWN" | "DEGRADED" | null;
  isis_metric: number | null;
  ospf_cost: number | null;
}

export interface Site {
  id: string;
  city: string;
  country: string;
  region: string;
  lat: number;
  lon: number;
}

// Diagnosis / plan / safety — shape per prompts/troubleshooting/v1_schema.json
// `final_output` block + docs_netgraph/10-ui_component_contracts.md
// § Diagnostics tab. Backend endpoints (e.g. /agents/diagnose,
// /agents/situations/{id}/diagnosis) land during Iter 7; until then
// useDiagnosis() returns a fixture so the surface can be laid out.

export type FaultCategory =
  | "Physical"
  | "Hardware"
  | "L2"
  | "L3 Routing"
  | "MPLS"
  | "Capacity"
  | "Performance"
  | "Security"
  | "Virtual"
  | "5G Core"
  | "Configuration"
  | "Optical";

export interface EvidenceItem {
  source: "twin" | "historian" | "wiki" | "rag" | "alarm";
  summary: string;
  reference: string;
}

export interface Diagnosis {
  primary_device: string;
  primary_interface: string | null;
  fault_category: FaultCategory;
  root_cause_description: string;
  confidence: Confidence;
  evidence: EvidenceItem[];
  proposed_intent: string | null;
  proposed_params: Record<string, unknown> | null;
  rationale: string;
  markdown_response: string;
}

export interface EvidenceStep {
  step: number;
  node:
    | "entry"
    | "prefetch"
    | "planning"
    | "reasoning"
    | "tool_exec"
    | "validation"
    | "safety"
    | "approval"
    | "execute"
    | "confirm"
    | "close";
  started_at: ISOString;
  ended_at: ISOString;
  details: Record<string, unknown>;
  tool_calls?: { name: string; arguments: Record<string, unknown> }[];
}

export interface Plan {
  plan_id: string;
  intent: string;
  device: string;
  vendor: string;
  params: Record<string, unknown>;
  rendered_commands: string[];
  reversal_intent: string | null;
  non_rollbackable: boolean;
  expires_at: ISOString;
}

export interface SafetyResult {
  status: "OK" | "BLOCKED" | "OVERRIDE_REQUIRED";
  preconditions_checked: { expression: string; passed: boolean }[];
  blocked_by: { expression: string; triggered: boolean }[];
  warnings: string[];
  constraint_version: string;
}

// Audit chain — shape per src/agents/audit/{chain,events}.py +
// docs_netgraph/10-ui_component_contracts.md § Audit tab. Backend
// `/agents/audit/*` lands Iter 7; useAudit() ships a fixture meanwhile.

export interface AuditEvent {
  seq: number;
  prev_hash: string;
  event_type: string;
  situation_id: string | null;
  agent: string | null;
  actor: string | null;
  payload: Record<string, unknown>;
  recorded_at: ISOString;
  this_hash: string;
}

export interface ChainVerificationResult {
  // Shape matches src/agents/runs/routes.py:audit_verify (GET).
  ok: boolean;
  total_rows: number;
  first_break_at_seq: number | null;
}

// HITL approval — request shape per src/agents/approval/routes.py
// `ApprovalRequest`. The 10-ui_component_contracts.md spec mentions
// `POST /approval/{plan_id}/approve` but the LIVE Iter 6 backend
// uses `POST /approval/grant` + `POST /approval/deny` with plan_id
// in the body. We track the live shape.

export interface ApprovalRequest {
  // operator is NOT sent — the backend resolves it from the signed
  // session cookie. Sending it from the client used to forge audit
  // rows (audit finding 2026-06-02).
  plan_id: string;
  reason?: string;
  situation_id?: string;
}

export interface ApprovalResponse {
  ok: boolean;
  plan_id: string;
  decision: "granted" | "denied";
  // Single-use bearer token returned ONCE on grant; the UI uses it to
  // call `/napi/execute`. Never re-readable from the server.
  approval_token?: string;
  expires_at?: ISOString;
}

// Capacity forecasting — shape per src/twin/forecast.py CapacityForecast.
// `/forecast/device/{hostname}` + `/forecast/capacity` LIVE in Iter 4.

export type ForecastAction =
  | "no_action"
  | "monitor"
  | "investigate"
  | "expand_capacity"
  | "reengineer";

export interface CapacityForecast {
  device: string;
  metric: string;
  current_value: number;
  slope_per_hour: number;
  r_squared: number;
  breach_threshold_pct: number;
  will_breach: boolean;
  eta_hours: number | null;
  eta_iso: string | null;
  recommended_action: ForecastAction;
}

// Alarm predictions — shape per docs_netgraph/10-ui_component_contracts.md
// § Predictive tab. Backend `/agents/predictions` lands Iter 7.8; until
// then usePredictions() returns a deterministic fixture.

export interface AlarmPrediction {
  id: string;
  device: string;
  metric: string;
  predicted_alarm_type: string;
  eta_hours: number;
  confidence: number;          // 0..1
  recommended_preaction: string;
  rationale: string;
  slope_per_hour: number;
  r_squared: number;
  acknowledged: boolean;
}

// What-if — shape per src/twin/whatif/{mutations,engine}.py. The LIVE
// backend route is `POST /twin/what-if` with body `{ mutations: [...] }`
// → `ImpactReport.to_dict()` shape (mutations + broken_paths +
// rerouted_paths + capacity_warnings + affected_devices + summary).

export type MutationKind =
  | "device_down"
  | "device_up"
  | "link_down"
  | "link_up"
  | "link_metric_change"
  | "site_down"
  | "add_link"
  | "link_upgrade"
  | "service_provisioning";

export type RoutingMode = "isis" | "sr_policy" | "flex_algo";

// Wire shape — keys mirror src/twin/whatif/mutations.py:Mutation
// (Pydantic v2). `extra` allows future-proof passthrough; we never set it.
export interface MutationRequest {
  kind: MutationKind;
  device?: string;
  site?: string;
  link_a?: string;
  link_b?: string;
  metric?: number;
  new_role?: string;
  new_vendor?: string;
  new_link_type?: string;
  new_bandwidth_gbps?: number;
  service_src?: string;
  service_dst?: string;
  requested_bandwidth_gbps?: number;
  sla_target_latency_ms?: number;
  routing_mode?: RoutingMode;
  flex_algo_id?: number;
}

export interface ImpactReport {
  mutations: Record<string, unknown>[];
  broken_paths: Record<string, unknown>[];
  rerouted_paths: Record<string, unknown>[];
  capacity_warnings: Record<string, unknown>[];
  affected_devices: string[];
  summary: Record<string, unknown>;
}

// TMF629 / TMF638 — operator UI mapped shapes. Backend returns the
// `@type` / `relatedParty` / `serviceCharacteristic` envelopes from
// src/twin/routes/tmf.py; we adapt them so component code stays
// camelCase-free.

export type SlaTier = "gold" | "silver" | "bronze" | string;

export interface Customer {
  id: string;
  name: string;
  status: string;
  sla_tier: SlaTier | null;
  region: string | null;
  country: string | null;
  language: string | null;
  current_nps: number | null;
  contract_monthly_eur: number | null;
}

export interface CustomerService {
  id: string;
  name: string;
  service_type: string;
  state: string;
  bandwidth_gbps: number | null;
  sla_target_avail: number | null;
  sla_target_latency_ms: number | null;
  primary_path: string | null;
  backup_path: string | null;
  ingress_device: string | null;
  egress_device: string | null;
  customer_id: string | null;
}

// Customer Ops Agent output (`final_output`) — shape per
// prompts/customer_ops/v1_schema.json. Backend lookup endpoint lands
// Iter 7.8 (`/agents/runs?agent=customer_ops`); until then we render
// from a fixture keyed by customer id.

export type ImpactSeverity = "high" | "medium" | "low";

export interface ImpactedCustomerRow {
  customer_id: string;
  service_id: string;
  service_class?: string;
  impact_severity: ImpactSeverity;
  severity_rationale: string;
}

export interface SlaRenegotiationProposal {
  service_id: string;
  current_target: Record<string, unknown>;
  suggested_target: Record<string, unknown>;
  justification: string;
}

export interface CustomerOpsRun {
  customer_id: string;
  recorded_at: ISOString;
  impacted_customers: ImpactedCustomerRow[];
  sla_renegotiation_proposals: SlaRenegotiationProposal[];
}

// Agents health — shape per src/agents/main.py:34
// `{ "agents": ["troubleshooting", "alarm_prediction", ...] }`. Last-run
// + queue depth + recent counts come from `/agents/runs` which lands
// Iter 7.8 — until then we render names + status="idle".

export type AgentName =
  | "troubleshooting"
  | "alarm_prediction"
  | "capacity_management"
  | "config_management"
  | "customer_ops"
  | "network_planning"
  | "wiki_maintainer";

export type AgentRunStatus = "idle" | "running" | "error";

export interface AgentTile {
  name: string;
  status: AgentRunStatus;
  queue_depth: number | null;
  recent_successful: number | null;
  recent_failed: number | null;
  success_rate_pct: number | null;
  avg_latency_ms: number | null;
  last_run_at: ISOString | null;
}
