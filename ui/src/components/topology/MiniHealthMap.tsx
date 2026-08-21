// Small non-interactive world map for the dashboard. Renders POPs as dots
// with severity color, plus active cut corridors as red lines. Clicking the
// canvas jumps to /topology. That's it — no drag, no zoom.

import { useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';

import { twinAPI, dashboardAPI } from '../../lib/api';
import type { PopNode } from '../../lib/api';

const SEV_FILL: Record<string, string> = {
  good: '#37cd83', warn: '#eba23e', critical: '#fb6258', neutral: '#5c6b8a',
};

// Equirectangular projection scaled to a bounding box that covers all POPs
// (roughly -60..75 lat, -160..170 lon — global scope).
function project(lat: number, lon: number, w: number, h: number): [number, number] {
  const x = ((lon + 180) / 360) * w;
  const y = ((90 - lat) / 180) * h;
  return [x, y];
}

interface Props {
  width?: number;
  height?: number;
}

export function MiniHealthMap({ width = 520, height = 260 }: Props) {
  const popQ = useQuery({
    queryKey: ['twin', 'pop-graph'],
    queryFn: twinAPI.popGraph,
    staleTime: 5 * 60_000,
  });
  const downtimeQ = useQuery({
    queryKey: ['dashboard', 'downtime'],
    queryFn: dashboardAPI.downtime,
    refetchInterval: 15_000,
  });

  const cutPops = useMemo(() => {
    const s = new Set<string>();
    for (const c of (downtimeQ.data?.per_cut ?? [])) {
      if (c.a) s.add(c.a.split('-')[0].toUpperCase());
      if (c.b) s.add(c.b.split('-')[0].toUpperCase());
    }
    return s;
  }, [downtimeQ.data]);

  const popById = useMemo(() => {
    const m = new Map<string, PopNode>();
    for (const p of (popQ.data?.pops ?? [])) m.set(p.id.toUpperCase(), p);
    return m;
  }, [popQ.data]);

  const dots = useMemo(() => {
    const out: Array<{ id: string; x: number; y: number; sev: string; label: string }> = [];
    for (const p of popQ.data?.pops ?? []) {
      if (p.lat == null || p.lon == null) continue;
      const [x, y] = project(p.lat, p.lon, width, height);
      const isCut = cutPops.has(p.id.toUpperCase());
      out.push({
        id: p.id,
        x, y,
        sev: isCut ? 'critical' : (p.severity ?? 'neutral'),
        label: p.city ?? p.id,
      });
    }
    return out;
  }, [popQ.data, cutPops, width, height]);

  const cutLines = useMemo(() => {
    const out: Array<{ x1: number; y1: number; x2: number; y2: number }> = [];
    for (const c of downtimeQ.data?.per_cut ?? []) {
      if (!c.a || !c.b) continue;
      const a = popById.get(c.a.split('-')[0].toUpperCase());
      const b = popById.get(c.b.split('-')[0].toUpperCase());
      if (!a || !b || a.lat == null || b.lat == null || a.lon == null || b.lon == null) continue;
      const [x1, y1] = project(a.lat, a.lon, width, height);
      const [x2, y2] = project(b.lat, b.lon, width, height);
      out.push({ x1, y1, x2, y2 });
    }
    return out;
  }, [downtimeQ.data, popById, width, height]);

  return (
    <Link to="/topology" className="ng-mini-map-wrap" title="Open full topology">
      <svg
        width="100%" height={height}
        viewBox={`0 0 ${width} ${height}`}
        preserveAspectRatio="xMidYMid meet"
        className="ng-mini-map-svg"
      >
        <rect x={0} y={0} width={width} height={height} className="ng-mini-map-bg" />
        {/* Cut corridors — draw first so dots sit on top */}
        {cutLines.map((l, i) => (
          <line
            key={i}
            x1={l.x1} y1={l.y1} x2={l.x2} y2={l.y2}
            stroke="var(--sev-crit, #fb6258)"
            strokeWidth={1.5}
            strokeDasharray="4 3"
            strokeOpacity={0.85}
          />
        ))}
        {/* POP dots */}
        {dots.map((d) => (
          <circle
            key={d.id}
            cx={d.x} cy={d.y}
            r={d.sev === 'critical' ? 4 : 2.5}
            fill={SEV_FILL[d.sev] ?? SEV_FILL.neutral}
            stroke={d.sev === 'critical' ? '#fff' : 'transparent'}
            strokeWidth={d.sev === 'critical' ? 0.75 : 0}
          >
            <title>{d.label} ({d.id})</title>
          </circle>
        ))}
      </svg>
      <div className="ng-mini-map-legend">
        <span><i style={{ background: SEV_FILL.good }} /> healthy</span>
        <span><i style={{ background: SEV_FILL.warn }} /> warn</span>
        <span><i style={{ background: SEV_FILL.critical }} /> fault</span>
        <span className="ng-mini-map-hint">click to expand</span>
      </div>
    </Link>
  );
}
