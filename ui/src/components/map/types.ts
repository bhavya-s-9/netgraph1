// Iter 8.3 (2026-06-01) — promoted to the shared package at
// `ui/shared/topology/`. Local copy retired; new code should import
// from "../../../shared/topology" directly. Keep this file briefly
// as a re-export for backwards-compat with existing operator-side imports.

// Operator console must NOT import `FaultBadge` (it carries the
// internal `fault_id` — zero-cheat boundary). Use OperatorFaultBadge.
export type {
  CanvasDevice,
  CanvasLink,
  CanvasSite,
  OperatorFaultBadge,
  Severity,
} from "../../../shared/topology/types";
