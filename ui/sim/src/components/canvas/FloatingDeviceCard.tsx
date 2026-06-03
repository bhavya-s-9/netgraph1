// Glassmorphic floating card that follows the cursor on device hover.
// Inspired by NetoAI ViNG's element-detail popover — the right read for an
// NOC operator who wants "what is this thing?" without losing the map view.
// Shows vendor, role, site, oper/admin status, fault count, and blast radius
// once the parent has resolved /bss/services/affected-by/{device}.

import type { ActiveFault } from "../../lib/api";
import type { CanvasDevice } from "./types";

interface Props {
  device: CanvasDevice;
  vendor: string;
  os?: string;
  role: string;
  site: string;
  faults: ActiveFault[];
  blastRadius?: {
    services: number;
    customers: number;
    devicesAffected: number;
  };
  anchor: { x: number; y: number };
}

export default function FloatingDeviceCard({
  device,
  vendor,
  os,
  role,
  site,
  faults,
  blastRadius,
  anchor,
}: Props) {
  // Anchor offset — sit to the right + slightly below the cursor so the
  // arrow tip points at the node. CSS min() clamps to viewport bounds on
  // resize without needing a ResizeObserver.
  const PADDING = 12;
  const WIDTH = 280;

  return (
    <div
      className="sim-glass rounded-xl shadow-2xl pointer-events-none fixed z-40 px-4 py-3"
      style={{
        left: `min(${anchor.x + 18}px, calc(100vw - ${WIDTH + PADDING}px))`,
        top: `min(${anchor.y + 12}px, calc(100vh - 260px))`,
        width: WIDTH,
      }}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="font-mono text-sm font-semibold" style={{ color: "var(--text-primary)" }}>
          {device.hostname}
        </div>
        <span
          className="sim-chip text-[10px] uppercase tracking-wider"
          style={{ borderColor: "var(--accent-sim)", color: "var(--accent-sim)" }}
        >
          {role}
        </span>
      </div>
      <div className="text-xs mt-0.5" style={{ color: "var(--text-muted)" }}>
        {vendor}{os ? ` · ${os}` : ""} · {site}
      </div>

      <div className="mt-3 grid grid-cols-2 gap-y-1 text-xs">
        <span style={{ color: "var(--text-muted)" }}>oper</span>
        <span style={{ color: device.oper_status === "UP" ? "var(--fault-cleared)" : "var(--severity-critical)" }}>
          {device.oper_status}
        </span>
        <span style={{ color: "var(--text-muted)" }}>active faults</span>
        <span style={{ color: faults.length > 0 ? "var(--severity-critical)" : "var(--text-primary)" }}>
          {faults.length}
        </span>
      </div>

      {blastRadius ? (
        <div
          className="mt-3 pt-3 border-t text-xs"
          style={{ borderColor: "var(--border-subtle)" }}
        >
          <div
            className="text-[10px] uppercase tracking-wider mb-1"
            style={{ color: "var(--accent-sim)" }}
          >
            Blast radius
          </div>
          <div className="grid grid-cols-2 gap-y-1">
            <span style={{ color: "var(--text-muted)" }}>services</span>
            <span>{blastRadius.services}</span>
            <span style={{ color: "var(--text-muted)" }}>customers</span>
            <span>{blastRadius.customers}</span>
            <span style={{ color: "var(--text-muted)" }}>devices on path</span>
            <span>{blastRadius.devicesAffected}</span>
          </div>
        </div>
      ) : (
        <div
          className="mt-3 pt-3 border-t text-[10px]"
          style={{ borderColor: "var(--border-subtle)", color: "var(--text-faint)" }}
        >
          Computing blast radius…
        </div>
      )}

      {faults.length > 0 ? (
        <div
          className="mt-3 pt-3 border-t text-xs"
          style={{ borderColor: "var(--border-subtle)" }}
        >
          <div
            className="text-[10px] uppercase tracking-wider mb-1"
            style={{ color: "var(--severity-critical)" }}
          >
            Faults on this device
          </div>
          <ul className="space-y-0.5">
            {faults.slice(0, 3).map((f) => (
              <li key={f.fault_id} className="font-mono text-[11px]">
                {f.fault_id}
                {f.primary_interface ? <span style={{ color: "var(--text-muted)" }}> @ {f.primary_interface}</span> : null}
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      <div
        className="mt-3 pt-2 border-t text-[10px] italic"
        style={{ borderColor: "var(--border-subtle)", color: "var(--text-faint)" }}
      >
        right-click to inject · click for full panel
      </div>
    </div>
  );
}
