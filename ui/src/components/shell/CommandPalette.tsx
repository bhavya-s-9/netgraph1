// Ctrl+K command palette — the NOC keyboard entry point.
//
// Actions available:
//   * Jump to a route (/, /faults, /chat, /topology)
//   * Ask a POP: "what's happening on <POP>" → routes to Generalist
//   * Look up a customer (substring): "show me <customer>" → routes to Feasibility/Generalist
//   * Common ready-to-fire prompts (current faults, sellable on X→Y, what if X drops)
//   * Free text: hit Enter → opens /chat with the text as an auto-submitted prompt.
//
// Design goals:
//   * Keyboard first — arrow keys, Enter, Escape, no mouse required.
//   * Fuzzy-ish substring match. Not a full search engine — just filter.
//   * Backdrop click OR Escape closes.

import { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';

interface Command {
  id: string;
  label: string;
  hint: string;
  action: () => void;
  keywords?: string[];
}

interface Props {
  open: boolean;
  onClose: () => void;
}

const DEFAULT_QUICK_PROMPTS: Array<{ label: string; prompt: string; agent?: string }> = [
  { label: 'What are the current faults?', prompt: 'What are the current faults in the network?' },
  { label: 'What alarms are firing right now?', prompt: 'What alarms are firing right now?' },
  { label: 'Which links need upgrading?', prompt: 'Which links need upgrading across the network?', agent: 'feasibility' },
  { label: 'What if AMS goes down for 4 hours?', prompt: 'What if AMS goes down for 4 hours?', agent: 'mitigation' },
  { label: 'Sellable bandwidth PAR→FRA (standard)', prompt: 'How much can we sell on PAR to FRA for standard class?', agent: 'feasibility' },
];

// Common POP codes — used to auto-suggest "what's happening on <POP>".
const POPS = [
  'PAR', 'LON', 'FRA', 'AMS', 'MAD', 'MIL', 'MUN', 'BRU', 'LIS', 'ZUR', 'DUB',
  'MAN', 'LYS', 'MAR', 'STO', 'CPH', 'HEL', 'WAW', 'PRG', 'VIE', 'ATH', 'IST',
  'NYC', 'CHI', 'MIA', 'LAX', 'SFO', 'SEA', 'DEN', 'ATL', 'YYZ', 'YUL',
  'SAO', 'RIO', 'MEX', 'BOG', 'EZE',
  'TYO', 'HKG', 'SIN', 'SYD', 'BLR', 'BOM', 'DEL', 'BKK', 'KUL', 'JKT', 'MNL', 'ICN', 'PVG',
  'CAI', 'JNB', 'DUR', 'LOS', 'NBO', 'CMN', 'RUH', 'DOH', 'TLV',
];

export function CommandPalette({ open, onClose }: Props) {
  const [query, setQuery] = useState('');
  const [selectedIdx, setSelectedIdx] = useState(0);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const navigate = useNavigate();

  useEffect(() => {
    if (open) {
      setQuery('');
      setSelectedIdx(0);
      // Focus input on next tick so the browser doesn't skip focus during mount.
      setTimeout(() => inputRef.current?.focus(), 0);
    }
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') { e.preventDefault(); onClose(); }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  const commands: Command[] = useMemo(() => {
    const q = query.trim();
    const list: Command[] = [];

    // Route jumps — always available.
    list.push({
      id: 'go:dashboard',
      label: 'Go to Dashboard',
      hint: '/',
      action: () => { navigate('/'); onClose(); },
      keywords: ['home', 'overview', 'noc'],
    });
    list.push({
      id: 'go:faults',
      label: 'Go to Fault queue',
      hint: '/faults',
      action: () => { navigate('/faults'); onClose(); },
      keywords: ['queue', 'incidents', 'tickets'],
    });
    list.push({
      id: 'go:chat',
      label: 'Go to Chat',
      hint: '/chat',
      action: () => { navigate('/chat'); onClose(); },
      keywords: ['ask', 'question'],
    });
    list.push({
      id: 'go:topology',
      label: 'Go to Topology',
      hint: '/topology',
      action: () => { navigate('/topology'); onClose(); },
      keywords: ['map', 'globe'],
    });

    // Quick prompts.
    for (const p of DEFAULT_QUICK_PROMPTS) {
      list.push({
        id: `prompt:${p.label}`,
        label: p.label,
        hint: 'Ask',
        action: () => {
          const qs = new URLSearchParams({ prompt: p.prompt });
          if (p.agent) qs.set('agent', p.agent);
          navigate(`/chat?${qs.toString()}`);
          onClose();
        },
        keywords: ['ask', 'chat', p.prompt.toLowerCase()],
      });
    }

    // POP-anchored quick actions if the query matches a POP code.
    if (q) {
      const qu = q.toUpperCase();
      const popMatches = POPS.filter((p) => p.includes(qu)).slice(0, 5);
      for (const pop of popMatches) {
        list.push({
          id: `pop:alarms:${pop}`,
          label: `Show alarms on ${pop}`,
          hint: 'Ask Generalist',
          action: () => {
            navigate(`/chat?prompt=${encodeURIComponent(`What alarms are firing on ${pop}?`)}`);
            onClose();
          },
        });
        list.push({
          id: `pop:whatif:${pop}`,
          label: `What if ${pop} drops for 4 hours?`,
          hint: 'Ask Mitigation',
          action: () => {
            navigate(`/chat?agent=mitigation&prompt=${encodeURIComponent(
              `What if ${pop} drops for 4 hours?`,
            )}`);
            onClose();
          },
        });
      }
    }

    // Free-text catch-all: whatever they typed becomes a chat prompt.
    if (q) {
      list.push({
        id: 'freetext',
        label: `Ask: "${q}"`,
        hint: 'Send to chat',
        action: () => {
          navigate(`/chat?prompt=${encodeURIComponent(q)}`);
          onClose();
        },
      });
    }
    return list;
  }, [query, navigate, onClose]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return commands;
    return commands.filter((c) => {
      const hay = (c.label + ' ' + c.hint + ' ' + (c.keywords ?? []).join(' ')).toLowerCase();
      return hay.includes(q);
    });
  }, [commands, query]);

  useEffect(() => {
    if (selectedIdx >= filtered.length) setSelectedIdx(0);
  }, [filtered.length, selectedIdx]);

  const onKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setSelectedIdx((i) => Math.min(i + 1, filtered.length - 1));
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setSelectedIdx((i) => Math.max(i - 1, 0));
    } else if (e.key === 'Enter') {
      e.preventDefault();
      const cmd = filtered[selectedIdx];
      if (cmd) cmd.action();
    }
  };

  if (!open) return null;

  return (
    <div
      className="ng-cmdk-backdrop"
      onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}
    >
      <div className="ng-cmdk" role="dialog" aria-modal="true">
        <div className="ng-cmdk-searchrow">
          <span className="ng-cmdk-icon ms">search</span>
          <input
            ref={inputRef}
            type="text"
            className="ng-cmdk-input"
            placeholder="Jump to · ask · search POP or customer…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={onKeyDown}
          />
          <kbd className="ng-cmdk-esc" onClick={onClose}>Esc</kbd>
        </div>
        <ul className="ng-cmdk-list">
          {filtered.length === 0 && (
            <li className="ng-cmdk-empty">No matches.</li>
          )}
          {filtered.map((cmd, i) => (
            <li
              key={cmd.id}
              className={`ng-cmdk-row ${i === selectedIdx ? 'sel' : ''}`}
              onMouseEnter={() => setSelectedIdx(i)}
              onClick={cmd.action}
            >
              <span className="ng-cmdk-label">{cmd.label}</span>
              <span className="ng-cmdk-hint">{cmd.hint}</span>
            </li>
          ))}
        </ul>
        <footer className="ng-cmdk-foot">
          <span><kbd>↑↓</kbd> navigate</span>
          <span><kbd>↵</kbd> select</span>
          <span><kbd>Esc</kbd> close</span>
        </footer>
      </div>
    </div>
  );
}
