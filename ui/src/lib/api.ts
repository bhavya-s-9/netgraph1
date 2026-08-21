// Thin client around Twin / Sim / Splunk / NAPI-Read / NAPI-Write / Agents.

const TWIN = '/twin';
const SIM = '/sim';
const SPLUNK = '/splunk';
const NAPI_READ = '/napi/read';
const NAPI_WRITE = '/napi/write';
const AGENTS = '/agents';

export async function getJson<T>(path: string): Promise<T> {
  const r = await fetch(path);
  if (!r.ok) throw new Error(`${path}: ${r.status}`);
  return r.json() as Promise<T>;
}

export async function postJson<T>(path: string, body: unknown): Promise<T> {
  const r = await fetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  if (!r.ok) throw new Error(`${path}: ${r.status}`);
  return r.json() as Promise<T>;
}

// ───────────────────────────── tile types ─────────────────────────────

export interface TileMetric {
  label: string;
  value: number | string;
  sub_label?: string | null;
  severity?: 'neutral' | 'good' | 'warn' | 'critical';
}

export interface TileItem {
  primary: string;
  secondary?: string | null;
  badge?: string | null;
  severity?: 'neutral' | 'good' | 'warn' | 'critical';
  href?: string | null;
}

export interface Tile {
  id: string;
  title: string;
  subtitle: string;
  metrics: TileMetric[];
  items: TileItem[];
}

export interface DashboardPayload {
  tiles: Tile[];
}

// ───────────────────────────── POP graph ─────────────────────────────

export interface PopNode {
  id: string;
  city: string;
  country: string | null;
  region: string | null;
  lat: number | null;
  lon: number | null;
  tier: number | null;
  device_count: number;
  service_count: number;
  customer_count: number;
  total_bandwidth_gbps: number;
  max_link_utilisation_pct: number;
  blast_radius_score: number;
  severity: 'good' | 'warn' | 'critical';
}

export interface PopEdge {
  a: string;
  b: string;
  link_count: number;
  total_capacity_gbps: number;
  max_utilisation_pct: number;
  carriers: string[];
  link_types: string[];
  severity: 'good' | 'warn' | 'critical';
}

export interface PopGraphPayload {
  pops: PopNode[];
  edges: PopEdge[];
}

export interface PopDetailDevice {
  hostname: string;
  role: string;
  vendor: string;
  site_id: string;
}

export interface PopDetailLink {
  link_id: string;
  a: string;
  b: string;
  link_type: string;
  link_role: string;
  capacity_gbps: number;
  utilisation_pct: number;
  carrier_id: string | null;
  severity: 'good' | 'warn' | 'critical';
}

export interface PopDetailCustomer {
  id: string;
  name: string;
  tier: string;
  service_count: number;
  total_bandwidth_gbps: number;
  total_monthly_eur: number;
}

export interface PopDetailService {
  id: string;
  customer_id: string;
  customer_name: string;
  service_class: string;
  bandwidth_gbps: number;
  endpoint_a_pop: string;
  endpoint_b_pop: string;
  monthly_recurring_charge_eur: number;
}

// ───────────────────────────── Pre-Sales quote ─────────────────────────────

export interface QuotePathRow {
  rank: number;
  nodes: string[];
  hop_count: number;
  total_latency_ms: number;
  bottleneck_gbps: number;
  bottleneck_link_id: string | null;
  total_metric: number;
  carriers: string[];
  srlgs: string[];
  passes_demand: boolean;
  violates_carrier_filter: boolean;
  meets_required_carriers: boolean;
  violates_latency_bound: boolean;
}
export interface QuoteCustomer {
  id: string; name: string; tier: string;
  industry: string; region: string;
  is_anchor: boolean; headquarters_pop: string;
  contract_years: number; churn_risk: string;
  expansion_signals: string;
}
export interface QuoteServiceOnCorridor {
  service_id: string; customer_id: string; customer_name: string;
  customer_tier: string; is_anchor: boolean;
  service_class: string; bandwidth_gbps: number;
  monthly_recurring_charge_eur: number;
}
export interface QuotePreview {
  request: Record<string, unknown>;
  src_resolved: string;
  dst_resolved: string;
  corridor: string;
  customer: QuoteCustomer | null;
  paths: QuotePathRow[];
  feasibility: {
    feasible: boolean;
    binding_constraints: string[];
    relaxation_suggestions: string[];
    n_chosen_paths: number;
    chosen_bottleneck_gbps: number[];
  };
  sellable_bandwidth: {
    redundancy_mode: string;
    max_gbps: number;
    limiting_link_id: string | null;
    per_class: Record<string, number>;
  };
  diversity: {
    srlg_disjoint: boolean;
    edge_disjoint: boolean;
    shared_srlgs: string[];
    primary_bottleneck_gbps: number;
    primary_latency_ms: number | null;
    primary_nodes: string[];
    backup_bottleneck_gbps: number;
    backup_latency_ms: number | null;
    backup_nodes: string[];
  } | null;
  services_on_corridor: {
    n_services: number;
    anchor_count: number;
    customer_count: number;
    total_committed_gbps: number;
    total_monthly_eur: number;
    services: QuoteServiceOnCorridor[];
  };
  schrems: {
    evaluated: boolean;
    customer_country: string | null;
    cloud_zone_id: string | null;
    cloud_zone_country: string | null;
    is_eu_customer: boolean;
    blocks: boolean;
    implicit_jurisdictions?: string[];
    reason: string;
  };
  history: {
    customer_id: string | null;
    corridor: string;
    credits_eur: number;
    incident_count: number;
    recommend_srlg_disjoint: boolean;
  };
  price: {
    per_gbps_rate_eur: number;
    estimated_mrc_eur: number;
    budget_eur: number;
    fits: boolean;
    discount_required_pct: number;
    bundle_eligible: boolean;
    term_months: number;
    tcv_eur: number;
  };
  risks: Array<{ sev: 'critical' | 'warn' | 'info'; msg: string }>;
  verdict: {
    label: 'SELL' | 'HOLD' | 'BLOCK';
    sev: 'ok' | 'warn' | 'critical';
    rationale: string;
  };
}

export interface PopDetailPayload {
  pop: {
    id: string;
    city: string;
    country: string;
    region: string;
    lat: number;
    lon: number;
    tier: number;
    timezone: string;
  };
  device_count: number;
  devices: PopDetailDevice[];
  internal_links: PopDetailLink[];
  external_links: PopDetailLink[];
  customers: PopDetailCustomer[];
  services: PopDetailService[];
  service_count: number;
}

// ───────────────────────────── twin ─────────────────────────────

export const twinAPI = {
  listDevices: () => getJson<any[]>(`${TWIN}/topology/devices`),
  listLinks: () => getJson<any[]>(`${TWIN}/topology/links`),
  listLinkViews: () => getJson<any[]>(`${TWIN}/topology/link-views`),
  popGraph: () => getJson<PopGraphPayload>(`${TWIN}/topology/pop-graph`),
  popDetail: (popId: string) =>
    getJson<PopDetailPayload>(`${TWIN}/topology/pop/${encodeURIComponent(popId)}/detail`),
  quotePreview: (body: Record<string, unknown>) =>
    postJson<QuotePreview>(`${TWIN}/quote/preview`, body),
  listProducts: () => getJson<any[]>(`${TWIN}/catalog/products`),
  listPops: () => getJson<any[]>(`${TWIN}/catalog/pops`),
  listCarriers: () => getJson<any[]>(`${TWIN}/catalog/carriers`),
  listBundles: () => getJson<any[]>(`${TWIN}/catalog/bundles`),
  listJurisdictions: () => getJson<any[]>(`${TWIN}/catalog/jurisdictions`),
  listCustomers: (limit = 100, offset = 0) =>
    getJson<any[]>(`${TWIN}/customers?limit=${limit}&offset=${offset}`),
  getCustomer: (id: string) => getJson<any>(`${TWIN}/customers/${id}`),
  customerServices: (id: string) => getJson<any[]>(`${TWIN}/customers/${id}/services`),
  listServices: (filters: { q?: string; customer_id?: string; limit?: number } = {}) => {
    const params = new URLSearchParams();
    if (filters.q) params.set('q', filters.q);
    if (filters.customer_id) params.set('customer_id', filters.customer_id);
    if (filters.limit) params.set('limit', String(filters.limit));
    const qs = params.toString();
    return getJson<any[]>(`${TWIN}/services${qs ? `?${qs}` : ''}`);
  },
  getServiceDetail: (id: string) => getJson<any>(`${TWIN}/services/${encodeURIComponent(id)}`),
  activeMaintenance: () => getJson<any[]>(`${TWIN}/maintenance/active`),
  upcomingMaintenance: () => getJson<any[]>(`${TWIN}/maintenance/upcoming`),
  health: () => getJson<{ status: string }>(`${TWIN}/health`),

  // dashboards
  presalesDashboard: () => getJson<DashboardPayload>(`${TWIN}/dashboard/presales`),
  whatifDashboard: () => getJson<DashboardPayload>(`${TWIN}/dashboard/whatif`),
  postsalesDashboard: () => getJson<DashboardPayload>(`${TWIN}/dashboard/postsales`),
  dashboardCadences: () => getJson<Record<string, number>>(`${TWIN}/dashboard/cadences`),

  // audit
  auditVerify: () => getJson<{ ok: boolean; checked: number; head_hash: string; reason: string | null }>(`/audit/verify`),
  auditHead: () => getJson<{ head_hash: string; record_count: number }>(`/audit/head`),
  trustPanel: () => getJson<TrustPanelPayload>(`/audit/trust-panel`),
};

export interface TrustPanelPayload {
  model_card: Record<string, string | number | boolean>;
  audit_chain: {
    head_hash: string;
    ok: boolean;
    checked_records: number;
    first_bad_seq: number | null;
    reason: string | null;
  };
  solver_vs_reality: {
    sample_count: number;
    mean_agreement: number;
    median_agreement: number;
    min_agreement?: number;
    max_agreement?: number;
  };
  override_count_30d: number;
  fail_accumulator: {
    total: number;
    by_reason: Record<string, number>;
    by_agent: Record<string, number>;
  };
}

export const simAPI = {
  health: () => getJson<{ status: string }>(`${SIM}/health`),
};

// ───────────────────────────── Splunk Adapter ─────────────────────────────

export interface SplunkEventRow {
  trace_id?: string;
  tenant_id?: string;
  device?: string;
  hostname?: string;
  site?: string;
  code?: string;
  category?: string;
  severity?: string;
  sourcetype?: string;
  message?: string;
  msg?: string;
  timestamp?: string | number;
  [k: string]: unknown;
}

export interface SplunkStats {
  auth_mode: string;
  queue: { capacity: number; size: number; enqueued: number; processed: number; overflow: number; failed: number };
  dedup: { accepted: number; dropped_port: number; dropped_device: number; dropped_site: number };
  bus: { size: number; hot_size: number; published: number; is_healthy: boolean };
  [k: string]: unknown;
}

export const splunkAPI = {
  recent: (limit = 100, tenantId?: string) => {
    const q = new URLSearchParams({ limit: String(limit) });
    if (tenantId) q.set('tenant_id', tenantId);
    return getJson<SplunkEventRow[]>(`${SPLUNK}/recent?${q}`);
  },
  stats: () => getJson<SplunkStats>(`${SPLUNK}/stats`),
  sourcetypes: () => getJson<{ known: string[] }>(`${SPLUNK}/sourcetypes`),
};

// ───────────────────────────── NAPI-Read ─────────────────────────────

export const napiReadAPI = {
  health: () => getJson<{ status: string }>(`${NAPI_READ}/health`),
};

// ───────────────────────────── NAPI-Write ─────────────────────────────

export interface IssueTokenRequest {
  operator: string;
  role: string;
  scope: string;
  emergency?: boolean;
}

export interface IssuedToken {
  token_id: string;
  raw_token: string;
  role: string;
  scope: string;
  expires_at: string;
}

export interface ValidateIntentResponse {
  ok: boolean;
  errors: string[];
}

export interface ExecuteIntentRequest {
  intent: unknown;
  rollback_intent?: unknown;
  change_id: string;
  operator: string;
  approval_token_id: string;
  approval_raw_token: string;
  services_to_watch: string[];
  touches_backbone?: boolean;
  network_team_approval_id?: string | null;
  nso_sync_state?: Record<string, string> | null;
  overrides?: Record<string, string> | null;
  verification_window_seconds?: number;
  probe_interval_seconds?: number;
  degraded_threshold_seconds?: number;
  degraded_services_threshold?: number;
}

export interface ExecuteIntentResponse {
  push_id: string;
  state: string;
  rollback_push_id: string | null;
  gates: Array<{ name: string; status: string; detail: string; override_reason: string | null }>;
  record: any;
}

export const napiWriteAPI = {
  health: () => getJson<{ status: string }>(`${NAPI_WRITE}/health`),
  validateIntent: (intent: unknown) =>
    postJson<ValidateIntentResponse>(`${NAPI_WRITE}/intents/validate`, { intent }),
  executeIntent: (req: ExecuteIntentRequest) =>
    postJson<ExecuteIntentResponse>(`${NAPI_WRITE}/intents/execute`, req),
  issueToken: (req: IssueTokenRequest) =>
    postJson<IssuedToken>(`${NAPI_WRITE}/approval/issue`, req),
  listChanges: (filters: { change_id?: string; state?: string } = {}) => {
    const q = new URLSearchParams();
    if (filters.change_id) q.set('change_id', filters.change_id);
    if (filters.state) q.set('state', filters.state);
    return getJson<{ count: number; records: any[] }>(`${NAPI_WRITE}/changes?${q.toString()}`);
  },
  getChange: (pushId: string) =>
    getJson<any>(`${NAPI_WRITE}/changes/${encodeURIComponent(pushId)}`),
  intentKinds: () => getJson<any>(`${NAPI_WRITE}/intent-kinds`),
};

// ───────────────────────────── Agents ─────────────────────────────

export interface AgentRunRequest {
  prompt: string;
  context?: Record<string, unknown>;
  model?: string;   // optional per-request LLM override
}

export interface AgentMentions {
  pops: string[];
  devices: string[];
  link_ids: string[];
  service_ids: string[];
  customer_ids: string[];
}

export interface PathOption {
  label: string;
  nodes: string[];
  pops: string[];
  link_ids: string[];
  total_latency_ms: number | null;
  bottleneck_gbps: number | null;
  hop_count: number;
  feasible: boolean | null;
  chosen: boolean;
  carriers: string[];
}

export interface AgentRunResponse {
  agent_name: string;
  response_id: string;
  trace_id?: string | null;
  markdown: string;
  abstain: boolean;
  abstain_reason?: string | null;
  duration_ms?: number;
  tool_calls?: Array<{ tool: string; arguments: unknown; result_keys: string[] }>;
  intent_matched_keywords?: string[];
  mentions?: AgentMentions;
  path_options?: PathOption[];
  model?: string | null;
}

export interface ModelSpec {
  name: string;
  model_id: string;
  api_base: string | null;
  has_key: boolean;
}

export interface ModelsListResponse {
  default: string | null;
  models: ModelSpec[];
}

// ─────────────────────────── Dashboard ───────────────────────────

export type Severity = 'good' | 'warn' | 'critical';

export interface DashboardSummary {
  as_of: string;
  severity: Severity;
  network: {
    pops: number;
    customers: number;
    anchor_customers: number;
    services: number;
  };
  devices: {
    online: number;
    offline: number;
    total: number;
  };
  active_faults: {
    n_cuts: number;
    n_services_at_risk: number;
    n_breaches_pending: number;
    credit_exposure_eur: number;
  };
  snow: {
    open_incidents: number;
    engineers_dispatched: number;
    change_tickets_total: number;
    change_draft: number;
    change_scheduled: number;
    change_in_progress: number;
    change_completed: number;
  };
  events_last_24h: {
    n_events: number;
    by_severity: Record<string, number>;
    top_codes: Record<string, number>;
    top_sites: Record<string, number>;
    oldest_at: string | null;
    newest_at: string | null;
  };
}

export interface TimelineBucket {
  hour_offset: number;
  hour_start: string;
  error: number;
  warning: number;
  notice: number;
  info: number;
  other: number;
  total: number;
}

export interface DashboardTimeline {
  as_of: string;
  hours: number;
  buckets: TimelineBucket[];
  peak_total: number;
}

export interface SnowIncident {
  inc_id: string;
  state: string;
  affected_link_ids: string[];
  affected_device_hostnames: string[];
  field_engineer_dispatched: boolean;
  opened_at: string;
  age_minutes: number;
  short_description: string;
}

export interface SnowChangeTicket {
  change_id: string;
  service_id: string;
  customer_id: string;
  state: string;
  summary: string;
  requires_two_person_approval: boolean;
  approvers: string[];
  requested_window_start: string | null;
  requested_window_end: string | null;
  affected_link_ids: string[];
}

export interface MaintWindow {
  id: string;
  starts_at: string;
  ends_at: string;
  n_devices: number;
  n_links: number;
  affected_devices: string[];
  affected_links: string[];
}

export interface DashboardIncidents {
  as_of: string;
  open_incidents: SnowIncident[];
  change_tickets: {
    active: SnowChangeTicket[];
    recently_completed: SnowChangeTicket[];
  };
  upcoming_maintenance: MaintWindow[];
}

export interface DowntimeRow {
  link_id: string;
  a: string | null;
  b: string | null;
  started_at: string | null;
  heals_at: string | null;
  remaining_hours: number;
  n_alternate_paths: number;
  alt_latencies_ms: number[];
  isolated: boolean;
}

export interface DashboardDowntime {
  as_of: string;
  n_active_cuts: number;
  total_alternate_paths: number;
  cuts_with_no_alternate: number;
  per_cut: DowntimeRow[];
}

export interface RecentEvent {
  // Real events from the Splunk adapter carry `occurred_at` + `received_at`.
  // `timestamp` is kept for cross-version compat with any older callers.
  occurred_at?: string;
  received_at?: string;
  timestamp?: string;
  device?: string;
  site?: string;
  code?: string;
  severity?: string;
  message?: string;
  link_id?: string;
}

export interface FaultTicketAffectedRow {
  customer_name?: string;
  customer_tier?: string;
  service_class?: string;
  monthly_charge_eur?: number;
  would_breach_sla?: boolean;
  estimated_credit_eur?: number;
}

export interface FaultTicket {
  link_id: string;
  a: string | null;
  b: string | null;
  started_at: string | null;
  heals_at: string | null;
  remaining_hours: number;
  n_services: number;
  n_customers: number;
  n_breaches: number;
  credit_eur: number;
  anchor_customers_hit: number;
  top_affected: FaultTicketAffectedRow[];
}

export interface DashboardFaultsResponse {
  as_of: string;
  n_tickets: number;
  total_credit_exposure_eur: number;
  total_services_at_risk: number;
  tickets: FaultTicket[];
}

export const dashboardAPI = {
  summary: () => getJson<DashboardSummary>('/dashboard/summary'),
  faults: () => getJson<DashboardFaultsResponse>('/dashboard/faults'),
  timeline: (hours = 24) => getJson<DashboardTimeline>(`/dashboard/timeline?hours=${hours}`),
  incidents: () => getJson<DashboardIncidents>('/dashboard/incidents'),
  downtime: () => getJson<DashboardDowntime>('/dashboard/downtime'),
  recentEvents: (limit = 30) => getJson<RecentEvent[]>(`${SPLUNK}/recent?limit=${limit}`),
};

// ─────────────────────────── Entity drawer ───────────────────────────

export const entityAPI = {
  get: (kind: string, id: string) =>
    getJson<Record<string, unknown>>(
      `/entity/${encodeURIComponent(kind)}/${encodeURIComponent(id)}`,
    ),
};

// All orchestrator routes are mounted under `/agents/*` so the vite proxy
// (which forwards `/agents/*` → :8006) can reach them.
export const agentsAPI = {
  list: () => getJson<{ agents: Array<{ name: string; description: string }> }>(
    `${AGENTS}/list`,
  ),
  models: () => getJson<ModelsListResponse>(`${AGENTS}/models`),
  run: (name: string, req: AgentRunRequest & { model?: string }) =>
    postJson<AgentRunResponse>(`${AGENTS}/${encodeURIComponent(name)}/run`, req),
  orchestrate: (req: AgentRunRequest & { model?: string }) =>
    postJson<OrchestrateResponse>(`${AGENTS}/orchestrate`, req),
};

// ─── Persistent discussions ────────────────────────────────────────
const DISCUSSIONS = '/discussions';

export interface DiscussionSummary {
  id: string;
  title: string;
  created_at: number;
  updated_at: number;
  pinned_agent: string | null;
  turn_count: number;
}
export interface DiscussionTurn {
  role: 'user' | 'agent';
  markdown: string;
  at: number;
  agent_name?: string | null;
  trace_id?: string | null;
}
export interface Discussion extends DiscussionSummary {
  turns: DiscussionTurn[];
}

export const discussionsAPI = {
  list: () => getJson<{ discussions: DiscussionSummary[] }>(DISCUSSIONS),
  create: (body: { pinned_agent?: string | null; title?: string | null }) =>
    postJson<Discussion>(DISCUSSIONS, body),
  get: (id: string) => getJson<Discussion>(`${DISCUSSIONS}/${encodeURIComponent(id)}`),
  appendTurn: (id: string, body: DiscussionTurn) =>
    postJson<Discussion>(`${DISCUSSIONS}/${encodeURIComponent(id)}/turns`, body),
  delete: async (id: string) => {
    const r = await fetch(`${DISCUSSIONS}/${encodeURIComponent(id)}`, { method: 'DELETE' });
    if (!r.ok) throw new Error(`delete ${id}: ${r.status}`);
    return r.json();
  },
};

export interface OrchestrateResponse {
  needs_clarification: boolean;
  question: string | null;
  intents: Array<{ agent_name: string; score: number; matched_keywords: string[] }>;
  responses: AgentRunResponse[];
  explanation?: string;
}
