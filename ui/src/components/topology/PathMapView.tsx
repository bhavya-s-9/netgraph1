// PathMapView — polyline view for feasibility/mitigation candidate paths.
//
// Auto-zoomed to the bounding box of the touched POPs. Chosen/feasible path
// is thick + orange; alternatives are thin + grey. Legend + numeric summary
// per path so the operator sees WHY the chosen won without hovering.

import { useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';

import { twinAPI } from '../../lib/api';
import type { PathOption, PopNode } from '../../lib/api';

interface Props {
  paths: PathOption[];
  width: number;
  height: number;
}

// Simple equirectangular projection scaled to the bounding box of the
// mentioned POPs. Padding leaves room for labels.
function project(
  lat: number, lon: number,
  bbox: { minLat: number; maxLat: number; minLon: number; maxLon: number },
  w: number, h: number, pad = 60,
): [number, number] {
  const lonSpan = Math.max(0.5, bbox.maxLon - bbox.minLon);
  const latSpan = Math.max(0.5, bbox.maxLat - bbox.minLat);
  const x = pad + ((lon - bbox.minLon) / lonSpan) * (w - pad * 2);
  const y = pad + ((bbox.maxLat - lat) / latSpan) * (h - pad * 2);
  return [x, y];
}

function fmtLatency(ms: number | null): string {
  if (ms == null) return '—';
  return `${ms.toFixed(1)} ms`;
}
function fmtBw(gbps: number | null): string {
  if (gbps == null) return '—';
  if (gbps >= 100) return `${gbps.toFixed(0)} Gbps`;
  return `${gbps.toFixed(1)} Gbps`;
}

export function PathMapView({ paths, width, height }: Props) {
  const popQ = useQuery({
    queryKey: ['twin', 'pop-graph'],
    queryFn: twinAPI.popGraph,
    staleTime: 60_000,
  });

  const popById = useMemo(() => {
    const m = new Map<string, PopNode>();
    for (const p of (popQ.data?.pops ?? [])) m.set(p.id.toUpperCase(), p);
    return m;
  }, [popQ.data]);

  // Collect POPs actually used across all paths, with coords.
  const usedPops = useMemo(() => {
    const seen = new Set<string>();
    const out: PopNode[] = [];
    for (const p of paths) {
      for (const pop of p.pops) {
        const key = pop.toUpperCase();
        if (seen.has(key)) continue;
        const node = popById.get(key);
        if (node && node.lat != null && node.lon != null) {
          seen.add(key);
          out.push(node);
        }
      }
    }
    return out;
  }, [paths, popById]);

  const bbox = useMemo(() => {
    if (usedPops.length === 0) {
      return { minLat: 30, maxLat: 60, minLon: -10, maxLon: 30 };
    }
    let minLat = Infinity, maxLat = -Infinity, minLon = Infinity, maxLon = -Infinity;
    for (const p of usedPops) {
      if (p.lat == null || p.lon == null) continue;
      if (p.lat < minLat) minLat = p.lat;
      if (p.lat > maxLat) maxLat = p.lat;
      if (p.lon < minLon) minLon = p.lon;
      if (p.lon > maxLon) maxLon = p.lon;
    }
    // Add a small margin so endpoints aren't glued to the edge.
    const latMargin = Math.max(1, (maxLat - minLat) * 0.15);
    const lonMargin = Math.max(1, (maxLon - minLon) * 0.15);
    return {
      minLat: minLat - latMargin, maxLat: maxLat + latMargin,
      minLon: minLon - lonMargin, maxLon: maxLon + lonMargin,
    };
  }, [usedPops]);

  if (popQ.isLoading) {
    return <div style={{ padding: 20 }}>Loading topology…</div>;
  }
  if (popQ.error) {
    return <div style={{ padding: 20, color: 'var(--crit)' }}>Failed to load topology.</div>;
  }
  if (usedPops.length < 2) {
    return (
      <div style={{ padding: 20 }}>
        Paths reference POPs not in the current topology payload. Try again
        after the sim has warmed up.
      </div>
    );
  }

  // Precompute projected coords per POP for reuse.
  const proj: Record<string, [number, number]> = {};
  for (const p of usedPops) {
    if (p.lat != null && p.lon != null) {
      proj[p.id.toUpperCase()] = project(p.lat, p.lon, bbox, width, height);
    }
  }

  return (
    <div className="ng-pathmap-wrap">
      <svg
        className="ng-pathmap-svg"
        width={width}
        height={height}
        viewBox={`0 0 ${width} ${height}`}
      >
        <rect x={0} y={0} width={width} height={height} className="ng-pathmap-bg" />

        {/* Paths (draw non-chosen first so chosen sits on top). */}
        {[...paths].sort((a, b) => (a.chosen ? 1 : 0) - (b.chosen ? 1 : 0)).map((path, i) => {
          const pts = path.pops
            .map((p) => proj[p.toUpperCase()])
            .filter((c): c is [number, number] => !!c);
          if (pts.length < 2) return null;
          const d = pts.map((c, j) => `${j === 0 ? 'M' : 'L'} ${c[0]} ${c[1]}`).join(' ');
          const isChosen = path.chosen || path.feasible === true;
          return (
            <g key={`${path.label}-${i}`}>
              <path
                d={d}
                fill="none"
                stroke={isChosen ? '#ff7900' : 'rgba(155, 168, 200, 0.55)'}
                strokeWidth={isChosen ? 3.5 : 1.5}
                strokeDasharray={isChosen ? undefined : '6 4'}
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </g>
          );
        })}

        {/* POPs */}
        {usedPops.map((p) => {
          const c = proj[p.id.toUpperCase()];
          if (!c) return null;
          // A POP is an endpoint if any chosen path starts/ends on it, else intermediate.
          const isEndpoint = paths.some(
            (path) => (path.chosen || path.feasible === true) &&
              (path.pops[0]?.toUpperCase() === p.id.toUpperCase() ||
               path.pops[path.pops.length - 1]?.toUpperCase() === p.id.toUpperCase()),
          );
          return (
            <g key={p.id}>
              <circle
                cx={c[0]} cy={c[1]}
                r={isEndpoint ? 8 : 5}
                fill={isEndpoint ? '#ff7900' : 'var(--ng-panel-hi, #2a2f38)'}
                stroke={isEndpoint ? '#fff' : 'rgba(155, 168, 200, 0.7)'}
                strokeWidth={1.5}
              />
              <text
                x={c[0]} y={c[1] - (isEndpoint ? 12 : 9)}
                textAnchor="middle"
                className="ng-pathmap-label"
              >
                {p.city ?? p.id}
              </text>
            </g>
          );
        })}
      </svg>

      {/* Legend / per-path summary */}
      <div className="ng-pathmap-legend">
        {paths.map((path, i) => {
          const isChosen = path.chosen || path.feasible === true;
          return (
            <div
              key={`${path.label}-${i}`}
              className={`ng-pathmap-legend-row ${isChosen ? 'chosen' : ''}`}
            >
              <span
                className="ng-pathmap-swatch"
                style={{
                  background: isChosen ? '#ff7900' : 'rgba(155, 168, 200, 0.6)',
                  border: isChosen ? '1px solid #fff' : '1px dashed rgba(155,168,200,0.7)',
                }}
              />
              <span className="ng-pathmap-name">
                {path.label}{isChosen && ' · chosen'}
              </span>
              <span className="ng-pathmap-metrics">
                {fmtLatency(path.total_latency_ms)} · {fmtBw(path.bottleneck_gbps)}
                {' · '}{path.hop_count} hops
                {path.carriers.length > 0 && ` · ${path.carriers.join(' + ')}`}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}
