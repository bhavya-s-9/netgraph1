import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useSearchParams } from 'react-router-dom';
import ForceGraph2D from 'react-force-graph-2d';

import { twinAPI } from '../../lib/api';
import type {
  PopGraphPayload, PopNode, PopEdge, PopDetailPayload,
} from '../../lib/api';
import { PopGlobe } from './PopGlobe';
import { PopMap2D } from './PopMap2D';

type MapView = 'globe' | 'map';

// 2D interactive topology built on react-force-graph-2d.
//   - Circles = POPs (radius by device count, fill by severity)
//   - Curves  = aggregated inter-POP corridors (colour + width by severity)
//   - Hover   = floating tooltip with stats
//   - Click   = selects the POP; side panel renders Customers/Services/Devices
//   - Drill-in = swaps the canvas to a device-level 2D graph for that POP
//   - Responsive via ResizeObserver -- the canvas always fills its container

type ViewMode = 'pops' | 'devices';

const SEV_FILL: Record<string, string> = {
  good: '#37cd83', ok: '#37cd83',
  warn: '#eba23e',
  critical: '#fb6258', crit: '#fb6258',
  neutral: '#8e9bb8',
};
const SEV_RING: Record<string, string> = {
  good: 'rgba(55, 205, 131, 0.30)', ok: 'rgba(55, 205, 131, 0.30)',
  warn: 'rgba(235, 162, 62, 0.30)',
  critical: 'rgba(251, 98, 88, 0.30)', crit: 'rgba(251, 98, 88, 0.30)',
  neutral: 'rgba(142, 155, 184, 0.25)',
};

interface FgNode {
  id: string;
  label: string;
  kind: 'pop' | 'device';
  severity: string;
  size: number;
  raw?: PopNode | { hostname: string; role: string; vendor: string };
  // mutated by react-force-graph
  x?: number; y?: number;
}
interface FgLink {
  source: string;
  target: string;
  width: number;
  colour: string;
  raw?: PopEdge | { link_type: string; severity: string; utilisation_pct: number };
}

export function TopologyCanvas() {
  const [mode, setMode] = useState<ViewMode>('pops');
  const [mapView, setMapView] = useState<MapView>('globe');
  const [selectedPop, setSelectedPop] = useState<string | null>(null);
  const [drilledPop, setDrilledPop] = useState<string | null>(null);
  const [tab, setTab] = useState<'customers' | 'services' | 'devices'>('customers');
  const [search, setSearch] = useState('');
  const [hover, setHover] = useState<FgNode | null>(null);
  const fgRef = useRef<any>(null);
  const wrapRef = useRef<HTMLDivElement | null>(null);
  const [dim, setDim] = useState({ w: 800, h: 600 });
  const [params] = useSearchParams();
  // /topology?highlight=hostA,hostB,... -- come from "Show path on
  // topology" deep-link in Customers & Services. We translate
  // hostnames -> their POP code and force the city view to highlight
  // those POPs (plus auto-drill if exactly one POP is named).
  const highlightHosts = useMemo(() => {
    const raw = params.get('highlight');
    if (!raw) return new Set<string>();
    return new Set(raw.split(',').map((s) => s.trim()).filter(Boolean));
  }, [params]);
  const highlightPops = useMemo(() => {
    const out = new Set<string>();
    for (const h of highlightHosts) out.add(h.split('-')[0].toUpperCase());
    return out;
  }, [highlightHosts]);

  const popQ = useQuery({
    queryKey: ['twin', 'pop-graph'],
    queryFn: twinAPI.popGraph,
    staleTime: 30_000,
  });
  const detailQ = useQuery({
    queryKey: ['twin', 'pop-detail', drilledPop ?? selectedPop],
    queryFn: () => twinAPI.popDetail((drilledPop ?? selectedPop) as string),
    enabled: !!(drilledPop ?? selectedPop),
    staleTime: 30_000,
  });

  const graph = useMemo(() => {
    if (mode === 'pops') return buildPopGraph(popQ.data, search);
    if (mode === 'devices' && detailQ.data) return buildDeviceGraph(detailQ.data, search);
    return { nodes: [], links: [] } as { nodes: FgNode[]; links: FgLink[] };
  }, [mode, popQ.data, detailQ.data, search]);

  // Responsive sizing -- the force-graph needs explicit width/height props.
  useEffect(() => {
    if (!wrapRef.current) return;
    const measure = () => {
      const r = wrapRef.current!.getBoundingClientRect();
      setDim({ w: Math.max(300, r.width), h: Math.max(300, r.height) });
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(wrapRef.current);
    return () => ro.disconnect();
  }, []);

  // Fit-to-view when data first arrives / mode flips.
  useEffect(() => {
    if (!fgRef.current || graph.nodes.length === 0) return;
    const id = window.setTimeout(() => {
      try { fgRef.current.zoomToFit(400, 40); } catch { /* not ready */ }
    }, 600);
    return () => window.clearTimeout(id);
  }, [graph.nodes.length, mode]);

  const drawNode = useCallback((node: any, ctx: CanvasRenderingContext2D, globalScale: number) => {
    const isHighlighted =
      (node.kind === 'pop' && highlightPops.has(node.id)) ||
      (node.kind === 'device' && highlightHosts.has(node.id));
    const fill = isHighlighted
      ? '#ff7900'
      : SEV_FILL[node.severity] ?? SEV_FILL.neutral;
    const ring = isHighlighted
      ? 'rgba(255, 121, 0, 0.55)'
      : SEV_RING[node.severity] ?? SEV_RING.neutral;
    const radius = node.kind === 'pop'
      ? Math.max(6, Math.min(22, Math.sqrt(node.size ?? 4) * 1.6)) * (isHighlighted ? 1.35 : 1)
      : 4 * (isHighlighted ? 1.5 : 1);
    // Halo
    ctx.beginPath();
    ctx.arc(node.x, node.y, radius * 1.7, 0, 2 * Math.PI);
    ctx.fillStyle = ring;
    ctx.fill();
    // Core
    ctx.beginPath();
    ctx.arc(node.x, node.y, radius, 0, 2 * Math.PI);
    ctx.fillStyle = fill;
    ctx.fill();
    ctx.lineWidth = 1.2 / globalScale;
    ctx.strokeStyle = 'rgba(7, 13, 26, 0.45)';
    ctx.stroke();
    // Label
    if (globalScale > 0.6 || node.kind === 'pop' || isHighlighted) {
      const labelFont = node.kind === 'pop' ? 11 : 9;
      ctx.font = `${labelFont / globalScale}px 'IBM Plex Sans', sans-serif`;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'top';
      ctx.fillStyle = readVar('--text', '#14181c');
      const labelY = node.y + radius + 4 / globalScale;
      // pill background for readability
      const w = ctx.measureText(node.label).width;
      const pad = 4 / globalScale;
      const h = labelFont / globalScale + pad * 1.4;
      ctx.fillStyle = readVar('--panel-solid', 'rgba(255,255,255,0.92)');
      roundRect(ctx, node.x - w / 2 - pad, labelY - pad * 0.6, w + pad * 2, h, 3 / globalScale);
      ctx.fill();
      ctx.fillStyle = readVar('--text', '#14181c');
      ctx.fillText(node.label, node.x, labelY);
    }
  }, [highlightHosts, highlightPops]);

  const selected = (popQ.data?.pops ?? []).find((p) => p.id === selectedPop) ?? null;

  return (
    <div className="topology-wrap">
      <aside className="topology-controls" style={{ width: 320 }}>
        <div className="btn-group w-100 mb-3" role="group" aria-label="Topology mode">
          <button
            type="button"
            className="btn btn-outline-primary btn-sm"
            onClick={() => { setMode('pops'); setDrilledPop(null); }}
            disabled={mode === 'pops'}
          >Cities</button>
          <button
            type="button"
            className="btn btn-primary btn-sm"
            onClick={() => {
              if (selectedPop) { setMode('devices'); setDrilledPop(selectedPop); }
            }}
            disabled={!selectedPop || mode === 'devices'}
            title="Open the selected city's internal device map"
          >Drill in</button>
        </div>

        <label className="form-label small fw-semibold mb-1">Search</label>
        <input
          type="text"
          className="form-control form-control-sm mb-3"
          placeholder={mode === 'pops' ? 'city / POP / country' : 'hostname / role'}
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />

        <h4>
          {mode === 'pops' ? 'Selected city' : `City: ${drilledPop ?? '?'}`}
        </h4>
        {mode === 'pops' && !selected && (
          <p className="subtitle">Click a circle to select a city.</p>
        )}
        {mode === 'pops' && selected && (
          <SelectedPopPanel
            node={selected}
            detail={detailQ.data}
            loading={detailQ.isLoading}
            tab={tab} setTab={setTab}
            onDrill={() => { setMode('devices'); setDrilledPop(selected.id); }}
          />
        )}
        {mode === 'devices' && (
          <DrillDownPanel
            detail={detailQ.data}
            loading={detailQ.isLoading}
            onBack={() => { setMode('pops'); setDrilledPop(null); }}
          />
        )}

        <h4>Legend</h4>
        <div className="subtitle">
          <Swatch color={SEV_FILL.good} /> &lt; 65% util<br />
          <Swatch color={SEV_FILL.warn} /> 65-85%<br />
          <Swatch color={SEV_FILL.critical} /> &ge; 85%
        </div>
        <p className="subtitle" style={{ marginTop: 8 }}>
          Drag to pan, scroll to zoom. Circle radius = devices in the city.
        </p>
      </aside>

      <div className="topology-canvas" ref={wrapRef} style={{ position: 'relative' }}>
        {popQ.isLoading && mode === 'pops' && (
          <p style={{ padding: 20 }}>Loading city graph...</p>
        )}
        {popQ.error && (
          <p style={{ padding: 20, color: 'var(--crit)' }}>
            Failed to load topology: {(popQ.error as Error).message}
          </p>
        )}
        {mode === 'pops' && popQ.data && mapView === 'globe' && (
          <PopGlobe
            pops={popQ.data.pops}
            edges={popQ.data.edges}
            selectedPop={selectedPop}
            highlightPops={highlightPops}
            onSelect={setSelectedPop}
            onDrill={(popId) => { setMode('devices'); setDrilledPop(popId); }}
            width={dim.w}
            height={dim.h}
          />
        )}
        {mode === 'pops' && popQ.data && mapView === 'map' && (
          <PopMap2D
            pops={popQ.data.pops}
            edges={popQ.data.edges}
            selectedPop={selectedPop}
            highlightPops={highlightPops}
            onSelect={setSelectedPop}
            onDrill={(popId) => { setMode('devices'); setDrilledPop(popId); }}
            width={dim.w}
            height={dim.h}
          />
        )}
        {mode === 'pops' && (
          <div
            className="btn-group shadow-sm"
            role="group"
            aria-label="Map projection"
            style={{ position: 'absolute', top: 12, right: 12, zIndex: 10 }}
          >
            <button
              type="button"
              className={`btn btn-sm ${mapView === 'globe' ? 'btn-primary' : 'btn-light'}`}
              onClick={() => setMapView('globe')}
            >
              3D Globe
            </button>
            <button
              type="button"
              className={`btn btn-sm ${mapView === 'map' ? 'btn-primary' : 'btn-light'}`}
              onClick={() => setMapView('map')}
            >
              2D Map
            </button>
          </div>
        )}
        {mode === 'devices' && detailQ.data && (
          <ForceGraph2D
            ref={fgRef}
            width={dim.w}
            height={dim.h}
            graphData={graph}
            backgroundColor="transparent"
            cooldownTicks={120}
            d3VelocityDecay={0.32}
            nodeLabel={() => ''}
            nodeRelSize={6}
            nodeCanvasObject={drawNode}
            nodePointerAreaPaint={(node: any, color: string, ctx: CanvasRenderingContext2D) => {
              const r = node.kind === 'pop'
                ? Math.max(6, Math.min(22, Math.sqrt(node.size ?? 4) * 1.6)) + 4
                : 8;
              ctx.fillStyle = color;
              ctx.beginPath();
              ctx.arc(node.x, node.y, r, 0, 2 * Math.PI);
              ctx.fill();
            }}
            linkColor={(l: any) => l.colour ?? 'rgba(155, 168, 200, 0.35)'}
            linkWidth={(l: any) => l.width ?? 0.7}
            linkDirectionalParticles={(l: any) => (l.raw?.severity === 'critical' ? 2 : 0)}
            linkDirectionalParticleColor={() => '#fb6258'}
            linkDirectionalParticleWidth={2}
            linkDirectionalParticleSpeed={0.006}
            onNodeClick={(n: any) => {
              fgRef.current?.centerAt(n.x, n.y, 600);
              fgRef.current?.zoom(2.4, 600);
            }}
            onNodeHover={(n: any) => {
              setHover(n || null);
              if (wrapRef.current) {
                wrapRef.current.style.cursor = n ? 'pointer' : 'grab';
              }
            }}
          />
        )}

        {hover && (
          <div style={{
            position: 'absolute', pointerEvents: 'none',
            top: 16, left: 16,
            background: 'var(--panel-solid)',
            color: 'var(--text)',
            border: '1px solid var(--border-strong)',
            borderRadius: 8,
            padding: '10px 12px',
            fontSize: 12, lineHeight: 1.4,
            boxShadow: '0 8px 28px rgba(0, 0, 0, 0.20)',
            maxWidth: 280, zIndex: 5,
            backdropFilter: 'blur(10px)',
          }}>
            <TooltipBody node={hover} />
          </div>
        )}

        <div className="topology-legend">
          <div><span className="swatch" style={{ background: SEV_FILL.good }} /> &lt; 65% util</div>
          <div><span className="swatch" style={{ background: SEV_FILL.warn }} /> 65-85%</div>
          <div><span className="swatch" style={{ background: SEV_FILL.critical }} /> &ge; 85%</div>
          <div style={{ marginTop: 6, color: 'var(--text-3)' }}>
            {mode === 'pops'
              ? (mapView === 'globe' ? '3D globe' : '2D map · Equal Earth')
              : 'device force-graph'}
          </div>
        </div>
      </div>
    </div>
  );
}

// ──────────────────────── side panels ────────────────────────

function Swatch({ color }: { color: string }) {
  return (
    <span style={{
      display: 'inline-block', width: 12, height: 12, borderRadius: 2,
      background: color, marginRight: 6, verticalAlign: 'middle',
    }} />
  );
}

function TooltipBody({ node }: { node: FgNode }) {
  if (node.kind === 'pop' && node.raw) {
    const p = node.raw as PopNode;
    return (
      <>
        <div style={{ fontWeight: 700, fontSize: 13, marginBottom: 4 }}>
          {p.city}{p.country ? `, ${p.country}` : ''}{' '}
          <span style={{ opacity: 0.6, fontWeight: 400 }}>({p.id})</span>
        </div>
        <div><b>{p.device_count}</b> devices</div>
        <div><b>{p.service_count}</b> services · <b>{p.customer_count}</b> customers</div>
        <div><b>{p.total_bandwidth_gbps.toLocaleString()}</b> Gbps committed</div>
        <div>Peak util: <b>{p.max_link_utilisation_pct}%</b></div>
        <div>Blast-radius score: <b>{p.blast_radius_score.toLocaleString()}</b></div>
      </>
    );
  }
  if (node.kind === 'device' && node.raw) {
    const d = node.raw as { hostname: string; role: string; vendor: string };
    return (
      <>
        <div style={{ fontWeight: 700, fontSize: 13, marginBottom: 4 }}>{d.hostname}</div>
        <div>Role: <b>{d.role}</b></div>
        <div>Vendor: <b>{d.vendor}</b></div>
      </>
    );
  }
  return <>{node.label}</>;
}

interface SelectedPopProps {
  node: PopNode;
  detail: PopDetailPayload | undefined;
  loading: boolean;
  tab: 'customers' | 'services' | 'devices';
  setTab: (t: 'customers' | 'services' | 'devices') => void;
  onDrill: () => void;
}

function SelectedPopPanel({ node, detail, loading, tab, setTab, onDrill }: SelectedPopProps) {
  return (
    <div>
      <div className="tile-metric" style={{ marginBottom: 8 }}>
        <div className="value" style={{ fontSize: 18 }}>
          {node.city}{node.country ? `, ${node.country}` : ''}
        </div>
        <div className="label">
          Tier-{node.tier ?? '?'} POP · severity{' '}
          <span style={{ color: SEV_FILL[node.severity] }}>{node.severity}</span>
        </div>
      </div>
      <div className="subtitle" style={{ marginBottom: 8 }}>
        <strong>{node.device_count}</strong> devices,{' '}
        <strong>{node.service_count}</strong> services,{' '}
        <strong>{node.customer_count}</strong> customers<br />
        <strong>{node.total_bandwidth_gbps.toLocaleString()} Gbps</strong> committed,
        peak {node.max_link_utilisation_pct}%<br />
        Blast-radius score: <strong>{node.blast_radius_score.toLocaleString()}</strong>
      </div>
      <button
        type="button"
        className="btn btn-primary btn-sm w-100 mb-2"
        onClick={onDrill}
        title="Open the internal device graph for this city"
      >
        Drill in to {node.city} devices →
      </button>
      <ul className="nav nav-pills nav-fill small mb-2" role="tablist">
        {(['customers', 'services', 'devices'] as const).map((t) => (
          <li key={t} className="nav-item">
            <button
              type="button"
              className={`nav-link py-1 px-2 ${tab === t ? 'active' : ''}`}
              onClick={() => setTab(t)}
            >
            {t} {detail && (
              <span style={{ opacity: 0.7 }}>
                ({t === 'customers' ? detail.customers.length :
                  t === 'services' ? detail.service_count :
                  detail.device_count})
              </span>
            )}
            </button>
          </li>
        ))}
      </ul>
      {loading && <p className="subtitle">Loading details...</p>}
      {detail && tab === 'customers' && <CustomersList detail={detail} />}
      {detail && tab === 'services' && <ServicesList detail={detail} />}
      {detail && tab === 'devices' && <DevicesList detail={detail} />}
    </div>
  );
}

function CustomersList({ detail }: { detail: PopDetailPayload }) {
  if (detail.customers.length === 0) return <p className="subtitle">None.</p>;
  return (
    <div>
      {detail.customers.slice(0, 50).map((c) => (
        <div className="tile-item" key={c.id} style={{ fontSize: 11 }}>
          <div className="primary">
            <strong>{c.name}</strong>{' '}
            <span style={{ color: 'var(--text-3)' }}>({c.tier})</span>
          </div>
          <div className="secondary">
            {c.service_count} svc · {c.total_bandwidth_gbps.toLocaleString()} Gbps ·
            EUR {Math.round(c.total_monthly_eur).toLocaleString()}/mo
          </div>
        </div>
      ))}
      {detail.customers.length > 50 && (
        <p className="subtitle">+ {detail.customers.length - 50} more...</p>
      )}
    </div>
  );
}

function ServicesList({ detail }: { detail: PopDetailPayload }) {
  if (detail.services.length === 0) return <p className="subtitle">None.</p>;
  return (
    <div>
      {detail.services.slice(0, 50).map((s) => (
        <div className="tile-item" key={s.id} style={{ fontSize: 11 }}>
          <div className="primary">
            <strong>{s.id}</strong>{' '}
            <span style={{ color: 'var(--text-3)' }}>{s.customer_name}</span>
          </div>
          <div className="secondary">
            {s.bandwidth_gbps}G {s.service_class} · {s.endpoint_a_pop} -&gt; {s.endpoint_b_pop}
          </div>
        </div>
      ))}
      {detail.service_count > 50 && (
        <p className="subtitle">+ {detail.service_count - 50} more...</p>
      )}
    </div>
  );
}

function DevicesList({ detail }: { detail: PopDetailPayload }) {
  if (detail.devices.length === 0) return <p className="subtitle">None.</p>;
  return (
    <div>
      {detail.devices.slice(0, 60).map((d) => (
        <div className="tile-item" key={d.hostname} style={{ fontSize: 11 }}>
          <div className="primary"><strong>{d.hostname}</strong></div>
          <div className="secondary">{d.role} · {d.vendor}</div>
        </div>
      ))}
      {detail.devices.length > 60 && (
        <p className="subtitle">+ {detail.devices.length - 60} more...</p>
      )}
    </div>
  );
}

function DrillDownPanel({ detail, loading, onBack }: {
  detail: PopDetailPayload | undefined; loading: boolean; onBack: () => void;
}) {
  return (
    <div>
      <button
        type="button"
        className="btn btn-outline-secondary btn-sm w-100 mb-2"
        onClick={onBack}
      >
        ← Back to cities
      </button>
      {loading && <p className="subtitle">Loading city detail...</p>}
      {detail && (
        <div className="subtitle">
          <strong>{detail.pop.city}, {detail.pop.country}</strong><br />
          {detail.device_count} devices · {detail.internal_links.length} internal links ·
          {detail.external_links.length} external links<br />
          {detail.customers.length} customers · {detail.service_count} services
        </div>
      )}
    </div>
  );
}

// ──────────────────────── helpers ────────────────────────

function readVar(name: string, fallback: string): string {
  if (typeof window === 'undefined') return fallback;
  const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return v || fallback;
}

function roundRect(
  ctx: CanvasRenderingContext2D,
  x: number, y: number, w: number, h: number, r: number,
): void {
  const rr = Math.min(r, w / 2, h / 2);
  ctx.beginPath();
  ctx.moveTo(x + rr, y);
  ctx.lineTo(x + w - rr, y);
  ctx.quadraticCurveTo(x + w, y, x + w, y + rr);
  ctx.lineTo(x + w, y + h - rr);
  ctx.quadraticCurveTo(x + w, y + h, x + w - rr, y + h);
  ctx.lineTo(x + rr, y + h);
  ctx.quadraticCurveTo(x, y + h, x, y + h - rr);
  ctx.lineTo(x, y + rr);
  ctx.quadraticCurveTo(x, y, x + rr, y);
  ctx.closePath();
}

// ──────────────────────── graph builders ────────────────────────

function buildPopGraph(data: PopGraphPayload | undefined, search: string):
{ nodes: FgNode[]; links: FgLink[] } {
  if (!data) return { nodes: [], links: [] };
  const term = search.trim().toLowerCase();
  const matches = (p: PopNode) =>
    !term ||
    p.id.toLowerCase().includes(term) ||
    p.city.toLowerCase().includes(term) ||
    (p.country ?? '').toLowerCase().includes(term);
  const nodes: FgNode[] = data.pops
    .filter(matches)
    .map((p) => ({
      id: p.id,
      label: p.city,
      kind: 'pop' as const,
      severity: p.severity ?? 'neutral',
      size: Math.max(6, p.device_count),
      raw: p,
    }));
  const ids = new Set(nodes.map((n) => n.id));
  const links: FgLink[] = data.edges
    .filter((e) => ids.has(e.a) && ids.has(e.b))
    .map((e) => ({
      source: e.a, target: e.b,
      width: Math.max(0.6, Math.min(4.5, Math.log2(e.link_count + 1) * 1.1)),
      colour: edgeColour(e.severity),
      raw: e,
    }));
  return { nodes, links };
}

function buildDeviceGraph(detail: PopDetailPayload, search: string):
{ nodes: FgNode[]; links: FgLink[] } {
  const term = search.trim().toLowerCase();
  const matched = (h: { hostname: string; role: string }) =>
    !term ||
    h.hostname.toLowerCase().includes(term) ||
    (h.role ?? '').toLowerCase().includes(term);
  const nodes: FgNode[] = detail.devices.filter(matched).map((d) => ({
    id: d.hostname,
    label: d.hostname.split('-').slice(-1)[0],
    kind: 'device' as const,
    severity: 'good',
    size: 4,
    raw: d,
  }));
  const ids = new Set(nodes.map((n) => n.id));
  const links: FgLink[] = detail.internal_links
    .filter((l) => ids.has(l.a) && ids.has(l.b))
    .map((l) => ({
      source: l.a, target: l.b,
      width: 0.7,
      colour: edgeColour(l.severity),
      raw: l,
    }));
  return { nodes, links };
}

function edgeColour(sev: string): string {
  if (sev === 'critical' || sev === 'crit') return 'rgba(251, 98, 88, 0.75)';
  if (sev === 'warn')                       return 'rgba(235, 162, 62, 0.65)';
  if (sev === 'good' || sev === 'ok')       return 'rgba(55, 205, 131, 0.55)';
  return 'rgba(155, 168, 200, 0.35)';
}
