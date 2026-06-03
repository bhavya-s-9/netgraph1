// Capacity forecasts surface. Wires LIVE Iter 4
// `GET /forecast/capacity?metric=&threshold=&top=` per
// src/twin/forecast.py CapacityForecast. Row click pushes the affected
// device into chat scope per Iter 13 rule.

import { useChatScope } from "../../lib/chat_scope_store";
import type { CapacityForecast } from "../../lib/types";

interface Props {
  forecasts: CapacityForecast[];
  loading: boolean;
  error: Error | null;
  metric: string;
  threshold: number;
  onMetricChange: (metric: string) => void;
  onThresholdChange: (threshold: number) => void;
}

const METRICS = ["cpu_pct", "mem_pct", "interface_utilization_pct"];

function fmtEta(hours: number | null): string {
  if (hours === null) return "—";
  if (hours < 24) return `${hours.toFixed(1)} h`;
  return `${(hours / 24).toFixed(1)} d`;
}

const ACTION_VAR: Record<string, string> = {
  no_action: "var(--text-muted)",
  monitor: "var(--severity-low)",
  investigate: "var(--severity-medium)",
  expand_capacity: "var(--severity-high)",
  reengineer: "var(--severity-critical)",
};

export default function ForecastPanel({
  forecasts,
  loading,
  error,
  metric,
  threshold,
  onMetricChange,
  onThresholdChange,
}: Props) {
  const scopeAdd = useChatScope((s) => s.add);
  const breaching = forecasts.filter((f) => f.will_breach);
  const safe = forecasts.filter((f) => !f.will_breach);

  return (
    <section>
      <div className="flex items-baseline gap-3 mb-2">
        <h2 className="text-sm font-semibold">Capacity forecasts</h2>
        <span className="text-xs text-text-muted">
          {loading
            ? "loading…"
            : `${breaching.length} breaching · ${safe.length} safe`}
        </span>
        <label className="text-xs ml-auto flex items-center gap-1">
          metric
          <select
            value={metric}
            onChange={(e) => onMetricChange(e.target.value)}
            className="bg-bg-secondary border border-bg-tertiary rounded px-2 py-1"
          >
            {METRICS.map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
          </select>
        </label>
        <label className="text-xs flex items-center gap-1">
          threshold
          <input
            type="number"
            min={0}
            max={100}
            value={threshold}
            onChange={(e) => onThresholdChange(Number(e.target.value))}
            className="bg-bg-secondary border border-bg-tertiary rounded px-2 py-1 w-16"
          />
        </label>
      </div>
      {error && (
        <div className="border border-[var(--severity-critical)] text-[var(--severity-critical)] rounded p-2 text-xs mb-2">
          {error.message}
        </div>
      )}
      <div className="border border-bg-tertiary rounded overflow-hidden">
        <div className="grid grid-cols-[1fr_5rem_5rem_5rem_5rem_8rem] gap-2 px-2 py-1 text-[0.7rem] uppercase tracking-wide text-text-muted bg-bg-secondary">
          <span>device</span>
          <span className="text-right">current</span>
          <span className="text-right">slope/h</span>
          <span className="text-right">r²</span>
          <span className="text-right">eta</span>
          <span>action</span>
        </div>
        <ul className="divide-y divide-bg-tertiary">
          {forecasts.map((f) => (
            <li
              key={`${f.device}_${f.metric}`}
              role="button"
              tabIndex={0}
              onClick={() =>
                scopeAdd({ kind: "device", id: f.device, source: "predictive" })
              }
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  scopeAdd({
                    kind: "device",
                    id: f.device,
                    source: "predictive",
                  });
                }
              }}
              className={`grid grid-cols-[1fr_5rem_5rem_5rem_5rem_8rem] gap-2 px-2 py-1 text-xs cursor-pointer hover:bg-bg-secondary ${
                f.will_breach ? "border-l-2 border-[var(--severity-high)]" : ""
              }`}
            >
              <span className="font-mono">{f.device}</span>
              <span className="text-right">{f.current_value.toFixed(1)}</span>
              <span className="text-right">
                {f.slope_per_hour.toFixed(2)}
              </span>
              <span className="text-right">{f.r_squared.toFixed(2)}</span>
              <span className="text-right">{fmtEta(f.eta_hours)}</span>
              <span style={{ color: ACTION_VAR[f.recommended_action] }}>
                {f.recommended_action}
              </span>
            </li>
          ))}
          {forecasts.length === 0 && !loading && (
            <li className="p-2 text-xs text-text-muted">
              No forecasts. Metric may have no historian samples yet.
            </li>
          )}
        </ul>
      </div>
    </section>
  );
}
