// Predictive tab. Wires LIVE Iter 4 `/forecast/capacity` for capacity
// forecasts; alarm predictions stay on a fixture until Iter 7.8 ships
// `/agents/predictions`.

import { useState } from "react";

import { useAlarmPredictions } from "../../hooks/useAlarmPredictions";
import { useCapacityForecasts } from "../../hooks/useCapacityForecasts";
import ForecastPanel from "./ForecastPanel";
import PredictionsList from "./PredictionsList";

export default function PredictivePage() {
  const [metric, setMetric] = useState("cpu_pct");
  const [threshold, setThreshold] = useState(85);
  const { forecasts, loading, error } = useCapacityForecasts({
    metric,
    threshold,
    top: 20,
  });
  const { items, acknowledge, source } = useAlarmPredictions();

  return (
    <div className="space-y-4 max-w-5xl">
      <h1 className="text-2xl font-semibold">Predictive</h1>
      <p className="text-text-muted text-xs">
        Slope-based capacity forecasts come from Iter 4 historian; alarm
        predictions surface once Iter 7.8 wires `/agents/predictions`.
      </p>
      <ForecastPanel
        forecasts={forecasts}
        loading={loading}
        error={error}
        metric={metric}
        threshold={threshold}
        onMetricChange={setMetric}
        onThresholdChange={setThreshold}
      />
      <PredictionsList
        predictions={items}
        onAcknowledge={acknowledge}
        source={source}
      />
    </div>
  );
}
