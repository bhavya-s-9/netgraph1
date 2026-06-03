// Status-set toggle + manual refresh. Filter set is documented in
// docs_netgraph/10-ui_component_contracts.md SituationFilters.

import type { SituationStatus } from "../../lib/types";

const ALL_STATUSES: SituationStatus[] = [
  "NEW",
  "ENRICHING",
  "PROMOTED",
  "AWAITING_APPROVAL",
  "APPROVED",
  "EXECUTING",
  "CLOSED",
  "ESCALATED",
];

interface Props {
  statuses: SituationStatus[];
  onChange: (next: SituationStatus[]) => void;
  onRefresh: () => void;
  loading: boolean;
  count: number;
}

export default function OperationsToolbar({
  statuses,
  onChange,
  onRefresh,
  loading,
  count,
}: Props) {
  function toggle(s: SituationStatus) {
    if (statuses.includes(s)) onChange(statuses.filter((x) => x !== s));
    else onChange([...statuses, s]);
  }

  return (
    <div className="flex flex-wrap items-center gap-2 py-2 border-b border-bg-tertiary mb-3">
      <span className="text-xs text-text-muted mr-1">Status:</span>
      {ALL_STATUSES.map((s) => {
        const active = statuses.length === 0 || statuses.includes(s);
        return (
          <button
            key={s}
            type="button"
            onClick={() => toggle(s)}
            className={`text-xs px-2 py-0.5 rounded-full border ${
              active
                ? "border-[var(--accent)] text-text-primary"
                : "border-bg-tertiary text-text-muted"
            }`}
          >
            {s}
          </button>
        );
      })}
      <div className="ml-auto flex items-center gap-2">
        <span className="text-xs text-text-muted">{count} shown</span>
        <button
          type="button"
          onClick={onRefresh}
          disabled={loading}
          className="text-xs rounded border border-bg-tertiary px-2 py-0.5 hover:border-[var(--accent)] disabled:opacity-50"
        >
          {loading ? "…" : "Refresh"}
        </button>
      </div>
    </div>
  );
}
