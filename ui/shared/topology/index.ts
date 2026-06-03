// Public surface of the shared topology canvas. Iter 8.3 (2026-06-01).

export { default as TopologyCanvas } from "./TopologyCanvas";
export type {
  CanvasDevice,
  CanvasLink,
  CanvasSite,
  // FaultBadge / SimFaultBadge re-exported for the sim console — the
  // operator console MUST import OperatorFaultBadge instead.
  FaultBadge,
  OperatorFaultBadge,
  Severity,
  SimFaultBadge,
} from "./types";
