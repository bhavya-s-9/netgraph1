// Sim Console API client — talks ONLY to the simulator backend.
// Per docs_netgraph/08-design_plan.md § "Two distinct UIs" and
// docs_netgraph/03-transport_contracts.md § CORS: the sim backend rejects the
// operator origin and vice versa. Do NOT import ingest/twin/napi/agents URLs
// here.
//
// Shapes match real backend responses observed in src/sim/routes/*. Where the
// design plan promised features the backend has not yet shipped (TMF-676
// tickets, telemetry-tail WS, audit-chain write on destructive actions,
// scenario chain endpoint), the client either omits the field or simulates
// client-side — see iter status "Iter 9 open contradictions".

export const SIM_BASE = "http://127.0.0.1:8001";
export const SIM_WS_BASE = "ws://127.0.0.1:8001";

export const TENANT_HEADER = "X-Tenant-Id";
export const INTER_SERVICE_HEADER = "X-Inter-Service-Key";
const DEFAULT_TENANT = "00000000-0000-0000-0000-000000000001";

function interServiceKey(): string {
  // Dev fallback to `local-dev-shared-key` so the sim console works
  // out-of-the-box on a fresh checkout. Production must set
  // `VITE_INTER_SERVICE_KEY` in the build env.
  const explicit = import.meta.env.VITE_INTER_SERVICE_KEY as
    | string
    | undefined;
  if (explicit) return explicit;
  return import.meta.env.DEV ? "local-dev-shared-key" : "";
}

export function simFetch(
  path: string,
  init: RequestInit = {},
): Promise<Response> {
  const headers = new Headers(init.headers);
  headers.set(TENANT_HEADER, DEFAULT_TENANT);
  const key = interServiceKey();
  if (key) headers.set(INTER_SERVICE_HEADER, key);
  if (init.body !== undefined) headers.set("Content-Type", "application/json");
  return fetch(`${SIM_BASE}${path}`, {
    ...init,
    headers,
    credentials: init.credentials ?? "include",
  });
}

export async function getHealth(): Promise<{
  status: string;
  process?: string;
}> {
  const r = await simFetch("/health");
  if (!r.ok) throw new Error("sim unhealthy");
  return r.json();
}

// ---- Sim info / manifest (real endpoint: /sim/info, NOT /manifest) ----------

export interface SimInfo {
  ready: boolean;
  seed?: number;
  profile?: string;
  devices?: number;
  links?: number;
  customers?: number;
  services?: number;
  topology_hash?: string;
  sites_hash?: string;
}

export async function getSimInfo(signal?: AbortSignal): Promise<SimInfo> {
  const r = await simFetch("/sim/info", { signal });
  if (!r.ok) throw new Error(`sim/info failed: ${r.status}`);
  return r.json();
}

// ---- Fault catalogue + injection control plane -----------------------------

export interface PrimaryAlarm {
  alarm_type: string;
  primacy: number;
  // Other fields exist on backend but the UI doesn't render them yet.
  [key: string]: unknown;
}

export interface FaultCatalogueEntry {
  fault_id: string;
  category: string;
  severity: string;
  urgency: string;
  applicable_roles: string[];
  applicable_vendors: string[];
  primary_alarm: PrimaryAlarm;
  intent_for_resolution: string | null;
  description: string;
}

export interface FaultCatalogueResponse {
  version: string;
  count: number;
  fault_ids: string[];
  faults: FaultCatalogueEntry[];
}

export async function getFaultCatalogue(signal?: AbortSignal): Promise<FaultCatalogueResponse> {
  const r = await simFetch("/sim/faults/catalogue", { signal });
  if (!r.ok) throw new Error(`catalogue fetch failed: ${r.status}`);
  return r.json();
}

// ActiveFault is the row shape rendered by the Sim Console. Sourced
// exclusively from the internal-truth WebSocket via
// lib/active_faults_store.ts — there is intentionally no HTTP client
// function for /sim/faults/active here. That endpoint exposes
// ground truth and should remain WS-gated by the inter-service key.
export interface ActiveFault {
  fault_id: string;
  primary_device: string;
  primary_interface: string | null;
  injected_at: string;
  cascade_scheduled: number;
}

export interface InjectFaultRequest {
  fault_id: string;
  target_hostname: string;
  target_interface?: string | null;
  duration_seconds?: number | null;
}

export interface InjectFaultResponse {
  status: "injected";
  fault_id: string;
  primary_device: string;
  primary_interface: string | null;
  injected_at: string;
  scheduled_cascade_fires: number;
}

export async function injectFault(
  req: InjectFaultRequest,
): Promise<InjectFaultResponse> {
  const r = await simFetch("/sim/faults/inject", {
    method: "POST",
    body: JSON.stringify(req),
  });
  if (!r.ok) {
    const detail = await r.text().catch(() => "");
    throw new Error(`inject failed: ${r.status} ${detail}`);
  }
  return r.json();
}

export interface FaultPreviewResponse {
  fault_id: string;
  target_hostname: string;
  target_interface: string;
  fault_severity: string;
  primary_alarm: {
    type: string;
    target: string;
    primacy: number;
    syslog_per_vendor: Record<string, string>;
    snmp_per_vendor: Record<string, { oid: string; varbinds: Record<string, unknown>; alarm_type: string; severity: string }>;
  };
  cascade_steps: Array<{
    alarm: string;
    primacy: number;
    delay_ms: number;
    target_selector: string;
    conditional: string | null;
  }>;
  applicable_vendors: string[];
}

export async function previewFault(req: {
  fault_id: string;
  target_hostname: string;
  target_interface?: string | null;
  vendor?: string | null;
}): Promise<FaultPreviewResponse> {
  const r = await simFetch("/sim/faults/preview", {
    method: "POST",
    body: JSON.stringify(req),
  });
  if (!r.ok) {
    const detail = await r.text().catch(() => "");
    throw new Error(`preview failed: ${r.status} ${detail}`);
  }
  return r.json();
}

export interface ClearFaultRequest {
  target_hostname: string;
  cleared_by?: string;
}

export interface ClearFaultResponse {
  status: "cleared" | "no_active_fault";
  fault_id?: string;
  primary_device: string;
  cleared_at?: string | null;
  cleared_by?: string;
}

export async function clearFault(
  req: ClearFaultRequest,
): Promise<ClearFaultResponse> {
  const body = { cleared_by: "sim_console_ui", ...req };
  const r = await simFetch("/sim/faults/clear", {
    method: "POST",
    body: JSON.stringify(body),
  });
  if (!r.ok) throw new Error(`clear failed: ${r.status}`);
  return r.json();
}

// ---- Sim state reset (real response is {status: "rebuilt"}) -----------------

export async function resetSim(): Promise<{ status: string }> {
  const r = await simFetch("/sim/reset", { method: "POST" });
  if (!r.ok) throw new Error(`reset failed: ${r.status}`);
  return r.json();
}

// ---- Topology + BSS reads --------------------------------------------------

export interface SiteRecord {
  id: string;
  city: string;
  country: string;
  region: string;
  lat: number;
  lon: number;
  weather_zone: string;
  tier: string;
  timezone: string;
}

export async function getSites(signal?: AbortSignal): Promise<SiteRecord[]> {
  const r = await simFetch("/sim/topology/sites", { signal });
  if (!r.ok) throw new Error(`sites fetch failed: ${r.status}`);
  const env = (await r.json()) as { items: SiteRecord[] };
  return env.items;
}

export interface DeviceRecord {
  hostname: string;
  site: string;
  region: string;
  vendor: string;
  role: string;
  os_version: string;
  tier: string;
  admin_status: string;
  oper_status: string;
  management_ip: string;
  loopback_ip: string;
  loopback_ipv6: string | null;
  bgp_as: number;
  interface_count: number;
}

export interface DevicePage {
  total: number;
  items: DeviceRecord[];
}

export async function getDevices(
  params: {
    site?: string;
    role?: string;
    vendor?: string;
    limit?: number;
    offset?: number;
  } = {},
  signal?: AbortSignal,
): Promise<DevicePage> {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "") qs.set(k, String(v));
  }
  const r = await simFetch(`/sim/topology/devices?${qs}`, { signal });
  if (!r.ok) throw new Error(`devices fetch failed: ${r.status}`);
  return r.json();
}

export async function getDevice(hostname: string): Promise<DeviceRecord> {
  const r = await simFetch(`/sim/topology/device/${encodeURIComponent(hostname)}`);
  if (!r.ok) throw new Error(`device fetch failed: ${r.status}`);
  return r.json();
}

export interface LinkRecord {
  device_a: string;
  device_b: string;
  link_type: string;
  interface_a: string;
  interface_b: string;
  bandwidth_gbps: number;
  isis_metric: number;
  ospf_cost: number;
}

export interface LinkPage {
  total: number;
  items: LinkRecord[];
}

export async function getLinks(
  params: {
    device?: string;
    link_type?: string;
    limit?: number;
    offset?: number;
  } = {},
  signal?: AbortSignal,
): Promise<LinkPage> {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "") qs.set(k, String(v));
  }
  const r = await simFetch(`/sim/topology/links?${qs}`, { signal });
  if (!r.ok) throw new Error(`links fetch failed: ${r.status}`);
  return r.json();
}

// ---- BSS (customers + services only; tickets/notifications deferred) -------

export interface CustomerRecord {
  id: string;
  name: string;
  region: string;
  country: string;
  language: string;
  sla_tier: string;
  contact_methods: string[];
  contract_state: string;
  current_nps: number;
  contract_monthly_eur: number;
}

export interface CustomerPage {
  total: number;
  items: CustomerRecord[];
}

export async function getCustomers(
  params: {
    region?: string;
    sla_tier?: string;
    limit?: number;
    offset?: number;
  } = {},
  signal?: AbortSignal,
): Promise<CustomerPage> {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "") qs.set(k, String(v));
  }
  const r = await simFetch(`/bss/customers?${qs}`, { signal });
  if (!r.ok) throw new Error(`customers fetch failed: ${r.status}`);
  return r.json();
}

export interface ServiceRecord {
  id: string;
  customer_id: string;
  service_type: string;
  bandwidth_gbps: number;
  sla_target_avail: number;
  sla_target_latency_ms: number;
  current_sla_state: string;
  primary_path: string[];
  backup_path: string[] | null;
  ingress_device: string;
  egress_device: string;
}

export interface ServicePage {
  total: number;
  items: ServiceRecord[];
}

export async function getCustomerServices(
  customerId: string,
  signal?: AbortSignal,
): Promise<ServicePage> {
  const r = await simFetch(
    `/bss/customers/${encodeURIComponent(customerId)}/services`,
    { signal },
  );
  if (!r.ok) throw new Error(`services fetch failed: ${r.status}`);
  return r.json();
}

// Backend exposes `/bss/services/affected-by/{device}` — services whose
// primary_path or backup_path traverses the given device. Powers the
// blast-radius highlight on the topology canvas.
export async function getServicesAffectedBy(
  hostname: string,
  signal?: AbortSignal,
): Promise<ServicePage> {
  const r = await simFetch(
    `/bss/services/affected-by/${encodeURIComponent(hostname)}`,
    { signal },
  );
  if (!r.ok) throw new Error(`blast radius fetch failed: ${r.status}`);
  return r.json();
}
