import { useEffect, useMemo, useRef, useState } from 'react';
import Globe from 'react-globe.gl';

import type { PopEdge, PopNode } from '../../lib/api';

const SEV_HEX: Record<string, string> = {
  good: '#37cd83', ok: '#37cd83',
  warn: '#eba23e',
  critical: '#fb6258', crit: '#fb6258',
  neutral: '#8e9bb8',
};
const ARC_RGBA: Record<string, string> = {
  good:     'rgba(55, 205, 131, 0.55)',
  warn:     'rgba(235, 162, 62, 0.70)',
  critical: 'rgba(251, 98, 88, 0.85)',
  neutral:  'rgba(155, 168, 200, 0.30)',
};

interface Props {
  pops: PopNode[];
  edges: PopEdge[];
  selectedPop: string | null;
  highlightPops: Set<string>;
  onSelect: (popId: string | null) => void;
  onDrill: (popId: string) => void;
  width: number;
  height: number;
}

interface Marker {
  lat: number;
  lng: number;
  size: number;
  color: string;
  ring: string;
  raw: PopNode;
}

interface Arc {
  startLat: number; startLng: number;
  endLat: number;   endLng: number;
  color: string;
  raw: PopEdge;
}

export function PopGlobe({
  pops, edges, selectedPop, highlightPops,
  onSelect, onDrill, width, height,
}: Props) {
  const globeRef = useRef<any>(null);
  const [ready, setReady] = useState(false);

  const markers = useMemo<Marker[]>(() => {
    return pops
      .filter((p) => p.lat != null && p.lon != null)
      .map((p) => {
        const highlighted = highlightPops.has(p.id) || p.id === selectedPop;
        const base = SEV_HEX[p.severity] ?? SEV_HEX.neutral;
        return {
          lat: p.lat as number,
          lng: p.lon as number,
          size: highlighted
            ? 1.1
            : Math.max(0.35, Math.min(1.0, Math.log2(p.device_count + 2) * 0.20)),
          color: highlighted ? '#ff7900' : base,
          ring: highlighted ? '#ff7900' : base,
          raw: p,
        };
      });
  }, [pops, highlightPops, selectedPop]);

  const arcs = useMemo<Arc[]>(() => {
    const byId = new Map(pops.map((p) => [p.id, p] as const));
    return edges
      .map((e) => {
        const a = byId.get(e.a); const b = byId.get(e.b);
        if (!a || !b || a.lat == null || a.lon == null || b.lat == null || b.lon == null) {
          return null;
        }
        return {
          startLat: a.lat, startLng: a.lon,
          endLat:   b.lat, endLng:   b.lon,
          color:    ARC_RGBA[e.severity] ?? ARC_RGBA.neutral,
          raw:      e,
        };
      })
      .filter((x): x is Arc => x !== null);
  }, [pops, edges]);

  // Initial camera: centre on Europe, medium altitude
  useEffect(() => {
    if (!ready || !globeRef.current) return;
    globeRef.current.pointOfView({ lat: 30, lng: 10, altitude: 2.2 }, 0);
    // Gentle auto-rotate; a click stops it (react-globe.gl exposes controls)
    const controls = globeRef.current.controls();
    if (controls) {
      controls.autoRotate = true;
      controls.autoRotateSpeed = 0.35;
    }
  }, [ready]);

  // On selection change, fly to the selected POP
  useEffect(() => {
    if (!ready || !globeRef.current || !selectedPop) return;
    const p = pops.find((x) => x.id === selectedPop);
    if (!p || p.lat == null || p.lon == null) return;
    globeRef.current.pointOfView(
      { lat: p.lat, lng: p.lon, altitude: 1.4 }, 900,
    );
    const controls = globeRef.current.controls();
    if (controls) controls.autoRotate = false;
  }, [selectedPop, pops, ready]);

  return (
    <div style={{ position: 'relative', width, height }}>
      <Globe
        ref={globeRef}
        width={width}
        height={height}
        backgroundColor="rgba(0,0,0,0)"
        globeImageUrl="//unpkg.com/three-globe/example/img/earth-night.jpg"
        bumpImageUrl="//unpkg.com/three-globe/example/img/earth-topology.png"
        atmosphereColor="#ff7900"
        atmosphereAltitude={0.18}
        pointsData={markers}
        pointLat={(d: any) => d.lat}
        pointLng={(d: any) => d.lng}
        pointColor={(d: any) => d.color}
        pointAltitude={(d: any) => d.size * 0.12}
        pointRadius={(d: any) => d.size * 0.55}
        pointLabel={(d: any) => renderTooltip(d.raw as PopNode)}
        onPointClick={(d: any) => onSelect((d.raw as PopNode).id)}
        onPointRightClick={(d: any) => onDrill((d.raw as PopNode).id)}
        arcsData={arcs}
        arcColor={(d: any) => d.color}
        arcAltitude={0.15}
        arcStroke={0.25}
        arcDashLength={0.4}
        arcDashGap={0.15}
        arcDashAnimateTime={(d: any) =>
          (d.raw as PopEdge).severity === 'critical' ? 3500 : 6000}
        onGlobeReady={() => setReady(true)}
        onGlobeClick={() => onSelect(null)}
        htmlElementsData={markers}
        htmlLat={(d: any) => d.lat}
        htmlLng={(d: any) => d.lng}
        htmlAltitude={0.015}
        htmlElement={(d: any) => {
          const p = d.raw as PopNode;
          const highlighted = p.id === selectedPop || highlightPops.has(p.id);
          const el = document.createElement('div');
          el.textContent = p.city;
          el.style.cssText = `
            color: ${highlighted ? '#ff7900' : '#ffffff'};
            font-family: 'IBM Plex Sans', sans-serif;
            font-size: 11px;
            font-weight: ${highlighted ? 700 : 500};
            text-shadow: 0 0 4px rgba(0,0,0,0.9), 0 0 2px rgba(0,0,0,0.9);
            pointer-events: none;
            transform: translate(-50%, -160%);
            white-space: nowrap;
            user-select: none;
          `;
          return el;
        }}
      />
      <div style={{
        position: 'absolute', bottom: 12, left: 12,
        background: 'rgba(0,0,0,0.55)', color: '#fff',
        padding: '8px 10px', borderRadius: 6,
        fontSize: 11, lineHeight: 1.5,
        border: '1px solid rgba(255,255,255,0.10)',
        maxWidth: 240, pointerEvents: 'none',
      }}>
        <div><b>Left-click</b> a city to select</div>
        <div><b>Right-click</b> to drill in to devices</div>
        <div><b>Drag</b> to rotate · <b>Scroll</b> to zoom</div>
      </div>
    </div>
  );
}

function renderTooltip(p: PopNode): string {
  return `
    <div style="background:rgba(10,15,25,0.95);color:#fff;padding:8px 10px;
                border-radius:6px;border:1px solid rgba(255,255,255,0.1);
                font-family:'IBM Plex Sans',sans-serif;font-size:12px;line-height:1.4;
                min-width:220px;">
      <div style="font-weight:700;font-size:13px;margin-bottom:4px;">
        ${escapeHtml(p.city)}${p.country ? `, ${escapeHtml(p.country)}` : ''}
        <span style="opacity:0.6;font-weight:400;">(${p.id})</span>
      </div>
      <div>Tier-${p.tier ?? '?'} POP · severity
        <span style="color:${SEV_HEX[p.severity] ?? SEV_HEX.neutral};">
          ${p.severity}
        </span>
      </div>
      <div><b>${p.device_count}</b> devices · <b>${p.service_count}</b> services</div>
      <div><b>${p.customer_count}</b> customers · <b>${p.total_bandwidth_gbps.toLocaleString()}</b> Gbps</div>
      <div>Peak util <b>${p.max_link_utilisation_pct}%</b></div>
    </div>
  `;
}

function escapeHtml(s: string): string {
  return s.replace(/[&<>"']/g, (c) => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c] as string
  ));
}
