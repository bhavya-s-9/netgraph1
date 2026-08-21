import { useMemo } from 'react';
import {
  ComposableMap, Geographies, Geography, Line, Marker, ZoomableGroup,
} from 'react-simple-maps';

import type { PopEdge, PopNode } from '../../lib/api';

const WORLD_TOPOJSON =
  'https://cdn.jsdelivr.net/npm/world-atlas@2/countries-110m.json';

const SEV_HEX: Record<string, string> = {
  good: '#37cd83', ok: '#37cd83',
  warn: '#eba23e',
  critical: '#fb6258', crit: '#fb6258',
  neutral: '#8e9bb8',
};

// Slightly deeper strokes than on the dark globe — light backdrop
// eats low-opacity lines.
const ARC_STROKE: Record<string, string> = {
  good:     'rgba(21, 138, 71, 0.55)',
  warn:     'rgba(184, 111, 20, 0.75)',
  critical: 'rgba(201, 51, 42, 0.85)',
  neutral:  'rgba(90, 105, 140, 0.40)',
};

// Light map theme
const OCEAN_BG    = '#8fc6e6';
const LAND_FILL   = '#f2f2f2';
const LAND_STROKE = '#d8d8d8';
const LAND_HOVER  = '#e6e6e6';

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

export function PopMap2D({
  pops, edges, selectedPop, highlightPops,
  onSelect, onDrill, width, height,
}: Props) {
  const popById = useMemo(
    () => new Map(pops.map((p) => [p.id, p] as const)),
    [pops],
  );

  const lines = useMemo(() => {
    return edges
      .map((e) => {
        const a = popById.get(e.a); const b = popById.get(e.b);
        if (!a || !b || a.lat == null || a.lon == null || b.lat == null || b.lon == null) {
          return null;
        }
        return {
          key: `${e.a}--${e.b}`,
          from: [a.lon, a.lat] as [number, number],
          to:   [b.lon, b.lat] as [number, number],
          stroke: ARC_STROKE[e.severity] ?? ARC_STROKE.neutral,
          width: Math.max(0.5, Math.min(2.5, Math.log2(e.link_count + 1) * 0.5)),
        };
      })
      .filter((x): x is { key: string; from: [number, number]; to: [number, number]; stroke: string; width: number } => x !== null);
  }, [edges, popById]);

  const markers = useMemo(() => {
    return pops
      .filter((p) => p.lat != null && p.lon != null)
      .map((p) => {
        const highlighted = p.id === selectedPop || highlightPops.has(p.id);
        const r = highlighted
          ? 6
          : Math.max(2.5, Math.min(5, Math.log2(p.device_count + 2) * 0.9));
        return { p, highlighted, r };
      });
  }, [pops, selectedPop, highlightPops]);

  return (
    <div
      style={{ position: 'relative', width, height, background: OCEAN_BG, overflow: 'hidden' }}
      onClick={() => onSelect(null)}
    >
      <ComposableMap
        projection="geoEqualEarth"
        projectionConfig={{
          // Equal Earth uses roughly width / 5.5 to fill horizontally.
          scale: width / 5.5,
          // Nudge slightly up so Antarctica doesn't waste bottom space.
          center: [0, 12],
        }}
        width={width}
        height={height}
        style={{ width: '100%', height: '100%', display: 'block' }}
      >
        <ZoomableGroup center={[10, 25]} zoom={1} maxZoom={12}>
          <Geographies geography={WORLD_TOPOJSON}>
            {({ geographies }) =>
              geographies.map((geo) => (
                <Geography
                  key={geo.rsmKey}
                  geography={geo}
                  fill={LAND_FILL}
                  stroke={LAND_STROKE}
                  strokeWidth={0.4}
                  style={{
                    default: { outline: 'none' },
                    hover:   { outline: 'none', fill: LAND_HOVER },
                    pressed: { outline: 'none' },
                  }}
                />
              ))
            }
          </Geographies>

          {lines.map((l) => (
            <Line
              key={l.key}
              from={l.from}
              to={l.to}
              stroke={l.stroke}
              strokeWidth={l.width}
              strokeLinecap="round"
            />
          ))}

          {markers.map(({ p, highlighted, r }) => {
            const fill = highlighted ? '#ff7900' : (SEV_HEX[p.severity] ?? SEV_HEX.neutral);
            return (
              <Marker
                key={p.id}
                coordinates={[p.lon as number, p.lat as number]}
                onClick={(e) => { e.stopPropagation(); onSelect(p.id); }}
                onDoubleClick={(e) => { e.stopPropagation(); onDrill(p.id); }}
                style={{ default: { cursor: 'pointer' } } as any}
              >
                <circle r={r * 1.8} fill={fill} opacity={0.22} />
                <circle
                  r={r}
                  fill={fill}
                  stroke="rgba(0,0,0,0.45)"
                  strokeWidth={0.7}
                />
                <text
                  x={0}
                  y={-r - 4}
                  textAnchor="middle"
                  style={{
                    fill: highlighted ? '#ff7900' : '#1a1a1a',
                    fontFamily: "'IBM Plex Sans', system-ui, sans-serif",
                    fontSize: 9,
                    fontWeight: highlighted ? 700 : 500,
                    paintOrder: 'stroke fill',
                    stroke: 'rgba(255,255,255,0.85)',
                    strokeWidth: 2.2,
                    strokeLinejoin: 'round',
                    pointerEvents: 'none',
                  } as any}
                >
                  {p.city}
                </text>
              </Marker>
            );
          })}
        </ZoomableGroup>
      </ComposableMap>

      <div style={{
        position: 'absolute', bottom: 12, left: 12,
        background: 'rgba(255,255,255,0.92)', color: '#1a1a1a',
        padding: '8px 10px', borderRadius: 6,
        fontSize: 11, lineHeight: 1.5,
        border: '1px solid #d0d0d0',
        maxWidth: 240, pointerEvents: 'none',
        boxShadow: '0 2px 8px rgba(0,0,0,0.15)',
      }}>
        <div><b>Click</b> a city to select</div>
        <div><b>Double-click</b> to drill in to devices</div>
        <div><b>Drag</b> to pan · <b>Scroll</b> to zoom</div>
      </div>
    </div>
  );
}
