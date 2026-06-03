// Diagnostics tab. Iter 6 backend ships the data (Troubleshooting +
// Planning agents emit diagnosis + plan; HITL /approval/grant + /deny
// are LIVE). Read endpoints for diagnosis / plan / safety / audit-by-
// situation land Iter 7 — until then this page sources from the
// useDiagnosis fixture; only the Approve/Deny action goes against
// live backend.
//
// Chat-scope auto-population (Iter 13 rule): "Diagnostics → drill-down
// situation + evidence-chain devices". When a situation is loaded we
// push the situation + its primary device + every device referenced
// in the evidence chain into chat_scope_store.

import { useEffect, useMemo, useRef } from "react";
import { useParams } from "react-router-dom";

import { useDiagnosis } from "../../hooks/useDiagnosis";
import { useSituations } from "../../hooks/useSituations";
import { useChatScope } from "../../lib/chat_scope_store";
import ApprovalActionBar from "./ApprovalActionBar";
import AuditTrailPanel from "./AuditTrailPanel";
import DiagnosisPanel from "./DiagnosisPanel";
import EvidenceChainPanel from "./EvidenceChainPanel";
import MarkdownResponsePanel from "./MarkdownResponsePanel";
import PlanPanel from "./PlanPanel";
import SafetyChecksPanel from "./SafetyChecksPanel";
import SituationHeader from "./SituationHeader";
import SituationPicker from "./SituationPicker";
import WikiRelatedPanel from "./WikiRelatedPanel";

// Operator id — comes from VITE_OPERATOR_ID env var when set (CI/staging),
// falls back to a clearly synthetic value until Iter 8 login route lands.
const OPERATOR_ID =
  (import.meta.env.VITE_OPERATOR_ID as string | undefined) ?? "operator-dev-stub";

// Match hostname-shaped strings: start with a letter, 3–63 alphanum/hyphen
// chars, no UUID pattern (8-4-4-4-12 hex) and no pure-hex session IDs.
const HOST_RE = /^[a-z][a-z0-9-]{2,62}$/i;
const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const HEX_RE = /^[0-9a-f]+$/i;

function evidenceDevices(
  evidence_chain: ReturnType<typeof useDiagnosis>["evidence_chain"],
): string[] {
  const out = new Set<string>();
  for (const step of evidence_chain) {
    for (const v of Object.values(step.details)) {
      if (
        typeof v === "string" &&
        HOST_RE.test(v) &&
        !UUID_RE.test(v) &&
        !HEX_RE.test(v)
      ) {
        out.add(v);
      }
    }
  }
  return Array.from(out);
}

export default function DiagnosticsPage() {
  const { id: routeId } = useParams<{ id: string }>();
  const { situations, loading: sitsLoading, refresh: refreshSituations } = useSituations({ limit: 200 });
  const situation = useMemo(
    () => situations.find((s) => s.id === routeId) ?? null,
    [routeId, situations],
  );
  const state = useDiagnosis(situation);
  const scopeAdd = useChatScope((s) => s.add);
  const scopeRemove = useChatScope((s) => s.remove);
  const addedScopeRef = useRef<Array<{ kind: "situation" | "device"; id: string }>>([]);

  useEffect(() => {
    if (!state.situation || !state.diagnosis) return;
    const toAdd: Array<{ kind: "situation" | "device"; id: string }> = [
      { kind: "situation", id: state.situation.id },
      { kind: "device", id: state.diagnosis.primary_device },
      ...evidenceDevices(state.evidence_chain).map((d) => ({ kind: "device" as const, id: d })),
    ];
    for (const item of toAdd) scopeAdd({ ...item, source: "diagnostics" });
    addedScopeRef.current = toAdd;
    return () => {
      for (const item of addedScopeRef.current) scopeRemove(item.kind, item.id);
      addedScopeRef.current = [];
    };
  }, [state.diagnosis, state.evidence_chain, state.situation, scopeAdd, scopeRemove]);

  if (!routeId) {
    return (
      <div>
        <h1 className="text-2xl font-semibold mb-2">Diagnostics</h1>
        <SituationPicker situations={situations} />
      </div>
    );
  }

  if (sitsLoading && !situation) {
    return (
      <div>
        <h1 className="text-2xl font-semibold mb-2">Diagnostics</h1>
        <p className="text-text-muted text-sm">Loading situation {routeId}…</p>
      </div>
    );
  }

  if (!situation) {
    return (
      <div>
        <h1 className="text-2xl font-semibold mb-2">Diagnostics</h1>
        <p className="text-[var(--severity-critical)] text-sm">
          Situation <code>{routeId}</code> not found in the live stream.
        </p>
        <SituationPicker situations={situations} />
      </div>
    );
  }

  const { diagnosis, evidence_chain, plan, safety, audit_events, source } = state;

  return (
    <div className="space-y-4 max-w-5xl">
      <div className="flex items-baseline justify-between">
        <h1 className="text-2xl font-semibold">Diagnostics</h1>
        {source === "fixture" && (
          <span className="text-xs text-text-muted">
            data: fixture (waits Iter 7 `/agents/situations/{`{id}`}/diagnosis`)
          </span>
        )}
      </div>
      <SituationHeader situation={situation} />
      {situation.status === "AWAITING_APPROVAL" && plan && (
        <ApprovalActionBar
          plan={plan}
          situation={situation}
          operator={OPERATOR_ID}
          onDecision={() => {
            // Immediate refetch so banner + table repaint without waiting
            // for the next 5s poll cycle.
            refreshSituations();
          }}
        />
      )}
      {diagnosis && <DiagnosisPanel diagnosis={diagnosis} />}
      {plan && <PlanPanel plan={plan} />}
      {safety && <SafetyChecksPanel safety={safety} />}
      <EvidenceChainPanel steps={evidence_chain} />
      {diagnosis?.markdown_response && (
        <MarkdownResponsePanel content={diagnosis.markdown_response} />
      )}
      <WikiRelatedPanel situation={situation} />
      <AuditTrailPanel events={audit_events} />
    </div>
  );
}
