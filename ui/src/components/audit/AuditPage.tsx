// Audit tab. Iter 6 lands the audit-chain writer + verifier engine;
// the read endpoints (`GET /agents/audit/events`,
// `POST /agents/audit/verify`) land Iter 7. useAudit() tries live
// and falls back to a fixture, so this surface is exercisable today.
//
// Chat-scope auto-population (Iter 13 rule): row click pushes the
// audit row's situation id + agent (as a `device` chip stand-in) into
// chat_scope_store so the chat pane is scoped to the row in question.

import { useMemo, useState } from "react";

import { useAudit } from "../../hooks/useAudit";
import { useChatScope } from "../../lib/chat_scope_store";
import type { AuditEvent } from "../../lib/types";
import AuditEventPanel from "./AuditEventPanel";
import AuditFilters from "./AuditFilters";
import AuditTable from "./AuditTable";
import VerifyChainButton from "./VerifyChainButton";

interface FilterState {
  eventTypePrefix: string;
  situationId: string;
}

export default function AuditPage() {
  const { events, loading, source, error, verification, verifying, verify } =
    useAudit();
  const [filters, setFilters] = useState<FilterState>({
    eventTypePrefix: "",
    situationId: "",
  });
  const [selected, setSelected] = useState<AuditEvent | null>(null);
  const scopeAdd = useChatScope((s) => s.add);

  const filtered = useMemo(() => {
    return events.filter((e) => {
      if (
        filters.eventTypePrefix &&
        !e.event_type.toLowerCase().startsWith(filters.eventTypePrefix.toLowerCase())
      ) {
        return false;
      }
      if (filters.situationId && e.situation_id !== filters.situationId) {
        return false;
      }
      return true;
    });
  }, [events, filters]);

  function handleSelect(e: AuditEvent) {
    setSelected(e);
    if (e.situation_id) {
      scopeAdd({ kind: "situation", id: e.situation_id, source: "audit" });
    }
  }

  return (
    <div className="space-y-3">
      <div className="flex items-baseline justify-between">
        <div>
          <h1 className="text-2xl font-semibold">Audit</h1>
          <p className="text-text-muted text-xs">
            {loading
              ? "Loading audit chain…"
              : `${events.length} event${events.length === 1 ? "" : "s"}`}
            {source === "fixture" &&
              " · fixture (waits Iter 7 `/agents/audit/events`)"}
            {filtered.length !== events.length &&
              ` · ${filtered.length} after filter`}
          </p>
        </div>
        <VerifyChainButton
          onClick={verify}
          verifying={verifying}
          result={verification}
        />
      </div>
      {error && source === "fixture" && (
        <div className="text-xs text-text-muted border border-bg-tertiary rounded p-2">
          Live audit endpoint unreachable ({error.message}). Showing fixture.
        </div>
      )}
      <AuditFilters
        eventTypePrefix={filters.eventTypePrefix}
        situationId={filters.situationId}
        onChange={(next) => setFilters((f) => ({ ...f, ...next }))}
      />
      <div className="grid grid-cols-[1fr_22rem] gap-3">
        <AuditTable
          events={filtered}
          selectedSeq={selected?.seq ?? null}
          onSelect={handleSelect}
        />
        {selected ? (
          <AuditEventPanel event={selected} onClose={() => setSelected(null)} />
        ) : (
          <aside className="border border-bg-tertiary rounded p-3 text-xs text-text-muted">
            Click a row to inspect prev_hash / this_hash + the full payload.
          </aside>
        )}
      </div>
    </div>
  );
}
