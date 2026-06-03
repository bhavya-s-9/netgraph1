import type { Diagnosis } from "../../lib/types";

interface Props {
  diagnosis: Diagnosis;
}

export default function DiagnosisPanel({ diagnosis }: Props) {
  return (
    <section>
      <h2 className="text-sm font-semibold mb-2">Diagnosis</h2>
      <div className="border border-bg-tertiary rounded p-3 text-xs space-y-2">
        <dl className="grid grid-cols-[10rem_1fr] gap-y-1">
          <dt className="text-text-muted">Primary device</dt>
          <dd className="font-mono">{diagnosis.primary_device}</dd>
          <dt className="text-text-muted">Primary interface</dt>
          <dd className="font-mono">{diagnosis.primary_interface ?? "—"}</dd>
          <dt className="text-text-muted">Fault category</dt>
          <dd>{diagnosis.fault_category}</dd>
          <dt className="text-text-muted">Confidence</dt>
          <dd>{diagnosis.confidence}</dd>
        </dl>
        <p className="leading-relaxed">{diagnosis.root_cause_description}</p>
        <details>
          <summary className="text-text-muted cursor-pointer">
            Evidence ({diagnosis.evidence.length})
          </summary>
          <ul className="mt-1 space-y-1">
            {diagnosis.evidence.map((e, i) => (
              <li key={i} className="border-l-2 border-bg-tertiary pl-2">
                <span className="text-text-muted">[{e.source}]</span> {e.summary}
                {/* reference URI shown as text; no href until /diagnose/evidence/{ref} lands */}
                <code className="ml-2 text-text-muted text-[0.7rem]">
                  {e.reference}
                </code>
              </li>
            ))}
          </ul>
        </details>
        <details>
          <summary className="text-text-muted cursor-pointer">Rationale</summary>
          <p className="mt-1 leading-relaxed">{diagnosis.rationale}</p>
        </details>
      </div>
    </section>
  );
}
