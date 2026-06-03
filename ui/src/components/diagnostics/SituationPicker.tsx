// Picker shown when no situation id is in the URL. Mirrors the small
// list inside Operations but limited to the high-value statuses an
// operator typically drills into (AWAITING_APPROVAL first, then
// PROMOTED).

import { Link } from "react-router-dom";

import type { Situation } from "../../lib/types";

interface Props {
  situations: Situation[];
}

const PRIORITY: Situation["status"][] = [
  "AWAITING_APPROVAL",
  "PROMOTED",
  "ENRICHING",
  "EXECUTING",
];

export default function SituationPicker({ situations }: Props) {
  const candidates = situations
    .filter((s) => PRIORITY.includes(s.status))
    .sort(
      (a, b) =>
        PRIORITY.indexOf(a.status) - PRIORITY.indexOf(b.status) ||
        new Date(a.detectedAt).getTime() - new Date(b.detectedAt).getTime(),
    );

  if (candidates.length === 0) {
    return (
      <p className="text-text-muted text-sm">
        No live situations to drill into. Promote one from the Operations tab.
      </p>
    );
  }

  return (
    <div className="space-y-2">
      <p className="text-text-muted text-xs">
        Pick a situation to inspect its diagnosis, plan, safety checks, and audit
        trail.
      </p>
      <ul className="divide-y divide-bg-tertiary border border-bg-tertiary rounded">
        {candidates.map((s) => (
          <li key={s.id}>
            <Link
              to={`/diagnostics/${s.id}`}
              className="block p-2 text-xs hover:bg-bg-secondary"
            >
              <div className="flex justify-between gap-2">
                <span className="font-mono text-text-muted">{s.id}</span>
                <span>{s.status}</span>
              </div>
              <div className="mt-1">
                {s.headlineAlarm}{" "}
                <span className="text-text-muted">on {s.primaryDevice}</span>
              </div>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}
