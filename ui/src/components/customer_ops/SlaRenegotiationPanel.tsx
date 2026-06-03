// Renders sla_renegotiation_proposals[] per the Customer Ops Agent
// v1 schema (D11 row in prompts/customer_ops/v1_schema.json).

import type { SlaRenegotiationProposal } from "../../lib/types";

interface Props {
  proposals: SlaRenegotiationProposal[];
}

function fmtTarget(target: Record<string, unknown>): string {
  return Object.entries(target)
    .map(([k, v]) => `${k}=${typeof v === "number" ? v : JSON.stringify(v)}`)
    .join(", ");
}

export default function SlaRenegotiationPanel({ proposals }: Props) {
  if (proposals.length === 0) {
    return (
      <p className="text-text-muted text-xs">
        No renegotiation proposals — current targets achievable on existing
        paths.
      </p>
    );
  }
  return (
    <ul className="space-y-2">
      {proposals.map((p) => (
        <li
          key={p.service_id}
          className="border border-bg-tertiary rounded p-3 text-xs space-y-1"
        >
          <div className="flex items-baseline justify-between gap-2">
            <span className="font-mono">{p.service_id}</span>
          </div>
          <div className="grid grid-cols-[7rem_1fr] gap-y-1">
            <span className="text-text-muted">current</span>
            <span className="font-mono">{fmtTarget(p.current_target)}</span>
            <span className="text-text-muted">suggested</span>
            <span className="font-mono text-[var(--severity-medium)]">
              {fmtTarget(p.suggested_target)}
            </span>
          </div>
          <p className="text-text-muted leading-relaxed">{p.justification}</p>
        </li>
      ))}
    </ul>
  );
}
