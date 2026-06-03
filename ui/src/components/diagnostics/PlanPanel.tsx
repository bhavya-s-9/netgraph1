import type { Plan } from "../../lib/types";

interface Props {
  plan: Plan;
}

function expiresIn(iso: string): string {
  const ms = new Date(iso).getTime() - Date.now();
  if (ms < 0) return "expired";
  const m = Math.floor(ms / 60_000);
  const s = Math.floor((ms % 60_000) / 1000);
  return `${m}m ${s}s`;
}

export default function PlanPanel({ plan }: Props) {
  return (
    <section>
      <h2 className="text-sm font-semibold mb-2">Proposed plan</h2>
      <div className="border border-bg-tertiary rounded p-3 text-xs space-y-2">
        <dl className="grid grid-cols-[10rem_1fr] gap-y-1">
          <dt className="text-text-muted">Plan id</dt>
          <dd className="font-mono">{plan.plan_id}</dd>
          <dt className="text-text-muted">Intent</dt>
          <dd>{plan.intent}</dd>
          <dt className="text-text-muted">Device</dt>
          <dd className="font-mono">{plan.device}</dd>
          <dt className="text-text-muted">Vendor</dt>
          <dd>{plan.vendor}</dd>
          <dt className="text-text-muted">Reversal</dt>
          <dd>{plan.reversal_intent ?? <em>none</em>}</dd>
          <dt className="text-text-muted">Non-rollbackable</dt>
          <dd>{plan.non_rollbackable ? "YES" : "no"}</dd>
          <dt className="text-text-muted">Expires</dt>
          <dd>{expiresIn(plan.expires_at)}</dd>
        </dl>
        <details>
          <summary className="text-text-muted cursor-pointer">
            Rendered commands ({plan.rendered_commands.length})
          </summary>
          <pre className="mt-1 bg-bg-tertiary rounded p-2 overflow-x-auto text-[0.78rem]">
{plan.rendered_commands.join("\n")}
          </pre>
        </details>
        <details>
          <summary className="text-text-muted cursor-pointer">Parameters</summary>
          <pre className="mt-1 bg-bg-tertiary rounded p-2 overflow-x-auto text-[0.78rem]">
{JSON.stringify(plan.params, null, 2)}
          </pre>
        </details>
      </div>
    </section>
  );
}
