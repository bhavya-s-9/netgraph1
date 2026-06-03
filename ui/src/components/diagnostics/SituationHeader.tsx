import type { Situation } from "../../lib/types";

interface Props {
  situation: Situation;
}

const SEVERITY_VAR: Record<string, string> = {
  critical: "var(--severity-critical)",
  high: "var(--severity-high)",
  medium: "var(--severity-medium)",
  low: "var(--severity-low)",
};

const CONFIDENCE_VAR: Record<string, string> = {
  HIGH: "var(--confidence-high)",
  MEDIUM: "var(--confidence-medium)",
  LOW: "var(--confidence-low)",
};

export default function SituationHeader({ situation }: Props) {
  return (
    <header className="border border-bg-tertiary rounded p-3 flex items-start gap-4">
      <span
        className="w-3 h-3 rounded-full mt-1.5 shrink-0"
        style={{ backgroundColor: SEVERITY_VAR[situation.severity] }}
        aria-label={`severity ${situation.severity}`}
      />
      <div className="flex-1">
        <div className="flex items-baseline gap-2 flex-wrap">
          <code className="text-text-muted text-xs">{situation.id}</code>
          <span className="text-sm font-semibold">{situation.headlineAlarm}</span>
          <span className="text-xs text-text-muted">
            on {situation.primaryDevice}
            {situation.primaryInterface && ` · ${situation.primaryInterface}`}
          </span>
        </div>
        <div className="mt-2 flex items-center gap-2 text-xs flex-wrap">
          <span className="border border-bg-tertiary rounded px-2 py-0.5">
            {situation.status}
          </span>
          {situation.confidence && (
            <span
              className="border rounded px-2 py-0.5"
              style={{
                borderColor: CONFIDENCE_VAR[situation.confidence],
                color: CONFIDENCE_VAR[situation.confidence],
              }}
            >
              confidence {situation.confidence}
            </span>
          )}
          {situation.verdict && (
            <span className="border border-bg-tertiary rounded px-2 py-0.5">
              verdict {situation.verdict}
            </span>
          )}
          <span className="text-text-muted">
            {situation.alarmCount} alarm{situation.alarmCount === 1 ? "" : "s"}
          </span>
          {situation.affectedLayer && (
            <span className="text-text-muted">layer {situation.affectedLayer}</span>
          )}
        </div>
      </div>
    </header>
  );
}
