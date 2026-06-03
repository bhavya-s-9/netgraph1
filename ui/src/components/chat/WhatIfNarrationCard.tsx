// E12 — what-if narration renderer. Sits inside the chat bubble when
// the assistant payload carries `whatif`. Shows the ImpactReport
// summary first, then the per-section narration. Markdown surfaces in
// the wrapping MarkdownBubble; this card is the structured-data half.

import MarkdownResponse from "../shared/MarkdownResponse";
import type { ImpactReport } from "../../lib/types";

interface NarrationSection {
  heading: string;
  body_md: string;
}

interface Props {
  report: ImpactReport;
  narration?: NarrationSection[];
}

export default function WhatIfNarrationCard({ report, narration }: Props) {
  const summary = report.summary ?? {};
  return (
    <div
      className="mt-2 border border-bg-tertiary rounded p-2 bg-bg-primary"
      data-testid="whatif-narration"
    >
      <div className="text-xs uppercase tracking-wide text-text-muted mb-1">
        What-If impact
      </div>
      <dl className="grid grid-cols-2 gap-x-3 gap-y-1 text-xs">
        <dt className="text-text-muted">Broken paths</dt>
        <dd className="font-mono">{report.broken_paths.length}</dd>
        <dt className="text-text-muted">Rerouted paths</dt>
        <dd className="font-mono">{report.rerouted_paths.length}</dd>
        <dt className="text-text-muted">Capacity warnings</dt>
        <dd className="font-mono">{report.capacity_warnings.length}</dd>
        <dt className="text-text-muted">Affected devices</dt>
        <dd className="font-mono">{report.affected_devices.length}</dd>
        {Object.entries(summary).map(([k, v]) => (
          <DlEntry key={k} label={k} value={v} />
        ))}
      </dl>
      {narration && narration.length > 0 && (
        <div className="mt-2 flex flex-col gap-2">
          {narration.map((s) => (
            <details key={s.heading} className="border-t border-bg-tertiary pt-1">
              <summary className="text-xs font-semibold cursor-pointer">
                {s.heading}
              </summary>
              <div className="mt-1">
                <MarkdownResponse content={s.body_md} />
              </div>
            </details>
          ))}
        </div>
      )}
    </div>
  );
}

function DlEntry({ label, value }: { label: string; value: unknown }) {
  const display = typeof value === "object" ? JSON.stringify(value) : String(value);
  return (
    <>
      <dt className="text-text-muted">{label}</dt>
      <dd className="font-mono break-all">{display}</dd>
    </>
  );
}
