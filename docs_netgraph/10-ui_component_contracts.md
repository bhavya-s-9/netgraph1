# UI Component Contracts

Per-tab React component tree with props, state model, API contracts, and WebSocket event shapes.

Two React + Vite apps, both TypeScript, both dark theme. This document covers the **Operator Console** (`ui/operator/`, port 3030). The **Sim Console** (`ui/sim/`, port 3001) is specified in [08-design_plan.md § Sim Console](08-design_plan.md) — its component contracts will be expanded here when Iteration 9 starts; the file layout is locked in [00-file_structure.md](00-file_structure.md).

---

## Module organisation

```
ui/operator/src/
├── App.tsx                              # Router + auth + shell
├── components/
│   ├── shell/
│   │   ├── HealthStrip.tsx
│   │   ├── Sidebar.tsx
│   │   └── ApprovalBanner.tsx
│   ├── operations/
│   │   ├── OperationsPage.tsx
│   │   ├── SituationsTable.tsx
│   │   ├── SituationRow.tsx
│   │   ├── OperationsToolbar.tsx
│   │   └── InjectFaultDialog.tsx
│   ├── map/
│   │   ├── MapPage.tsx
│   │   ├── TopologyCanvas.tsx
│   │   ├── DeviceDetailPanel.tsx
│   │   ├── LinkDetailPanel.tsx
│   │   └── MapToolbar.tsx
│   ├── agents/
│   │   ├── AgentsPage.tsx
│   │   ├── AgentRow.tsx
│   │   ├── AgentDetailPanel.tsx
│   │   └── AgentMetricsChart.tsx
│   ├── predictive/
│   │   ├── PredictivePage.tsx
│   │   ├── AlarmPredictionList.tsx
│   │   └── CapacityForecastList.tsx
│   ├── diagnostics/
│   │   ├── DiagnosticsPage.tsx
│   │   ├── SituationHeader.tsx
│   │   ├── EvidenceChainPanel.tsx
│   │   ├── DiagnosisPanel.tsx
│   │   ├── ImpactPanel.tsx
│   │   ├── WikiCasesPanel.tsx
│   │   ├── PlanPanel.tsx
│   │   ├── SafetyChecksPanel.tsx
│   │   ├── ApprovalActionBar.tsx
│   │   └── AuditTrailPanel.tsx
│   ├── what_if/
│   │   ├── WhatIfPage.tsx
│   │   ├── ScenarioBuilder.tsx
│   │   ├── ScenarioResultPanel.tsx
│   │   └── WhatIfChat.tsx
│   ├── audit/
│   │   ├── AuditPage.tsx
│   │   ├── AuditTable.tsx
│   │   ├── AuditEventPanel.tsx
│   │   ├── AuditFilters.tsx
│   │   └── VerifyChainButton.tsx
│   ├── customer_ops/
│   │   ├── CustomerOpsPage.tsx
│   │   ├── NotificationsList.tsx
│   │   ├── SLABreachesList.tsx
│   │   └── CreditCalculationsList.tsx
│   ├── wiki/
│   │   └── WikiBrowserPage.tsx
│   └── health/
│       ├── HealthPage.tsx
│       ├── ProcessHealthGrid.tsx
│       └── MetricsCharts.tsx
├── hooks/
│   ├── useAuth.ts
│   ├── useSituations.ts
│   ├── useTopology.ts
│   ├── useAgents.ts
│   ├── usePredictions.ts
│   ├── useDiagnosis.ts
│   ├── useApprovalToken.ts
│   ├── useAudit.ts
│   ├── useNotifications.ts
│   ├── useWiki.ts
│   ├── useHealth.ts
│   └── useWebSocket.ts
├── lib/
│   ├── api.ts                          # REST clients per process
│   ├── ws.ts                            # WebSocket multiplex
│   ├── types.ts                         # Shared TypeScript types
│   └── formatters.ts
└── styles/
    └── theme.css
```

---

## Shell components

### `<HealthStrip>`

```typescript
interface HealthStripProps {
  // No props; reads from useHealth() hook
}

// Internal state via useHealth():
interface HealthState {
  sim: ProcessHealth;
  ingest: ProcessHealth;
  twin: ProcessHealth;
  napi: ProcessHealth;
  agents: ProcessHealth;
  verdict: ProcessHealth;   // separate process per docs_netgraph/05-verdict_oracle.md
  ui: ProcessHealth;        // always 'healthy' since self
  lastUpdated: ISOString;
}

interface ProcessHealth {
  status: 'healthy' | 'degraded' | 'error' | 'unknown';
  latencyMs: number | null;
  lastChecked: ISOString;
}
```

**Behaviour**: polls `/health` on each process every 5s. WebSocket subscription on `health.process_degraded` / `health.process_recovered` for instant updates.

**Render**: **7 coloured dots** (sim, ingest, twin, napi, agents, verdict, ui) — green/yellow/red, tooltips with details. Click → side panel HealthPage.

### `<Sidebar>`

```typescript
interface SidebarProps {
  collapsed: boolean;
  onToggle: () => void;
}

// Internal — reads counts via various hooks
interface SidebarCounts {
  activeSituations: number;
  pendingApprovals: number;
  predictedAlarms: number;
  unreadAudit: number;
}
```

**Render**: 8 tab links + Health link. Badge per tab showing count.

### `<ApprovalBanner>`

```typescript
interface ApprovalBannerProps {
  // No props; reads from usePendingApprovals() hook
}

interface PendingApproval {
  planId: string;
  situationId: string;
  intent: string;
  device: string;
  confidence: 'HIGH' | 'MEDIUM' | 'LOW';
  expiresAt: ISOString;
}
```

**Behaviour**: visible only when `pendingApprovals.length > 0`. Shows count + "Review" button.

---

## Operations tab

### `<OperationsPage>`

```typescript
interface OperationsPageProps {
  // No props
}

// State via useSituations():
interface SituationsState {
  situations: Situation[];
  filters: SituationFilters;
  loading: boolean;
  error: Error | null;
  setFilters: (f: SituationFilters) => void;
}

interface Situation {
  id: string;
  status: 'NEW' | 'ENRICHING' | 'PROMOTED' | 'AWAITING_APPROVAL' | 'APPROVED' | 'EXECUTING' | 'CLOSED' | 'ESCALATED';
  severity: 'critical' | 'high' | 'medium' | 'low';
  headlineAlarm: string;
  primaryDevice: string;
  primaryInterface: string | null;
  alarmCount: number;
  detectedAt: ISOString;
  confidenceAtClose: 'HIGH' | 'MEDIUM' | 'LOW' | null;
  verdict: 'MATCH' | 'PARTIAL_MATCH' | 'MISMATCH' | 'UNVERIFIED' | 'HUMAN_APPROVED' | null;
  age_sec: number;
}

interface SituationFilters {
  severity?: Severity[];
  status?: Status[];
  vendor?: string[];
  layer?: string[];
  since?: ISOString;
}
```

**API**: `GET /situations` (Ingest backend, port 8002).
**WebSocket**: `ws://localhost:8002/situations/stream` — events `situation.new`, `situation.promoted`, `situation.closed`.

### `<SituationsTable>`

```typescript
interface SituationsTableProps {
  situations: Situation[];
  onRowClick: (sit: Situation) => void;
  loading: boolean;
}
```

Columns: severity dot, status badge, age, headline, primary device, confidence badge.

Pagination: virtualised infinite scroll. Sort: severity desc, age asc by default.

### `<SituationRow>`

```typescript
interface SituationRowProps {
  situation: Situation;
  onClick: () => void;
}
```

Visual: AWAITING_APPROVAL → pulsing border. State transitions → animation.

---

## Map tab

### `<MapPage>`

```typescript
interface MapPageProps {
  // No props
}

// State via useTopology():
interface TopologyState {
  devices: Device[];
  links: Link[];
  sites: Site[];
  selectedDevice: Device | null;
  selectedLink: Link | null;
  overlays: MapOverlays;
}

interface MapOverlays {
  weather: boolean;
  coverage: boolean;
  alarms: boolean;
  customerImpact: boolean;
  capacity: boolean;
}
```

**API**: `GET /topology/devices`, `GET /topology/links`, `GET /topology/sites` (Twin, port 8003).
**WebSocket**: `ws://localhost:8003/twin/events` — `twin.state_changed`.

### `<TopologyCanvas>`

```typescript
interface TopologyCanvasProps {
  devices: Device[];
  links: Link[];
  sites: Site[];
  overlays: MapOverlays;
  onDeviceClick: (d: Device) => void;
  onLinkClick: (l: Link) => void;
  onDeviceHover: (d: Device | null) => void;     // null on mouseleave
  onLinkHover: (l: Link | null) => void;
  highlightedDevices?: string[];                  // blast-radius set
  highlightedLinks?: string[];
  dimmedOpacity?: number;                         // non-blast-radius nodes; default 0.3
  trafficAnimation?: boolean;                     // dashflow on/off
  faultState?: Record<string, 'critical' | 'high' | 'medium' | 'low'>; // id → severity
}
```

**Library**: Cytoscape.js with `klay` layout. Site clustering at default zoom.

**Visual behaviour**:
- `faultState[id]` colours node/edge with `--severity-{level}`; nodes get a pulsing-ring class
- `trafficAnimation` enables `stroke-dasharray` + animated `stroke-dashoffset` on edges; cycle duration scales inversely with `utilisation_pct` (heavier load = faster flow)
- Edges in `faultState` lose animation and render solid `--severity-*`
- Hover (debounce 200ms) triggers `onDeviceHover` / `onLinkHover`; parent fetches `/twin/impact/{id}` and sets `highlightedDevices` / `highlightedLinks`

### `<HoverInfoCard>`

```typescript
interface HoverInfoCardProps {
  subject: Device | Link;
  impact: Impact;                                 // from /twin/impact/{subject}
  cursorXY: { x: number; y: number };
}

interface Impact {
  servicesAffected: number;
  customersAffected: number;
  customersSlaGold: number;
  revenuePerHourAtRisk: number;
  alternatePaths: number;
  alternatePathSpareGbps: number;
}
```

Floats near cursor. ~280px wide. Dismissed on mouseleave or Escape.

### `<DeviceDetailPanel>`

```typescript
interface DeviceDetailPanelProps {
  device: Device;
  onClose: () => void;
}

interface Device {
  hostname: string;
  vendor: string;
  role: string;
  osVersion: string;
  site: string;
  region: string;
  operStatus: 'UP' | 'DOWN' | 'DEGRADED';
  adminStatus: 'UP' | 'DOWN';
  managementIp: string;
  loopbackIp: string;
  bgpAs: number;
  tier: string;
  weatherZone: string;
  activeAlarmCount: number;
  cpuPct: number;
  memPct: number;
  temperatureC: number;
}
```

### `<LinkDetailPanel>`

```typescript
interface LinkDetailPanelProps {
  link: Link;
  onClose: () => void;
}

interface Link {
  id: string;
  deviceA: string;
  deviceB: string;
  localInterface: string;
  remoteInterface: string;
  linkType: 'backbone' | 'metro' | 'optical' | 'ibgp_rr' | '5g_n3' | '5g_n4' | '5g_n11' | '5g_nrf';
  bandwidthGbps: number;
  utilisationPct: number;
  isisMetric: number;
  ospfCost: number;
  operStatus: 'UP' | 'DOWN' | 'DEGRADED';
}
```

---

## Agents tab

### `<AgentsPage>`

```typescript
interface AgentsPageProps {
  // No props
}

// State via useAgents():
interface AgentsState {
  agents: Agent[];
  selectedAgent: string | null;
}

interface Agent {
  name: 'troubleshooting' | 'alarm_prediction' | 'capacity_management' | 'config_management' | 'customer_ops' | 'network_planning' | 'wiki_maintainer';
  status: 'idle' | 'running' | 'error';
  queueDepth: number;
  recentRuns: {
    successful: number;
    failed: number;
  };
  successRatePct: number;
  avgLatencyMs: number;
}
```

**API**: `GET /agents` (Agents, port 8105 — shifted +100 per ADR-0016).
**WebSocket**: `ws://localhost:8105/reasoning/stream` — `agent.started`, `agent.completed`, `agent.error`.

### `<AgentDetailPanel>`

```typescript
interface AgentDetailPanelProps {
  agentName: string;
  runs: AgentRun[];
  metrics: AgentMetrics;
}

interface AgentRun {
  id: string;
  situationId: string | null;
  startedAt: ISOString;
  endedAt: ISOString | null;
  outcome: 'completed' | 'timeout' | 'failed' | 'escalated';
  llmTokensTotal: number;
  toolCallCount: number;
  errorMessage: string | null;
}
```

---

## Predictive tab

### `<PredictivePage>`

```typescript
interface PredictivePageProps {}

interface PredictionsState {
  alarmPredictions: AlarmPrediction[];
  capacityForecasts: CapacityForecast[];
}

interface AlarmPrediction {
  id: string;
  device: string;
  metric: string;
  predictedAlarmType: string;
  etaHours: number;
  confidence: number;     // 0..1
  recommendedPreaction: string;
  rationale: string;
  slopePerHour: number;
  rSquared: number;
  acknowledged: boolean;
}

interface CapacityForecast {
  id: string;
  subjectType: 'link' | 'device' | 'slice' | 'service_path';
  subjectId: string;
  currentUtilisationPct: number;
  daysToBreach: number;
  recommendedAction: string;
  confidence: number;
  blastRadius: {
    servicesAffected: number;
    customersAffected: number;
  };
}
```

**API**: `GET /prediction/alarms`, `GET /prediction/capacity`.

---

## Diagnostics tab

### `<DiagnosticsPage>` (most complex tab)

```typescript
interface DiagnosticsPageProps {
  // From URL params
  situationId: string;
}

// State via useDiagnosis(situationId):
interface DiagnosisState {
  situation: Situation;
  evidenceChain: EvidenceStep[];
  diagnosis: Diagnosis | null;
  impact: Impact;
  wikiCases: WikiCaseHit[];
  plan: Plan | null;
  safetyResult: SafetyResult | null;
  auditEvents: AuditEvent[];
  loading: boolean;
}
```

### `<EvidenceChainPanel>`

```typescript
interface EvidenceChainPanelProps {
  steps: EvidenceStep[];
}

interface EvidenceStep {
  step: number;
  node: 'entry' | 'prefetch' | 'planning' | 'reasoning' | 'tool_exec' | 'validation' | 'safety' | 'approval' | 'execute' | 'confirm' | 'close';
  startedAt: ISOString;
  endedAt: ISOString;
  details: object;
  promptHash?: string;     // for reasoning steps
  responseHash?: string;
  toolCalls?: ToolCall[];
}
```

### `<DiagnosisPanel>`

```typescript
interface DiagnosisPanelProps {
  diagnosis: Diagnosis;
}

interface Diagnosis {
  primaryDevice: string;
  primaryInterface: string | null;
  faultCategory: string;
  rootCauseDescription: string;
  confidence: 'HIGH' | 'MEDIUM' | 'LOW';
  llmConfidence: 'HIGH' | 'MEDIUM' | 'LOW';
  scoreBreakdown: ScoreBreakdown;
  evidence: EvidenceItem[];
  proposedIntent: string | null;
  proposedParams: object | null;
  rationale: string;
  planSource: 'llm' | 'rule_based';
}
```

### `<PlanPanel>`

```typescript
interface PlanPanelProps {
  plan: Plan;
}

interface Plan {
  planId: string;
  intent: string;
  device: string;
  vendor: string;
  params: object;
  renderedCommands: string[];
  reversalIntent: string | null;
  nonRollbackable: boolean;
  expiresAt: ISOString;
}
```

### `<SafetyChecksPanel>`

```typescript
interface SafetyChecksPanelProps {
  safety: SafetyResult;
}

interface SafetyResult {
  status: 'OK' | 'BLOCKED' | 'OVERRIDE_REQUIRED';
  preconditionsChecked: Array<{ expression: string; passed: boolean }>;
  blockedBy: Array<{ expression: string; triggered: boolean }>;
  warnings: string[];
  constraintVersion: string;
}
```

### `<ApprovalActionBar>`

```typescript
interface ApprovalActionBarProps {
  plan: Plan;
  onApprove: (reason: string, acknowledgeNonRollbackable: boolean) => Promise<void>;
  onDeny: (reason: string) => Promise<void>;
  onRequestRerun: () => Promise<void>;
  disabled: boolean;
}
```

**Behaviour**: only shown for `AWAITING_APPROVAL` situations. Approve button disabled until reason ≥ 20 chars. Non-rollbackable plans require explicit checkbox tick.

On approve click (live shape per `src/agents/approval/routes.py:42-46`, agents process `/approval` prefix):
1. POST `/approval/grant` with body `{ plan_id, operator, reason, situation_id? }` → `{ ok: true, plan_id, decision: "granted" }`. The agents handler forwards to NAPI (`POST /napi/plans/{plan_id}/approve`), writes `APPROVAL_GRANTED` + `HUMAN_APPROVAL` audit rows, and publishes `plan.approved` on the bus — the UI does NOT call `/napi/execute` directly.
2. WebSocket subscription tracks `napi.executing` → `napi.confirmed` / `napi.rollback` (NAPI executor picks the plan up off the bus).

On deny click: POST `/approval/deny` with the same body shape → `{ ok: true, plan_id, decision: "denied" }`. Writes `APPROVAL_DENIED` + publishes `plan.denied`.

Agent-internal: when an agent finishes planning, it POSTs `/approval/request` (status 202) with `{ plan_id, agent_name, situation_id? }` so the operator banner appears without UI re-poll. The UI does not call `/approval/request` itself; it surfaces from the resulting `plan.proposed` event / `/situations?status=AWAITING_APPROVAL` poll.

---

## What-If tab

### `<WhatIfPage>`

Two modes via tab switcher.

### `<ScenarioBuilder>`

```typescript
interface ScenarioBuilderProps {
  onSubmit: (mutation: Mutation[]) => Promise<ScenarioResult>;
}

interface Mutation {
  subjectType: 'device' | 'link' | 'service';
  subjectId: string;
  property: string;
  newValue: string | number | boolean;
}
```

### `<WhatIfChat>`

```typescript
interface WhatIfChatProps {
  // No props; manages own message state
}

interface ChatMessage {
  role: 'user' | 'assistant';
  content: string;
  scenarioResult?: ScenarioResult;
  timestamp: ISOString;
}
```

---

## Audit tab

### `<AuditPage>`

```typescript
interface AuditPageProps {}

// State via useAudit():
interface AuditState {
  events: AuditEvent[];
  filters: AuditFilters;
  selectedEvent: AuditEvent | null;
  chainVerification: ChainVerificationResult | null;
}

interface AuditEvent {
  seq: number;
  prevHash: string;
  eventType: string;
  situationId: string | null;
  agent: string | null;
  actor: string | null;
  payload: object;
  recordedAt: ISOString;
  thisHash: string;
}

interface ChainVerificationResult {
  status: 'OK' | 'BROKEN';
  totalRows: number;
  firstBreakAtSeq: number | null;
  verifiedAt: ISOString;
}
```

**API**: `GET /audit/events?...`, `POST /audit/verify`.

---

## Customer Ops tab

### `<CustomerOpsPage>`

```typescript
interface CustomerOpsPageProps {}

interface CustomerOpsState {
  notifications: Notification[];
  breaches: SLABreach[];
  credits: Credit[];
}

interface Notification {
  id: string;
  customerId: string;
  customerName: string;
  situationId: string | null;
  channel: 'sms' | 'email' | 'voice';
  templateId: string;
  language: string;
  status: 'queued' | 'sent' | 'delivered' | 'acked' | 'failed';
  sentAt: ISOString;
  ackAt: ISOString | null;
}
```

---

## Health tab

### `<HealthPage>`

```typescript
interface HealthPageProps {}

interface HealthState {
  processes: ProcessHealth[];
  metrics: MetricSeries[];
  resourceUsage: ResourceUsage[];
  recentErrors: LogEntry[];
}

interface MetricSeries {
  name: string;
  unit: string;
  points: Array<{ ts: ISOString; value: number }>;
}
```

---

## Shared TypeScript types

```typescript
// ui/operator/src/lib/types.ts

export type ISOString = string;
export type UUID = string;
export type Severity = 'critical' | 'high' | 'medium' | 'low';
export type Status =
  | 'NEW' | 'ENRICHING' | 'PROMOTED' | 'AWAITING_APPROVAL'
  | 'APPROVED' | 'EXECUTING' | 'CLOSED' | 'ESCALATED';
export type Confidence = 'HIGH' | 'MEDIUM' | 'LOW';
export type Verdict = 'MATCH' | 'PARTIAL_MATCH' | 'MISMATCH' | 'UNVERIFIED' | 'HUMAN_APPROVED';

// ... (all other shared interfaces in this file)
```

---

## REST client per backend

```typescript
// ui/operator/src/lib/api.ts

const SIM_BASE     = 'http://localhost:8001';
const INGEST_BASE  = 'http://localhost:8002';
const TWIN_BASE    = 'http://localhost:8003';
const NAPI_BASE    = 'http://localhost:8004';
const AGENTS_BASE  = 'http://localhost:8105'; // shifted +100 per ADR-0016

export const ingestAPI = {
  getSituations: (filters: SituationFilters): Promise<Situation[]> => fetch(...),
  getSituation:  (id: string): Promise<Situation> => fetch(...),
  // ...
};

export const twinAPI = {
  getDevices:    (): Promise<Device[]> => fetch(...),
  getDevice:     (hostname: string): Promise<Device> => fetch(...),
  getNeighbors:  (hostname: string, depth?: number): Promise<Device[]> => fetch(...),
  getImpact:     (hostname: string): Promise<Impact> => fetch(...),
  // ...
};

export const napiAPI = {
  renderPlan:    (intent: string, device: string, params: object): Promise<RenderedPlan> => fetch(...),
  executePlan:   (planId: string, token: string, idempotencyKey: string): Promise<ExecutionResult> => fetch(...),
  // ...
};

export const agentsAPI = {
  getAgents:     (): Promise<Agent[]> => fetch(...),
  getDiagnosis:  (sid: string): Promise<Diagnosis> => fetch(...),
  approve:       (planId: string, reason: string, ackNonRollback: boolean): Promise<ApprovalToken> => fetch(...),
  deny:          (planId: string, reason: string): Promise<void> => fetch(...),
  // ...
};

// Helper: all requests carry tenant header
function withTenant(headers: HeadersInit = {}): HeadersInit {
  return {
    ...headers,
    'X-Tenant-Id': getCurrentTenantId(),
  };
}
```

---

## WebSocket multiplex

```typescript
// ui/operator/src/lib/ws.ts

class WSManager {
  private connections: Map<string, WebSocket> = new Map();
  private subscribers: Map<string, Set<EventCallback>> = new Map();

  subscribe(url: string, eventTypes: string[], callback: EventCallback): UnsubscribeFn {
    // Get or create WebSocket connection to the URL
    // Send subscribe message with eventTypes
    // Register callback for those event types
    // Return unsubscribe function
  }

  // Reconnect with exponential backoff per `03-transport_contracts.md`
}

export const wsManager = new WSManager();
```

### Standard event envelope

```typescript
interface WSEvent<T = unknown> {
  event: string;            // e.g. "situation.promoted"
  ts: ISOString;
  tenant_id: UUID;
  data: T;
}
```

---

## Hooks pattern

```typescript
// ui/operator/src/hooks/useSituations.ts

export function useSituations(filters?: SituationFilters): SituationsState {
  const [situations, setSituations] = useState<Situation[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<Error | null>(null);

  useEffect(() => {
    // Initial fetch
    ingestAPI.getSituations(filters)
      .then(setSituations)
      .catch(setError)
      .finally(() => setLoading(false));
  }, [filters]);

  useEffect(() => {
    // Live updates
    return wsManager.subscribe(
      `${INGEST_BASE.replace('http', 'ws')}/situations/stream`,
      ['situation.new', 'situation.promoted', 'situation.closed'],
      (event) => {
        if (event.event === 'situation.new') {
          setSituations(prev => [event.data, ...prev]);
        } else if (event.event === 'situation.promoted' || event.event === 'situation.closed') {
          setSituations(prev => prev.map(s => s.id === event.data.id ? { ...s, ...event.data } : s));
        }
      }
    );
  }, []);

  return { situations, loading, error };
}
```

Pattern repeated across hooks.

---

## Visual style tokens

```css
/* ui/operator/src/styles/theme.css */

:root {
  --bg-primary:        #0f1419;
  --bg-secondary:      #1a1f2e;
  --bg-tertiary:       #252b3a;
  --text-primary:      #e8eef5;
  --text-muted:        #8a93a3;
  --accent:            #0066cc;
  --severity-critical: #d4263e;
  --severity-high:     #f56600;
  --severity-medium:   #f5b400;
  --severity-low:      #4287f5;
  --status-awaiting:   #f5b400;
  --status-closed-ok:  #2ea043;
  --status-escalated:  #d4263e;
  --confidence-high:   #2ea043;
  --confidence-medium: #f5b400;
  --confidence-low:    #d4263e;
}
```

---

## Testing

| Component category | Test approach |
|---|---|
| Hooks | Vitest with mock fetch + WebSocket |
| Tables / lists | React Testing Library snapshot + interaction |
| Drilldowns | Snapshot per state (loading, empty, error, populated) |
| Canvas | Visual regression test for known topology fixture |
| Approval flow | Integration test against running backend |

`ui/operator/src/__tests__/` mirrors src/ structure.

---

## Accessibility checklist per component

- `tabindex` correct
- `aria-label` on icon-only buttons
- Focus management on modal open/close
- Severity colour + icon + text label (not colour alone)
- Contrast ratio ≥ 4.5:1 for body text

`@axe-core/react` integrated in dev mode; warns in console on violations.
