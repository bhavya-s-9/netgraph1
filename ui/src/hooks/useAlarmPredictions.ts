// Alarm-prediction loader. Backend `/agents/predictions` lands during
// Iter 7.8 — until then this hook returns a deterministic fixture so
// the panel renders. Mirrors the shape per
// docs_netgraph/10-ui_component_contracts.md § Predictive tab.

import { useState } from "react";

import type { AlarmPrediction } from "../lib/types";

const FIXTURE: AlarmPrediction[] = [
  {
    id: "pred_001",
    device: "PE-FRA-03",
    metric: "interface_errors",
    predicted_alarm_type: "interface_crc_errors_rising",
    eta_hours: 6.5,
    confidence: 0.84,
    recommended_preaction: "Schedule transceiver swap before next peak window",
    rationale:
      "CRC error slope on HundredGigE 0/1/0/3 matches the 90th-percentile pre-failure signature observed on 3 prior cases at this site.",
    slope_per_hour: 1.7,
    r_squared: 0.91,
    acknowledged: false,
  },
  {
    id: "pred_002",
    device: "AGG-PAR-12",
    metric: "cpu_pct",
    predicted_alarm_type: "control_plane_cpu_high",
    eta_hours: 14.2,
    confidence: 0.71,
    recommended_preaction: "Investigate BGP churn from peer 198.51.100.12",
    rationale:
      "Control-plane CPU slope of 0.6%/h trending toward the 85% threshold; correlation with BGP UPDATE rate elevated.",
    slope_per_hour: 0.6,
    r_squared: 0.82,
    acknowledged: false,
  },
  {
    id: "pred_003",
    device: "P-MUC-02",
    metric: "queue_drops",
    predicted_alarm_type: "egress_queue_drops_rising",
    eta_hours: 3.1,
    confidence: 0.66,
    recommended_preaction: "Pre-stage traffic shift to FRA→MUC via SR policy",
    rationale:
      "Egress queue drops climbing on 100G backbone link; baseline reconverge usually clears within 90 s once load shifts.",
    slope_per_hour: 3.4,
    r_squared: 0.74,
    acknowledged: false,
  },
];

export function useAlarmPredictions() {
  const [items, setItems] = useState<AlarmPrediction[]>(FIXTURE);

  function acknowledge(id: string) {
    setItems((prev) =>
      prev.map((p) => (p.id === id ? { ...p, acknowledged: true } : p)),
    );
  }

  return { items, acknowledge, source: "fixture" as const };
}
