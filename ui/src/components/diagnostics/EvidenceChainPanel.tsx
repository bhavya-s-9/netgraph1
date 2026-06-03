import type { EvidenceStep } from "../../lib/types";

interface Props {
  steps: EvidenceStep[];
}

function durMs(step: EvidenceStep): number {
  return new Date(step.ended_at).getTime() - new Date(step.started_at).getTime();
}

export default function EvidenceChainPanel({ steps }: Props) {
  return (
    <section>
      <h2 className="text-sm font-semibold mb-2">Evidence chain</h2>
      <ol className="border border-bg-tertiary rounded divide-y divide-bg-tertiary">
        {steps.map((s) => (
          <li key={s.step} className="p-2 text-xs grid grid-cols-[3rem_8rem_1fr_5rem] gap-2 items-baseline">
            <span className="text-text-muted">#{s.step}</span>
            <span className="font-mono">{s.node}</span>
            <span className="text-text-muted truncate">
              {Object.entries(s.details)
                .map(([k, v]) => {
                  const raw = JSON.stringify(v);
                  const val = raw.length > 40 ? raw.slice(0, 40) + "…" : raw;
                  return `${k}=${val}`;
                })
                .join(" · ")}
              {s.tool_calls && s.tool_calls.length > 0 && (
                <span className="block mt-1">
                  tools: {s.tool_calls.map((t) => t.name).join(", ")}
                </span>
              )}
            </span>
            <span className="text-right text-text-muted">{durMs(s)} ms</span>
          </li>
        ))}
      </ol>
    </section>
  );
}
