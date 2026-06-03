// Sortable table over Situation rows. Default sort: severity desc, age asc.

import { useMemo } from "react";

import type { Severity, Situation } from "../../lib/types";
import SituationRow from "./SituationRow";

const SEV_RANK: Record<Severity, number> = {
  critical: 0,
  high: 1,
  medium: 2,
  low: 3,
};

interface Props {
  situations: Situation[];
  selectedId?: string;
  onSelect: (s: Situation) => void;
}

export default function SituationsTable({ situations, selectedId, onSelect }: Props) {
  const sorted = useMemo(() => {
    return [...situations].sort((a, b) => {
      const sevDiff = SEV_RANK[a.severity] - SEV_RANK[b.severity];
      if (sevDiff !== 0) return sevDiff;
      return new Date(b.detectedAt).getTime() - new Date(a.detectedAt).getTime();
    });
  }, [situations]);

  if (sorted.length === 0) {
    return (
      <div className="text-text-muted text-sm py-8 text-center">
        No situations match the current filter.
      </div>
    );
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse text-left">
        <thead>
          <tr className="text-xs uppercase text-text-muted border-b border-bg-tertiary">
            <th className="px-2 py-2"></th>
            <th className="px-2 py-2">Status</th>
            <th className="px-2 py-2">Age</th>
            <th className="px-2 py-2">Headline</th>
            <th className="px-2 py-2">Device</th>
            <th className="px-2 py-2">Interface</th>
            <th className="px-2 py-2 text-right">Alarms</th>
            <th className="px-2 py-2">Conf.</th>
          </tr>
        </thead>
        <tbody>
          {sorted.map((s) => (
            <SituationRow
              key={s.id}
              situation={s}
              onClick={() => onSelect(s)}
              selected={s.id === selectedId}
            />
          ))}
        </tbody>
      </table>
    </div>
  );
}
