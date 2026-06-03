// Shared canvas types. Iter 8.3 (2026-06-01) extraction from
// `ui/src/components/map/types.ts`. Both the Operator Console + (later)
// the Sim Console re-export from here so the canvas contract stays in
// one place.

export type Severity = "critical" | "high" | "medium" | "low";

export interface CanvasDevice {
  hostname: string;
  site: string | null;
  vendor: string;
  role: string;
  oper_status: string;
}

export interface CanvasLink {
  device_a: string;
  device_b: string;
  link_type: string;
  bandwidth_gbps: number;
}

export interface CanvasSite {
  id: string;
  city: string;
  country: string;
  region: string;
  lat: number;
  lon: number;
}

// Operator-safe fault marker. Per the zero-cheat boundary (CLAUDE.md
// + ADR-0019), the operator console MUST NOT see internal fault IDs —
// only the visible severity + primary device/interface. The sim
// console (which holds fault truth) uses `SimFaultBadge` below.
export interface OperatorFaultBadge {
  primary_device: string;
  primary_interface: string | null;
  severity: Severity;
}

// Sim-only badge: extends the operator shape with the internal
// `fault_id` so the sim canvas can correlate clicks back to the
// `_ActiveFault` registry. Importable ONLY from `ui/sim/...` code.
export interface SimFaultBadge extends OperatorFaultBadge {
  fault_id: string;
}

// Back-compat alias for any sim code that still imports `FaultBadge`.
// Operator code should import `OperatorFaultBadge` instead.
export type FaultBadge = SimFaultBadge;

// Context menu target — used by sim canvas right-click to open inject menu.
export interface ContextMenuTarget {
  kind: "device" | "link";
  id: string;          // hostname or `${a}__${b}`
  device?: CanvasDevice;
  link?: CanvasLink;
  screenX: number;
  screenY: number;
}
