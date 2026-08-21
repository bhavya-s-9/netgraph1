import { useCallback, useEffect, useState } from 'react';

import { discussionsAPI, type AgentMentions, type DiscussionTurn, type PathOption } from '../../lib/api';

// Chat-history hook with two modes:
//   1. persistKey starts with "disc-<id>"  → hydrate from + append to the
//      server-side discussion store (persistent across devices).
//   2. any other persistKey                 → LocalStorage (per-browser).
//   3. undefined                             → in-memory only (ephemeral).
const PREFIX = 'netgraph.chat.';
const DISC_PREFIX = 'disc-';

export interface Turn {
  role: 'user' | 'agent';
  markdown: string;
  traceId?: string;
  agent?: string;
  // Per-turn mentions drive the "Show on map" button in the agent bubble.
  // Server-side discussions currently don't persist this — that's fine, it
  // regenerates the next time the discussion is used and the button is a
  // nice-to-have per turn.
  mentions?: AgentMentions;
  // Path candidates for feasibility/mitigation answers — chosen one flagged.
  // Same persistence caveat as mentions.
  path_options?: PathOption[];
  // Which LLM produced this turn — surfaced as a small badge on the bubble.
  model?: string | null;
}

function readStorage(key: string): Turn[] {
  try {
    const raw = localStorage.getItem(PREFIX + key);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed as Turn[];
  } catch {
    return [];
  }
}

function writeStorage(key: string, turns: Turn[]): void {
  try {
    localStorage.setItem(PREFIX + key, JSON.stringify(turns));
  } catch {
    /* quota / unavailable — silent. */
  }
}

function discussionIdFromKey(key: string | undefined): string | null {
  if (!key || !key.startsWith(DISC_PREFIX)) return null;
  return key.slice(DISC_PREFIX.length);
}

function turnFromServer(t: DiscussionTurn): Turn {
  return {
    role: t.role,
    markdown: t.markdown,
    traceId: t.trace_id ?? undefined,
    agent: t.agent_name ?? undefined,
  };
}

export function useChatHistory(key: string | undefined): {
  turns: Turn[];
  appendUser: (markdown: string) => void;
  appendAgent: (turn: Omit<Turn, 'role'>) => void;
  clear: () => void;
} {
  const storageKey = key ?? '__ephemeral__';
  const discId = discussionIdFromKey(key);
  const [turns, setTurns] = useState<Turn[]>([]);

  // Hydrate on key change.
  useEffect(() => {
    if (discId) {
      // Server-side discussion
      discussionsAPI.get(discId)
        .then((d) => setTurns(d.turns.map(turnFromServer)))
        .catch(() => setTurns([]));
    } else if (key) {
      setTurns(readStorage(storageKey));
    } else {
      setTurns([]);
    }
  }, [key, storageKey, discId]);

  const appendUser = useCallback(
    (markdown: string) => {
      setTurns((prev) => {
        const next = [...prev, { role: 'user' as const, markdown }];
        if (discId) {
          discussionsAPI.appendTurn(discId, {
            role: 'user', markdown, at: Date.now() / 1000,
          }).then(() => {
            window.dispatchEvent(new CustomEvent('ng:discussions-changed'));
          }).catch(() => { /* silent — UI still shows the turn */ });
        } else if (key) {
          writeStorage(storageKey, next);
        }
        return next;
      });
    },
    [key, storageKey, discId],
  );

  const appendAgent = useCallback(
    (turn: Omit<Turn, 'role'>) => {
      setTurns((prev) => {
        const next = [...prev, { role: 'agent' as const, ...turn }];
        if (discId) {
          discussionsAPI.appendTurn(discId, {
            role: 'agent',
            markdown: turn.markdown,
            at: Date.now() / 1000,
            agent_name: turn.agent,
            trace_id: turn.traceId,
          }).then(() => {
            window.dispatchEvent(new CustomEvent('ng:discussions-changed'));
          }).catch(() => { /* silent */ });
        } else if (key) {
          writeStorage(storageKey, next);
        }
        return next;
      });
    },
    [key, storageKey, discId],
  );

  const clear = useCallback(() => {
    setTurns([]);
    if (discId) {
      discussionsAPI.delete(discId).catch(() => { /* ignore */ });
    } else if (key) {
      try { localStorage.removeItem(PREFIX + storageKey); } catch { /* ignore */ }
    }
  }, [key, storageKey, discId]);

  return { turns, appendUser, appendAgent, clear };
}
