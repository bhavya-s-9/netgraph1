// Agents-tab loader. LIVE: `GET /agents/health` returns names. The
// per-agent run history endpoint (`/agents/runs?agent=…`) lands in
// Iter 7.8; until then runtime fields render as null and per-agent
// tiles show "idle · awaiting Iter 7.8".

import { useCallback, useEffect, useState } from "react";

import { agentsAPI } from "../lib/api";
import type { AgentTile } from "../lib/types";

export interface AgentsState {
  agents: AgentTile[];
  loading: boolean;
  error: Error | null;
  runsAvailable: boolean;
  refresh: () => void;
}

const POLL_MS = 30_000;

function namesToTiles(names: string[]): AgentTile[] {
  return names.map((name) => ({
    name,
    status: "idle",
    queue_depth: null,
    recent_successful: null,
    recent_failed: null,
    success_rate_pct: null,
    avg_latency_ms: null,
    last_run_at: null,
  }));
}

export function useAgents(): AgentsState {
  const [agents, setAgents] = useState<AgentTile[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<Error | null>(null);
  const [runsAvailable, setRunsAvailable] = useState(false);
  const [tick, setTick] = useState(0);

  const refresh = useCallback(() => setTick((n) => n + 1), []);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    (async () => {
      try {
        const names = await agentsAPI.listAgents();
        if (cancelled) return;
        try {
          const runs = await agentsAPI.listAgentRuns();
          if (cancelled) return;
          // Merge runs onto the name list so the tile order stays stable.
          const byName = new Map(runs.map((r) => [r.name, r]));
          setAgents(
            names.map(
              (n) =>
                byName.get(n) ?? namesToTiles([n])[0],
            ),
          );
          setRunsAvailable(true);
        } catch {
          if (cancelled) return;
          setAgents(namesToTiles(names));
          setRunsAvailable(false);
        }
        setError(null);
      } catch (e) {
        if (!cancelled) setError(e as Error);
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [tick]);

  useEffect(() => {
    const id = window.setInterval(refresh, POLL_MS);
    return () => window.clearInterval(id);
  }, [refresh]);

  return { agents, loading, error, runsAvailable, refresh };
}
