// Audit-tab filter row — filters by event_type prefix and situation id.
// Pure UI; useAudit() does not yet honour them since the read endpoint
// lands Iter 7. State is kept local so the filter shape is locked-in
// against the eventual `/agents/audit/events?event_type=&situation_id=`
// query.

import { useEffect, useRef, useState } from "react";

interface Props {
  eventTypePrefix: string;
  situationId: string;
  onChange: (next: { eventTypePrefix?: string; situationId?: string }) => void;
}

const DEBOUNCE_MS = 200;

export default function AuditFilters({
  eventTypePrefix,
  situationId,
  onChange,
}: Props) {
  const [localPrefix, setLocalPrefix] = useState(eventTypePrefix);
  const [localSit, setLocalSit] = useState(situationId);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  function debounced(next: { eventTypePrefix?: string; situationId?: string }) {
    if (timerRef.current !== null) clearTimeout(timerRef.current);
    timerRef.current = setTimeout(() => onChange(next), DEBOUNCE_MS);
  }

  useEffect(() => () => { if (timerRef.current !== null) clearTimeout(timerRef.current); }, []);

  return (
    <div className="flex gap-2 items-baseline text-xs">
      <label className="flex items-center gap-1">
        event_type starts with
        <input
          value={localPrefix}
          onChange={(e) => {
            setLocalPrefix(e.target.value);
            debounced({ eventTypePrefix: e.target.value });
          }}
          placeholder="APPROVAL"
          className="bg-bg-secondary border border-bg-tertiary rounded px-2 py-1 ml-1 w-32"
        />
      </label>
      <label className="flex items-center gap-1">
        situation
        <input
          value={localSit}
          onChange={(e) => {
            setLocalSit(e.target.value);
            debounced({ situationId: e.target.value });
          }}
          placeholder="sit_…"
          className="bg-bg-secondary border border-bg-tertiary rounded px-2 py-1 ml-1 w-44"
        />
      </label>
    </div>
  );
}
