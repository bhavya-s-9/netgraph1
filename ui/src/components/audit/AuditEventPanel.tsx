import type { AuditEvent } from "../../lib/types";

interface Props {
  event: AuditEvent;
  onClose: () => void;
}

export default function AuditEventPanel({ event, onClose }: Props) {
  return (
    <aside className="border border-bg-tertiary rounded p-3 text-xs space-y-2">
      <div className="flex items-baseline justify-between">
        <div className="font-semibold">Audit event #{event.seq}</div>
        <button
          type="button"
          onClick={onClose}
          className="text-text-muted hover:text-text-primary"
        >
          ×
        </button>
      </div>
      <dl className="grid grid-cols-[7rem_1fr] gap-y-1">
        <dt className="text-text-muted">event_type</dt>
        <dd className="font-mono">{event.event_type}</dd>
        <dt className="text-text-muted">recorded_at</dt>
        <dd>{event.recorded_at}</dd>
        <dt className="text-text-muted">agent</dt>
        <dd>{event.agent ?? "—"}</dd>
        <dt className="text-text-muted">actor</dt>
        <dd>{event.actor ?? "—"}</dd>
        <dt className="text-text-muted">situation</dt>
        <dd>{event.situation_id ?? "—"}</dd>
        <dt className="text-text-muted">prev_hash</dt>
        <dd className="font-mono break-all">{event.prev_hash}</dd>
        <dt className="text-text-muted">this_hash</dt>
        <dd className="font-mono break-all">{event.this_hash}</dd>
      </dl>
      <details>
        <summary className="text-text-muted cursor-pointer">payload</summary>
        <pre className="mt-1 bg-bg-tertiary rounded p-2 overflow-x-auto text-[0.78rem]">
{JSON.stringify(event.payload, null, 2)}
        </pre>
      </details>
    </aside>
  );
}
