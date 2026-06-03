// Top-level Operations view. Pulls /situations, lets operator filter +
// click → push situation (+ primary device) into chat scope per Iter 13
// auto-population rule: "Operations → clicked Situation (carries device
// + customer + site)" (docs_netgraph/00-iteration_status.md).

import { useState } from "react";

import { useSituations } from "../../hooks/useSituations";
import { useChatScope } from "../../lib/chat_scope_store";
import type { Situation, SituationStatus } from "../../lib/types";
import OperationsToolbar from "./OperationsToolbar";
import SituationsTable from "./SituationsTable";

export default function OperationsPage() {
  const [statuses, setStatuses] = useState<SituationStatus[]>([]);
  const [selectedId, setSelectedId] = useState<string | undefined>(undefined);
  const { situations, loading, error, refresh } = useSituations({
    statuses: statuses.length > 0 ? statuses : undefined,
    limit: 200,
  });
  const scopeAdd = useChatScope((s) => s.add);

  function handleSelect(s: Situation) {
    setSelectedId(s.id);
    scopeAdd({
      kind: "situation",
      id: s.id,
      label: s.headlineAlarm.slice(0, 40),
      source: "operations",
    });
    if (s.primaryDevice) {
      scopeAdd({
        kind: "device",
        id: s.primaryDevice,
        source: "operations",
      });
    }
  }

  return (
    <div>
      <h1 className="text-2xl font-semibold mb-2">Operations</h1>
      <p className="text-text-muted text-sm mb-2">
        Live situations feed. Click a row to scope the chat pane.
      </p>
      <OperationsToolbar
        statuses={statuses}
        onChange={setStatuses}
        onRefresh={refresh}
        loading={loading}
        count={situations.length}
      />
      {error && (
        <div className="border border-[var(--severity-critical)] text-[var(--severity-critical)] rounded p-2 text-xs mb-2">
          Ingest unreachable: {error.message}. Backend at{" "}
          <code>http://127.0.0.1:8002</code>.
        </div>
      )}
      <SituationsTable
        situations={situations}
        selectedId={selectedId}
        onSelect={handleSelect}
      />
    </div>
  );
}
