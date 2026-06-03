// Backend base URLs per docs_netgraph/09-api_reference.md.

import type {
  AgentTile,
  ApprovalRequest,
  ApprovalResponse,
  AuditEvent,
  CapacityForecast,
  ChainVerificationResult,
  Customer,
  CustomerService,
  Device,
  ImpactReport,
  Link,
  MutationRequest,
  Site,
  Situation,
  SituationFilters,
} from "./types";
import type {
  ChatAssistantPayload,
  ChatRequest,
  StreamEvent,
} from "../types/chat";

// Raw shape returned by src/agents/routes/chat.py:ChatResponse — kept
// local so callers continue to deal in the UI-side ChatAssistantPayload.
interface ChatBackendResponse {
  response_markdown: string;
  session_id: string;
  intent: string;
  specialist: string;
  confidence: string;
  trace_id: string;
  markdown_passes?: boolean | null;
  summary?: Record<string, unknown>;
  structured_output?: Record<string, unknown>;
}

function adaptChatResponse(body: ChatBackendResponse): ChatAssistantPayload {
  const out = body.structured_output ?? {};
  // Backend intent strings (per nl_router) map onto UI's narrow union.
  // Anything unrecognised falls through as plain Markdown so the chat
  // pane always renders something instead of crashing.
  const intent: ChatAssistantPayload["intent"] =
    body.intent === "whatif_narration" ||
    body.intent === "sellable_bandwidth" ||
    body.intent === "customer_impact"
      ? body.intent
      : "markdown";
  return {
    intent,
    markdown_response: body.response_markdown ?? "",
    whatif: (out.whatif as ChatAssistantPayload["whatif"]) ?? undefined,
    sellable_bandwidth:
      (out.sellable_bandwidth as ChatAssistantPayload["sellable_bandwidth"]) ??
      undefined,
    customer_impact:
      (out.customer_impact as ChatAssistantPayload["customer_impact"]) ??
      undefined,
  };
}

// Agents + Verdict shifted +100 — see docs_netgraph/adr/0016-windows-port-shift.md.
export const BASE = {
  sim: "http://127.0.0.1:8001",
  ingest: "http://127.0.0.1:8002",
  twin: "http://127.0.0.1:8003",
  napi: "http://127.0.0.1:8004",
  agents: "http://127.0.0.1:8105",
  verdict: "http://127.0.0.1:8106",
} as const;

export const TENANT_HEADER = "X-Tenant-Id";
export const INTER_SERVICE_HEADER = "X-Inter-Service-Key";

const DEFAULT_TENANT =
  (import.meta.env.VITE_TENANT_ID as string | undefined) ??
  "00000000-0000-0000-0000-000000000001";

export async function getHealth(svc: keyof typeof BASE): Promise<{
  status: string;
  process: string;
}> {
  const r = await fetch(`${BASE[svc]}/health`);
  if (!r.ok) throw new Error(`${svc} unhealthy`);
  return r.json();
}

export function authedFetch(
  url: string,
  init: RequestInit = {},
): Promise<Response> {
  const headers = new Headers(init.headers);
  headers.set(TENANT_HEADER, DEFAULT_TENANT);
  // Production path: UI uses cookie auth (set by Iter 8 login flow).
  // Dev path: there's no login UI yet, so send the inter-service key
  // directly when running under `vite dev`. The key comes from
  // `VITE_INTER_SERVICE_KEY` in `ui/.env.development` (falls back to
  // the local-dev default so first-run works without extra setup).
  if (import.meta.env.DEV) {
    const devKey =
      (import.meta.env.VITE_INTER_SERVICE_KEY as string | undefined) ??
      "local-dev-shared-key";
    headers.set(INTER_SERVICE_HEADER, devKey);
  }
  return fetch(url, {
    ...init,
    headers,
    // `credentials: "include"` lets the browser send the netgraph_session
    // cookie cross-origin once a login flow lands.
    credentials: init.credentials ?? "include",
  });
}

// ---------------------------------------------------------------------------
// Ingest — situations (Iter 3 backend; see src/ingest/routes/situations.py)
// ---------------------------------------------------------------------------

interface RawSituation {
  id: string;
  status: Situation["status"];
  severity: Situation["severity"];
  headline_alarm: string;
  primary_device: string;
  primary_interface: string | null;
  alarm_count: number;
  affected_layer: string | null;
  detected_at: string;
  promoted_at: string | null;
  closed_at: string | null;
  confidence: Situation["confidence"];
  verdict: Situation["verdict"];
  metadata: Record<string, unknown>;
}

function mapSituation(raw: RawSituation): Situation {
  return {
    id: raw.id,
    status: raw.status,
    severity: raw.severity,
    headlineAlarm: raw.headline_alarm,
    primaryDevice: raw.primary_device,
    primaryInterface: raw.primary_interface,
    alarmCount: raw.alarm_count,
    affectedLayer: raw.affected_layer,
    detectedAt: raw.detected_at,
    promotedAt: raw.promoted_at,
    closedAt: raw.closed_at,
    confidence: raw.confidence,
    verdict: raw.verdict,
    metadata: raw.metadata ?? {},
  };
}

export const ingestAPI = {
  async listSituations(filters: SituationFilters = {}): Promise<Situation[]> {
    const params = new URLSearchParams();
    (filters.statuses ?? []).forEach((s) => params.append("status", s));
    if (filters.limit) params.set("limit", String(filters.limit));
    const url = `${BASE.ingest}/situations${
      params.toString() ? `?${params}` : ""
    }`;
    const r = await authedFetch(url);
    if (!r.ok) throw new Error(`/situations ${r.status}`);
    const body = (await r.json()) as { count: number; items: RawSituation[] };
    return body.items.map(mapSituation);
  },
};

// ---------------------------------------------------------------------------
// Twin — topology + impact (Iter 4 backend; src/twin/routes/topology.py)
// ---------------------------------------------------------------------------

interface RawDevice {
  hostname: string;
  site?: string | null;
  region?: string | null;
  vendor?: string | null;
  role?: string | null;
  oper_status?: string | null;
  admin_status?: string | null;
  os_version?: string | null;
  management_ip?: string | null;
  loopback_ip?: string | null;
}

interface RawSite {
  id: string;
  city?: string | null;
  country?: string | null;
  region?: string | null;
  latitude?: number | null;
  longitude?: number | null;
}

interface RawLinkRel {
  peer: string;
  source: string;
  link_type?: string | null;
  bandwidth_gbps?: number | null;
  local_interface?: string | null;
  remote_interface?: string | null;
  oper_status?: string | null;
  isis_metric?: number | null;
  ospf_cost?: number | null;
}

function mapDevice(raw: RawDevice): Device {
  return {
    hostname: raw.hostname,
    site: raw.site ?? null,
    region: raw.region ?? null,
    vendor: (raw.vendor ?? "unknown").toLowerCase(),
    role: raw.role ?? "unknown",
    oper_status: (raw.oper_status ?? "UP") as Device["oper_status"],
    admin_status: (raw.admin_status ?? "UP") as Device["admin_status"],
    os_version: raw.os_version ?? null,
    management_ip: raw.management_ip ?? null,
    loopback_ip: raw.loopback_ip ?? null,
  };
}

function mapSite(raw: RawSite): Site {
  return {
    id: raw.id,
    city: raw.city ?? raw.id,
    country: raw.country ?? "",
    region: raw.region ?? "",
    lat: Number(raw.latitude ?? 0),
    lon: Number(raw.longitude ?? 0),
  };
}

function mapLink(host: string, rel: RawLinkRel): Link {
  // `source` is the rel's startNode (directed edge); pair as (a,b) = (source, peer).
  const a = rel.source ?? host;
  const b = rel.peer;
  return {
    device_a: a,
    device_b: b,
    link_type: rel.link_type ?? "backbone",
    bandwidth_gbps: Number(rel.bandwidth_gbps ?? 0),
    local_interface: rel.local_interface ?? null,
    remote_interface: rel.remote_interface ?? null,
    oper_status: (rel.oper_status ?? null) as Link["oper_status"],
    isis_metric: rel.isis_metric ?? null,
    ospf_cost: rel.ospf_cost ?? null,
  };
}

// ---------------------------------------------------------------------------
// Agents — HITL approval + audit (Iter 6 LIVE for /approval/grant + /deny;
// /agents/audit/* lands Iter 7, callers fall back to a fixture).
// ---------------------------------------------------------------------------

async function postApproval(
  path: "grant" | "deny",
  req: ApprovalRequest,
): Promise<ApprovalResponse> {
  const r = await authedFetch(`${BASE.agents}/approval/${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(req),
  });
  if (!r.ok) {
    const detail = await r.text().catch(() => "");
    throw new Error(`/approval/${path} ${r.status} ${detail.slice(0, 200)}`);
  }
  return r.json() as Promise<ApprovalResponse>;
}

export const agentsAPI = {
  grantApproval: (req: ApprovalRequest) => postApproval("grant", req),
  denyApproval: (req: ApprovalRequest) => postApproval("deny", req),

  async listAuditEvents(params: {
    situation_id?: string;
    limit?: number;
  } = {}): Promise<AuditEvent[]> {
    const qs = new URLSearchParams();
    if (params.situation_id) qs.set("situation_id", params.situation_id);
    if (params.limit) qs.set("limit", String(params.limit));
    const url = `${BASE.agents}/agents/audit/events${
      qs.toString() ? `?${qs}` : ""
    }`;
    const r = await authedFetch(url);
    if (!r.ok) throw new Error(`/agents/audit/events ${r.status}`);
    const body = (await r.json()) as { items: AuditEvent[] };
    return body.items;
  },

  async verifyAuditChain(): Promise<ChainVerificationResult> {
    // Backend is GET per src/agents/runs/routes.py:audit_verify.
    const r = await authedFetch(`${BASE.agents}/agents/audit/verify`);
    if (!r.ok) throw new Error(`/agents/audit/verify ${r.status}`);
    return r.json() as Promise<ChainVerificationResult>;
  },

  // LIVE — POST /wiki/retrieve (Iter 7.5). Used by Diagnostics' Wiki panel.
  async wikiRetrieve(
    body: { query: string; k?: number; page_kinds?: string[] },
  ): Promise<{ count: number; items: unknown[] }> {
    const r = await authedFetch(`${BASE.agents}/wiki/retrieve`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!r.ok) {
      throw new Error(`/wiki/retrieve ${r.status}`);
    }
    return r.json() as Promise<{ count: number; items: unknown[] }>;
  },

  // LIVE — POST /rag/retrieve (Iter 7.5). Optional surface for chat pane.
  async ragRetrieve(
    body: { query: string; k?: number; source_types?: string[] },
  ): Promise<{ count: number; items: unknown[] }> {
    const r = await authedFetch(`${BASE.agents}/rag/retrieve`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!r.ok) {
      throw new Error(`/rag/retrieve ${r.status}`);
    }
    return r.json() as Promise<{ count: number; items: unknown[] }>;
  },

  // LIVE — `GET /agents/health` returns `{ agents: [name, ...] }`.
  async listAgents(): Promise<string[]> {
    const r = await authedFetch(`${BASE.agents}/agents/health`);
    if (!r.ok) throw new Error(`/agents/health ${r.status}`);
    const body = (await r.json()) as { agents: string[] };
    return body.agents;
  },

  // Iter 7.8 endpoint — lookup last runs per agent. Until it ships,
  // callers expect 404 and fall back to a fixture.
  async listAgentRuns(agent?: string): Promise<AgentTile[]> {
    const qs = agent ? `?agent=${encodeURIComponent(agent)}` : "";
    const r = await authedFetch(`${BASE.agents}/agents/runs${qs}`);
    if (!r.ok) throw new Error(`/agents/runs ${r.status}`);
    const body = (await r.json()) as { items: AgentTile[] };
    return body.items;
  },

  // Chat surface. Always hits the live `/agents/chat` endpoint
  // (Iter 12 D1 NL-intent router → specialist agent → LLM). The
  // backend's `ChatResponse` field names differ from the UI's
  // `ChatAssistantPayload` (response_markdown vs markdown_response,
  // structured_output vs typed sub-objects) — map here so each side
  // keeps its own ergonomic shape.
  async chat(req: ChatRequest): Promise<ChatAssistantPayload> {
    const r = await authedFetch(`${BASE.agents}/agents/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(req),
    });
    if (!r.ok) throw new Error(`/agents/chat ${r.status}`);
    const body = (await r.json()) as ChatBackendResponse;
    return adaptChatResponse(body);
  },

  // Streaming variant — NDJSON line-by-line from `/agents/chat/stream`.
  // Falls back to the non-streaming `/agents/chat` endpoint when the
  // stream route 404s (Iter 12 currently only ships /agents/chat).
  async *chatStream(req: ChatRequest): AsyncGenerator<StreamEvent, void, void> {
    let r: Response;
    try {
      r = await authedFetch(`${BASE.agents}/agents/chat/stream`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(req),
      });
    } catch (e) {
      // Network / CORS error → degrade to non-streaming.
      const payload = await this.chat(req);
      yield { type: "payload", payload } as StreamEvent;
      yield { type: "done" } as StreamEvent;
      return;
    }
    if (r.status === 404 || r.status === 405) {
      // Endpoint not implemented yet — single-shot fallback so the UI
      // still renders the answer end-to-end instead of erroring.
      const payload = await this.chat(req);
      yield { type: "payload", payload } as StreamEvent;
      yield { type: "done" } as StreamEvent;
      return;
    }
    if (!r.ok || !r.body) {
      throw new Error(`/agents/chat/stream ${r.status}`);
    }
    const reader = r.body.getReader();
    const decoder = new TextDecoder();
    let buf = "";
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += decoder.decode(value, { stream: true });
      let nl = buf.indexOf("\n");
      while (nl !== -1) {
        const line = buf.slice(0, nl).trim();
        buf = buf.slice(nl + 1);
        nl = buf.indexOf("\n");
        if (!line) continue;
        try {
          yield JSON.parse(line) as StreamEvent;
        } catch {
          // Skip malformed lines — server may emit keep-alives.
        }
      }
    }
  },
};

// ---------------------------------------------------------------------------
// Twin — capacity forecasting + what-if (Iter 4 LIVE)
// ---------------------------------------------------------------------------

function tmfCharacteristic<T>(
  list: Array<{ name?: string; value?: unknown }> | undefined,
  key: string,
): T | null {
  if (!list) return null;
  const hit = list.find((c) => c?.name === key);
  if (!hit) return null;
  return hit.value as T;
}

function tmf629ToCustomer(raw: Record<string, unknown>): Customer {
  const characteristic = (raw.characteristic ?? {}) as Record<string, unknown>;
  return {
    id: String(raw.id ?? ""),
    name: String(raw.name ?? raw.id ?? ""),
    status: String(raw.status ?? ""),
    sla_tier:
      (characteristic.sla_tier as string | null | undefined) ?? null,
    region: (characteristic.region as string | null | undefined) ?? null,
    country: (characteristic.country as string | null | undefined) ?? null,
    language: (characteristic.language as string | null | undefined) ?? null,
    current_nps:
      (characteristic.current_nps as number | null | undefined) ?? null,
    contract_monthly_eur:
      (characteristic.contract_monthly_eur as number | null | undefined) ?? null,
  };
}

function tmf638ToService(raw: Record<string, unknown>): CustomerService {
  const sc = raw.serviceCharacteristic as
    | Array<{ name?: string; value?: unknown }>
    | undefined;
  const parties = (raw.relatedParty ?? []) as Array<{
    id?: string;
    "@referredType"?: string;
    role?: string;
  }>;
  const customer = parties.find(
    (p) => p?.role === "customer" || p?.["@referredType"] === "Customer",
  );
  return {
    id: String(raw.id ?? ""),
    name: String(raw.name ?? raw.id ?? ""),
    service_type: String(raw.serviceType ?? ""),
    state: String(raw.state ?? ""),
    bandwidth_gbps: tmfCharacteristic<number>(sc, "bandwidth_gbps"),
    sla_target_avail: tmfCharacteristic<number>(sc, "sla_target_avail"),
    sla_target_latency_ms: tmfCharacteristic<number>(sc, "sla_target_latency_ms"),
    primary_path: tmfCharacteristic<string>(sc, "primary_path"),
    backup_path: tmfCharacteristic<string>(sc, "backup_path"),
    ingress_device: tmfCharacteristic<string>(sc, "ingress_device"),
    egress_device: tmfCharacteristic<string>(sc, "egress_device"),
    customer_id: customer?.id ?? null,
  };
}

export const twinAPI = {
  async listDevices(limit = 1000, signal?: AbortSignal): Promise<Device[]> {
    const r = await authedFetch(`${BASE.twin}/topology/devices?limit=${limit}`, { signal });
    if (!r.ok) throw new Error(`/topology/devices ${r.status}`);
    const body = (await r.json()) as { count: number; items: RawDevice[] };
    return body.items.map(mapDevice);
  },

  async listSites(signal?: AbortSignal): Promise<Site[]> {
    const r = await authedFetch(`${BASE.twin}/topology/sites`, { signal });
    if (!r.ok) throw new Error(`/topology/sites ${r.status}`);
    const body = (await r.json()) as { count: number; items: RawSite[] };
    return body.items.map(mapSite);
  },

  // Per-device fan-out for links — twin has no aggregate `/topology/links`
  // endpoint today. Caller dedupes across (a,b) pairs.
  // TODO(iter-10): replace with backend aggregate once exposed.
  async deviceLinks(hostname: string, signal?: AbortSignal): Promise<Link[]> {
    const r = await authedFetch(
      `${BASE.twin}/topology/device/${encodeURIComponent(hostname)}`,
      { signal },
    );
    if (!r.ok) throw new Error(`/topology/device ${r.status}`);
    const body = (await r.json()) as { links?: RawLinkRel[] };
    return (body.links ?? []).map((l) => mapLink(hostname, l));
  },

  // LIVE — `GET /forecast/capacity?metric=&threshold=&top=`. The route
  // is mounted on the twin process (no `/twin` prefix on the router).
  async forecastCapacity(params: {
    metric?: string;
    threshold?: number;
    top?: number;
  } = {}): Promise<CapacityForecast[]> {
    const qs = new URLSearchParams();
    if (params.metric) qs.set("metric", params.metric);
    if (params.threshold !== undefined)
      qs.set("threshold", String(params.threshold));
    if (params.top !== undefined) qs.set("top", String(params.top));
    const url = `${BASE.twin}/forecast/capacity${
      qs.toString() ? `?${qs}` : ""
    }`;
    const r = await authedFetch(url);
    if (!r.ok) throw new Error(`/forecast/capacity ${r.status}`);
    const body = (await r.json()) as { items: CapacityForecast[] };
    return body.items;
  },

  // LIVE — `POST /twin/what-if` returns an ImpactReport.
  async whatIf(mutations: MutationRequest[]): Promise<ImpactReport> {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 60_000);
    try {
      const r = await authedFetch(`${BASE.twin}/twin/what-if`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mutations }),
        signal: controller.signal,
      });
      if (!r.ok) {
        const detail = await r.text().catch(() => "");
        throw new Error(`/twin/what-if ${r.status} ${detail.slice(0, 200)}`);
      }
      return r.json() as Promise<ImpactReport>;
    } finally {
      clearTimeout(timer);
    }
  },

  // LIVE — TMF-629 customer list (sits on the twin process, no /twin
  // prefix on the router).
  async listCustomers(limit = 100): Promise<Customer[]> {
    const r = await authedFetch(
      `${BASE.twin}/tmf629/customerManagement/v4/customer?limit=${limit}`,
    );
    if (!r.ok) throw new Error(`/tmf629 customer ${r.status}`);
    const body = (await r.json()) as Record<string, unknown>[];
    return body.map(tmf629ToCustomer);
  },

  // LIVE — TMF-638 service list, optional `?customer_id=` filter.
  async listServices(params: {
    customer_id?: string;
    device?: string;
    limit?: number;
  } = {}): Promise<CustomerService[]> {
    const qs = new URLSearchParams();
    if (params.customer_id) qs.set("customer_id", params.customer_id);
    if (params.device) qs.set("device", params.device);
    if (params.limit !== undefined) qs.set("limit", String(params.limit));
    const url = `${BASE.twin}/tmf638/serviceInventoryManagement/v4/service${
      qs.toString() ? `?${qs}` : ""
    }`;
    const r = await authedFetch(url);
    if (!r.ok) throw new Error(`/tmf638 service ${r.status}`);
    const body = (await r.json()) as Record<string, unknown>[];
    return body.map(tmf638ToService);
  },
};
