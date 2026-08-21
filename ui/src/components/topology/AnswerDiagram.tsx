// Inline answer diagram — small static SVG that sits below the agent's
// text bubble. Shows exactly what the answer talked about, nothing else.
//
// Purpose: replace the draggable world-map modal. The map was too heavy
// for "show me the path" answers; a static hop strip is what's actually
// useful — you glance, you understand, you move on.
//
// Two flavours based on what the answer carries:
//   * PATH — one candidate path (chosen highlighted, alternatives thin)
//     rendered as a horizontal hop strip: PAR ─ AMS ─ FRA
//     with latency + carrier per segment.
//   * CORRIDOR — endpoints only, one path between them.
// If the answer has no path_options AND no useful POP list, render nothing.

import type { PathOption } from '../../lib/api';

interface Props {
  paths: PathOption[];
}

const CHOSEN_COLOUR = 'var(--ng-orange, #ff7900)';
const ALT_COLOUR = 'rgba(155, 168, 200, 0.55)';
const DOT_R = 6;
const ALT_DOT_R = 4;
const ROW_HEIGHT = 44;
const LABEL_HEIGHT = 18;
const H_PAD = 24;

function fmtLatency(ms: number | null): string {
  if (ms == null) return '';
  return `${ms.toFixed(1)}ms`;
}

function fmtBw(gbps: number | null): string {
  if (gbps == null) return '';
  return gbps >= 100 ? `${gbps.toFixed(0)}G` : `${gbps.toFixed(1)}G`;
}

export function AnswerDiagram({ paths }: Props) {
  if (!paths || paths.length === 0) return null;
  // Only render paths that have a real POP chain (≥2 hops).
  const usable = paths.filter((p) => p.pops && p.pops.length >= 2);
  if (usable.length === 0) return null;

  const width = 640;
  const rows = usable.slice(0, 5); // cap 5 alternatives
  const height = rows.length * ROW_HEIGHT + LABEL_HEIGHT + 10;

  return (
    <div className="ng-answer-diagram">
      <svg
        width="100%"
        height={height}
        viewBox={`0 0 ${width} ${height}`}
        preserveAspectRatio="xMidYMid meet"
        className="ng-answer-svg"
      >
        {rows.map((path, i) => {
          const isChosen = path.chosen || path.feasible === true;
          const y = LABEL_HEIGHT + i * ROW_HEIGHT + ROW_HEIGHT / 2;
          const pops = path.pops;
          const n = pops.length;
          // Evenly space hop dots between the two horizontal pads.
          const usable_w = width - H_PAD * 2;
          const step = n > 1 ? usable_w / (n - 1) : 0;
          const dotXs = pops.map((_, j) => H_PAD + j * step);
          const dotR = isChosen ? DOT_R : ALT_DOT_R;
          const strokeW = isChosen ? 3 : 1.5;
          const strokeDash = isChosen ? undefined : '5 4';

          return (
            <g key={`${path.label}-${i}`}>
              {/* Path label + metrics on the left of the row */}
              <text
                x={0}
                y={y - dotR - 6}
                className={`ng-diagram-rowlabel ${isChosen ? 'chosen' : ''}`}
              >
                {path.label}{isChosen ? ' · chosen' : ''}
                {' — '}
                {fmtLatency(path.total_latency_ms)}
                {path.bottleneck_gbps != null && ` · ${fmtBw(path.bottleneck_gbps)}`}
                {path.hop_count > 0 && ` · ${path.hop_count} hops`}
              </text>
              {/* The line connecting the hops */}
              {n > 1 && (
                <line
                  x1={dotXs[0]}
                  y1={y}
                  x2={dotXs[n - 1]}
                  y2={y}
                  stroke={isChosen ? CHOSEN_COLOUR : ALT_COLOUR}
                  strokeWidth={strokeW}
                  strokeDasharray={strokeDash}
                  strokeLinecap="round"
                />
              )}
              {/* Hop dots + POP labels */}
              {pops.map((pop, j) => {
                const cx = dotXs[j];
                const isEndpoint = j === 0 || j === n - 1;
                return (
                  <g key={`${pop}-${j}`}>
                    <circle
                      cx={cx}
                      cy={y}
                      r={isEndpoint ? dotR + 1 : dotR - 1}
                      fill={isChosen ? CHOSEN_COLOUR : ALT_COLOUR}
                      stroke={isChosen ? '#fff' : 'transparent'}
                      strokeWidth={isChosen && isEndpoint ? 1.5 : 0}
                    />
                    <text
                      x={cx}
                      y={y + dotR + 12}
                      className="ng-diagram-pop"
                      textAnchor="middle"
                    >
                      {pop}
                    </text>
                  </g>
                );
              })}
            </g>
          );
        })}
      </svg>
    </div>
  );
}
