import type { AuditEvent } from "../../lib/types";

interface Props {
  events: AuditEvent[];
}

function shortHash(h: string): string {
  return h.length > 10 ? `${h.slice(0, 8)}…` : h;
}

export default function AuditTrailPanel({ events }: Props) {
  return (
    <section>
      <h2 className="text-sm font-semibold mb-2">Audit trail</h2>
      <ol className="border border-bg-tertiary rounded divide-y divide-bg-tertiary">
        {events.map((e) => (
          <li
            key={e.seq}
            className="p-2 text-xs grid grid-cols-[2rem_9rem_8rem_1fr_5rem] gap-2 items-baseline"
          >
            <span className="text-text-muted">#{e.seq}</span>
            <span className="font-mono">{e.event_type}</span>
            <span className="text-text-muted">
              {e.agent ?? e.actor ?? "—"}
            </span>
            <span className="text-text-muted truncate">
              {Object.entries(e.payload)
                .map(([k, v]) => `${k}=${JSON.stringify(v)}`)
                .join(" · ")}
            </span>
            <span className="text-text-muted font-mono text-right">
              {shortHash(e.this_hash)}
            </span>
          </li>
        ))}
      </ol>
    </section>
  );
}
