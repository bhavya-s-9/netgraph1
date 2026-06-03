// Agents tab. Wires LIVE `GET /agents/health` (per src/agents/main.py:34)
// for the agent name list. Per-agent run history + queue depth + rate +
// last-run come from `/agents/runs` (Iter 7.8); until that lands the
// cards render the name + idle status only.

import { useAgents } from "../../hooks/useAgents";
import AgentCard from "./AgentCard";

export default function AgentGrid() {
  const { agents, loading, error, runsAvailable, refresh } = useAgents();

  return (
    <div className="space-y-3">
      <div className="flex items-baseline justify-between">
        <div>
          <h1 className="text-2xl font-semibold">Agents</h1>
          <p className="text-text-muted text-xs">
            {loading
              ? "Loading /agents/health…"
              : `${agents.length} agent${agents.length === 1 ? "" : "s"} registered`}
            {!loading && !runsAvailable && " · run-history fixture (waits Iter 7.8 `/agents/runs`)"}
          </p>
        </div>
        <button
          type="button"
          onClick={refresh}
          className="text-xs border border-bg-tertiary rounded px-3 py-1 hover:bg-bg-secondary"
        >
          Refresh
        </button>
      </div>
      {error && (
        <div className="border border-[var(--severity-critical)] text-[var(--severity-critical)] rounded p-2 text-xs">
          /agents/health unreachable: {error.message}. Backend at{" "}
          <code>http://127.0.0.1:8105</code>.
        </div>
      )}
      <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-3">
        {agents.map((a, i) => (
          <AgentCard key={`${i}-${a.name}`} agent={a} runsAvailable={runsAvailable} />
        ))}
      </div>
    </div>
  );
}
