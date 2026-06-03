// Audit-chain table. Rows render with a hash-link visual cue
// (prev_hash → this_hash) so the chain shape is legible without
// running the verifier.

import type { AuditEvent } from "../../lib/types";

interface Props {
  events: AuditEvent[];
  selectedSeq: number | null;
  onSelect: (e: AuditEvent) => void;
}

function shortHash(h: string): string {
  return h.length > 10 ? `${h.slice(0, 8)}…` : h;
}

export default function AuditTable({ events, selectedSeq, onSelect }: Props) {
  if (events.length === 0) {
    return <p className="text-text-muted text-xs">No audit events.</p>;
  }
  return (
    <div className="border border-bg-tertiary rounded overflow-hidden">
      <div className="grid grid-cols-[3rem_10rem_10rem_8rem_1fr_5rem] gap-2 px-2 py-1 text-[0.7rem] uppercase tracking-wide text-text-muted bg-bg-secondary">
        <span>#</span>
        <span>event_type</span>
        <span>actor / agent</span>
        <span>situation</span>
        <span>payload</span>
        <span className="text-right">hash</span>
      </div>
      <ul className="divide-y divide-bg-tertiary">
        {events.map((e) => {
          const active = selectedSeq === e.seq;
          return (
            <li
              key={e.seq}
              role="button"
              aria-selected={active}
              tabIndex={0}
              onClick={() => onSelect(e)}
              onKeyDown={(ev) => {
                if (ev.key === "Enter" || ev.key === " ") onSelect(e);
              }}
              className={`grid grid-cols-[3rem_10rem_10rem_8rem_1fr_5rem] gap-2 px-2 py-1 text-xs cursor-pointer ${
                active ? "bg-bg-tertiary" : "hover:bg-bg-secondary"
              }`}
            >
              <span className="text-text-muted">{e.seq}</span>
              <span className="font-mono">{e.event_type}</span>
              <span className="text-text-muted">
                {e.agent ?? e.actor ?? "—"}
              </span>
              <span className="text-text-muted truncate">
                {e.situation_id ?? "—"}
              </span>
              <span className="text-text-muted truncate">
                {Object.entries(e.payload)
                  .map(([k, v]) => {
                    const raw = JSON.stringify(v);
                    return `${k}=${raw.length > 40 ? raw.slice(0, 40) + "…" : raw}`;
                  })
                  .join(" · ")}
              </span>
              <span className="text-right font-mono text-text-muted">
                {shortHash(e.this_hash)}
              </span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
