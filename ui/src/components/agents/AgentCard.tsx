import type { AgentTile } from "../../lib/types";

interface Props {
  agent: AgentTile;
  runsAvailable: boolean;
}

const STATUS_VAR: Record<AgentTile["status"], string> = {
  idle: "var(--text-muted)",
  running: "var(--severity-medium)",
  error: "var(--severity-critical)",
};

function fmtAgo(iso: string | null): string {
  if (!iso) return "—";
  const ms = Date.now() - new Date(iso).getTime();
  if (ms < 60_000) return `${Math.round(ms / 1000)}s ago`;
  if (ms < 3_600_000) return `${Math.round(ms / 60_000)}m ago`;
  return `${Math.round(ms / 3_600_000)}h ago`;
}

export default function AgentCard({ agent, runsAvailable }: Props) {
  return (
    <article className="border border-bg-tertiary rounded p-3 text-xs space-y-2">
      <div className="flex items-center justify-between gap-2">
        <div className="font-mono text-sm">{agent.name}</div>
        <span className="flex items-center gap-1">
          <span
            className="inline-block w-2 h-2 rounded-full"
            style={{ backgroundColor: STATUS_VAR[agent.status] }}
          />
          <span className="text-text-muted uppercase tracking-wide text-[0.7rem]">
            {agent.status}
          </span>
        </span>
      </div>
      {runsAvailable ? (
        <dl className="grid grid-cols-[6rem_1fr] gap-y-1">
          <dt className="text-text-muted">queue</dt>
          <dd>{agent.queue_depth ?? "—"}</dd>
          <dt className="text-text-muted">recent ok</dt>
          <dd>{agent.recent_successful ?? "—"}</dd>
          <dt className="text-text-muted">recent fail</dt>
          <dd>{agent.recent_failed ?? "—"}</dd>
          <dt className="text-text-muted">rate</dt>
          <dd>
            {agent.success_rate_pct === null
              ? "—"
              : `${agent.success_rate_pct.toFixed(1)}%`}
          </dd>
          <dt className="text-text-muted">avg latency</dt>
          <dd>
            {agent.avg_latency_ms === null
              ? "—"
              : `${agent.avg_latency_ms.toFixed(0)} ms`}
          </dd>
          <dt className="text-text-muted">last run</dt>
          <dd>{fmtAgo(agent.last_run_at)}</dd>
        </dl>
      ) : (
        <div className="text-text-muted">
          last-run pill awaits Iter 7.8 `/agents/runs`.
        </div>
      )}
    </article>
  );
}
