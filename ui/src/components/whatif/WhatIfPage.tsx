// What-If tab. Stages mutations + POSTs to LIVE `/twin/what-if`. The
// returned ImpactReport renders inline; LLM narration is a fixture
// until Iter 11 C10 + Iter 12 wire the narration call.

import { useState } from "react";

import { twinAPI } from "../../lib/api";
import type {
  ImpactReport as ImpactReportT,
  MutationRequest,
} from "../../lib/types";
import ImpactReport from "./ImpactReport";
import MutationBuilder from "./MutationBuilder";

export default function WhatIfPage() {
  const [submitting, setSubmitting] = useState(false);
  const [report, setReport] = useState<ImpactReportT | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function evaluate(mutations: MutationRequest[]) {
    setSubmitting(true);
    setError(null);
    try {
      const r = await twinAPI.whatIf(mutations);
      setReport(r);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="space-y-4 max-w-5xl">
      <h1 className="text-2xl font-semibold">What-If</h1>
      <p className="text-text-muted text-xs">
        Stage mutations and POST against the live Iter 4 engine. The engine
        applies them to an in-memory copy of the topology and never writes
        Neo4j. Narration is a fixture until Iter 11/12.
      </p>
      <MutationBuilder onSubmit={evaluate} submitting={submitting} />
      {error && (
        <div className="border border-[var(--severity-critical)] text-[var(--severity-critical)] rounded p-2 text-xs">
          {error}
        </div>
      )}
      {report && <ImpactReport report={report} />}
    </div>
  );
}
