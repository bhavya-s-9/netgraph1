// Focused topology view — opens from a per-turn button in an agent bubble.
// Shows ONLY the POPs/devices/links the answer touched, not the whole map.
// Filters the pop-graph payload down to mentioned POPs + the edges that
// directly connect them so the modal isn't visually noisy.

import { useEffect, useMemo, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';

import { twinAPI } from '../../lib/api';
import type { AgentMentions, PathOption, PopNode, PopEdge } from '../../lib/api';
import { PopMap2D } from './PopMap2D';
import { PathMapView } from './PathMapView';

interface Props {
  mentions: AgentMentions;
  paths?: PathOption[];
  onClose: () => void;
}

export function hasMentions(m: AgentMentions | undefined): boolean {
  if (!m) return false;
  return (
    m.pops.length + m.devices.length + m.link_ids.length +
    m.service_ids.length + m.customer_ids.length
  ) > 0;
}

// Smart label based on what the turn actually mentioned. Keeps the
// operator's expectation set before they click. `paths` takes precedence:
// if we know there are N candidate paths, that's the most useful thing to
// preview.
export function mentionButtonLabel(m: AgentMentions, paths?: PathOption[]): string {
  const n = paths?.length ?? 0;
  if (n === 1) return 'Show path';
  if (n >= 2) return `Show ${n} paths`;
  const pops = mentionedPops(m);
  if (m.link_ids.length > 0 && pops.size >= 2) return 'Show affected path';
  if (pops.size >= 2) return 'Show corridor';
  if (pops.size === 1) return `Show POP · ${[...pops][0]}`;
  if (m.service_ids.length > 0) return 'Show affected services';
  if (m.link_ids.length > 0) return 'Show affected links';
  return 'Show on map';
}

// POPs = explicitly mentioned POPs UNION POP prefix of any mentioned device.
function mentionedPops(m: AgentMentions): Set<string> {
  const out = new Set<string>();
  for (const p of m.pops) out.add(p.toUpperCase());
  for (const d of m.devices) {
    const pop = d.split('-')[0]?.toUpperCase();
    if (pop && pop.length === 3) out.add(pop);
  }
  return out;
}

export function MentionMapModal({ mentions, paths, onClose }: Props) {
  const usePathView = !!paths && paths.length > 0;
  const wrapRef = useRef<HTMLDivElement | null>(null);
  const [dim, setDim] = useState({ w: 800, h: 500 });

  const popQ = useQuery({
    queryKey: ['twin', 'pop-graph'],
    queryFn: twinAPI.popGraph,
    staleTime: 60_000,
  });

  const focusPops = useMemo(() => mentionedPops(mentions), [mentions]);

  // Filter payload down to mentioned POPs + the edges that connect them.
  const filtered = useMemo(() => {
    if (!popQ.data) return { pops: [] as PopNode[], edges: [] as PopEdge[] };
    const pops = popQ.data.pops.filter((p) => focusPops.has(p.id.toUpperCase()));
    const idSet = new Set(pops.map((p) => p.id.toUpperCase()));
    const edges = popQ.data.edges.filter(
      (e) => idSet.has(e.a.toUpperCase()) && idSet.has(e.b.toUpperCase()),
    );
    return { pops, edges };
  }, [popQ.data, focusPops]);

  // Escape to close.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  // Measure the canvas area for PopMap2D.
  useEffect(() => {
    if (!wrapRef.current) return;
    const measure = () => {
      const r = wrapRef.current!.getBoundingClientRect();
      setDim({ w: Math.max(320, r.width), h: Math.max(320, r.height) });
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(wrapRef.current);
    return () => ro.disconnect();
  }, []);

  const noMatches = !popQ.isLoading && filtered.pops.length === 0 && focusPops.size > 0;

  return (
    <div
      className="ng-mention-modal-backdrop"
      onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}
    >
      <div className="ng-mention-modal" role="dialog" aria-modal="true">
        <header className="ng-mention-modal-head">
          <div>
            <div className="ng-mention-modal-title">{mentionButtonLabel(mentions, paths)}</div>
            <div className="ng-mention-modal-sub">
              {usePathView ? (
                <>
                  {paths!.length} candidate{paths!.length === 1 ? '' : 's'}
                  {paths!.some((p) => p.chosen || p.feasible === true) && ' · chosen highlighted'}
                </>
              ) : (
                <>
                  {focusPops.size} POP{focusPops.size === 1 ? '' : 's'}
                  {mentions.link_ids.length > 0 && ` · ${mentions.link_ids.length} link${mentions.link_ids.length === 1 ? '' : 's'}`}
                  {mentions.service_ids.length > 0 && ` · ${mentions.service_ids.length} service${mentions.service_ids.length === 1 ? '' : 's'}`}
                  {mentions.customer_ids.length > 0 && ` · ${mentions.customer_ids.length} customer${mentions.customer_ids.length === 1 ? '' : 's'}`}
                </>
              )}
            </div>
          </div>
          <button
            type="button"
            className="ng-mention-modal-close"
            onClick={onClose}
            aria-label="Close"
          >
            <span className="ms">close</span>
          </button>
        </header>
        <div className="ng-mention-modal-body" ref={wrapRef}>
          {usePathView ? (
            <PathMapView paths={paths!} width={dim.w} height={dim.h} />
          ) : (
            <>
              {popQ.isLoading && <p style={{ padding: 20 }}>Loading topology…</p>}
              {popQ.error && (
                <p style={{ padding: 20, color: 'var(--crit)' }}>
                  Failed to load: {(popQ.error as Error).message}
                </p>
              )}
              {noMatches && (
                <p style={{ padding: 20 }}>
                  None of the mentioned POPs are in the current topology payload.
                </p>
              )}
              {popQ.data && filtered.pops.length > 0 && (
                <PopMap2D
                  pops={filtered.pops}
                  edges={filtered.edges}
                  selectedPop={null}
                  highlightPops={focusPops}
                  onSelect={() => { /* passive */ }}
                  onDrill={() => { /* passive */ }}
                  width={dim.w}
                  height={dim.h}
                />
              )}
            </>
          )}
        </div>
        {!usePathView && (mentions.link_ids.length > 0 || mentions.service_ids.length > 0) && (
          <footer className="ng-mention-modal-foot">
            {mentions.link_ids.length > 0 && (
              <div><strong>Links:</strong> {mentions.link_ids.slice(0, 12).join(', ')}{mentions.link_ids.length > 12 ? ` +${mentions.link_ids.length - 12}` : ''}</div>
            )}
            {mentions.service_ids.length > 0 && (
              <div><strong>Services:</strong> {mentions.service_ids.slice(0, 12).join(', ')}{mentions.service_ids.length > 12 ? ` +${mentions.service_ids.length - 12}` : ''}</div>
            )}
          </footer>
        )}
      </div>
    </div>
  );
}
