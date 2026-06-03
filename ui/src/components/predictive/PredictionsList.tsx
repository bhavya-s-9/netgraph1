// Alarm-prediction list. Backend `/agents/predictions` lands Iter 7.8;
// until then this renders a fixture so the surface is exercisable.
// Row click pushes the predicted device into chat scope (Iter 13 rule).

import { useChatScope } from "../../lib/chat_scope_store";
import type { AlarmPrediction } from "../../lib/types";

interface Props {
  predictions: AlarmPrediction[];
  onAcknowledge: (id: string) => void;
  source: "fixture" | "live";
}

function confidenceColour(c: number): string {
  if (c >= 0.85) return "var(--confidence-high)";
  if (c >= 0.6) return "var(--confidence-medium)";
  return "var(--confidence-low)";
}

export default function PredictionsList({
  predictions,
  onAcknowledge,
  source,
}: Props) {
  const scopeAdd = useChatScope((s) => s.add);
  return (
    <section>
      <div className="flex items-baseline gap-2 mb-2">
        <h2 className="text-sm font-semibold">Alarm predictions</h2>
        <span className="text-xs text-text-muted">
          {predictions.length} candidate{predictions.length === 1 ? "" : "s"}
          {source === "fixture" &&
            " · fixture (waits Iter 7.8 `/agents/predictions`)"}
        </span>
      </div>
      <ul className="space-y-2">
        {predictions.map((p) => (
          <li
            key={p.id}
            role="button"
            tabIndex={0}
            onClick={() =>
              scopeAdd({ kind: "device", id: p.device, source: "predictive" })
            }
            onKeyDown={(e) => {
              if (e.key === "Enter" || e.key === " ") {
                scopeAdd({
                  kind: "device",
                  id: p.device,
                  source: "predictive",
                });
              }
            }}
            className={`border border-bg-tertiary rounded p-3 text-xs cursor-pointer hover:bg-bg-secondary ${
              p.acknowledged ? "opacity-50" : ""
            }`}
          >
            <div className="flex items-baseline justify-between gap-2">
              <div>
                <span className="font-mono">{p.device}</span>{" "}
                <span className="text-text-muted">·</span>{" "}
                <span>{p.predicted_alarm_type}</span>
              </div>
              <div className="flex items-center gap-3">
                <span style={{ color: confidenceColour(p.confidence) }}>
                  {(p.confidence * 100).toFixed(0)}% conf
                </span>
                <span className="text-text-muted">
                  ETA {p.eta_hours.toFixed(1)} h
                </span>
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    onAcknowledge(p.id);
                  }}
                  disabled={p.acknowledged}
                  className="border border-bg-tertiary rounded px-2 py-0.5 hover:bg-bg-tertiary disabled:opacity-50"
                >
                  {p.acknowledged ? "ack'd" : "Acknowledge"}
                </button>
              </div>
            </div>
            <div className="mt-1 text-text-muted">{p.rationale}</div>
            <div className="mt-1">
              Recommended:{" "}
              <span className="text-[var(--severity-medium)]">
                {p.recommended_preaction}
              </span>
            </div>
            <div className="mt-1 text-text-muted text-[0.7rem]">
              slope {p.slope_per_hour.toFixed(2)}/h · r² {p.r_squared.toFixed(2)}
            </div>
          </li>
        ))}
        {predictions.length === 0 && (
          <li className="text-xs text-text-muted">No predictions queued.</li>
        )}
      </ul>
    </section>
  );
}
