// Sim canvas types. Re-exported from `ui/shared/topology/types.ts` so
// both canvases stay in sync — prevents the type-level drift that the
// Iter 8.3 audit flagged. The sim canvas implementation keeps its own
// file (different stylesheet + onContextMenu wiring) until the shared
// canvas's styling API is generalised.
export type {
  CanvasDevice,
  CanvasLink,
  CanvasSite,
  ContextMenuTarget,
  FaultBadge,
  OperatorFaultBadge,
  Severity,
  SimFaultBadge,
} from "../../../../shared/topology/types";
