// Floating right-click context menu for the topology canvas. Per
// docs_netgraph/08-design_plan.md § Sim Topology tab.
// Round-4 polish: glassmorphic, severity-coloured per-entry dot,
// applicability filtering by role + vendor.

import { useEffect, useMemo, useRef } from "react";
import { Zap } from "lucide-react";

import type { FaultCatalogueEntry } from "../../lib/api";
import type { ContextMenuTarget } from "./types";

interface Props {
  target: ContextMenuTarget;
  catalogue: FaultCatalogueEntry[];
  deviceVendor?: string;
  deviceRole?: string;
  onChoose: (entry: FaultCatalogueEntry) => void;
  onClose: () => void;
}

function severityColour(severity: string): string {
  switch (severity) {
    case "critical": return "var(--severity-critical)";
    case "high": return "var(--severity-high)";
    case "medium": return "var(--severity-medium)";
    case "low": return "var(--severity-low)";
    default: return "var(--accent-sim)";
  }
}

export default function ContextMenu({
  target,
  catalogue,
  deviceVendor,
  deviceRole,
  onChoose,
  onClose,
}: Props) {
  const ref = useRef<HTMLDivElement>(null);

  const applicable = useMemo(() => {
    return catalogue.filter((c) => {
      const roleOk =
        !deviceRole ||
        c.applicable_roles.includes(deviceRole) ||
        c.applicable_roles.includes("any");
      const vendorOk =
        !deviceVendor ||
        c.applicable_vendors.includes(deviceVendor) ||
        c.applicable_vendors.includes("any");
      return roleOk && vendorOk;
    });
  }, [catalogue, deviceVendor, deviceRole]);

  useEffect(() => {
    function handleClickAway(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) onClose();
    }
    function handleKey(e: KeyboardEvent) {
      if (e.key === "Escape") onClose();
    }
    window.addEventListener("mousedown", handleClickAway);
    window.addEventListener("keydown", handleKey);
    return () => {
      window.removeEventListener("mousedown", handleClickAway);
      window.removeEventListener("keydown", handleKey);
    };
  }, [onClose]);

  const PADDING = 8;
  const WIDTH = 320;

  return (
    <div
      ref={ref}
      role="menu"
      className="sim-glass rounded-xl shadow-2xl fixed z-50 overflow-hidden flex flex-col"
      style={{
        left: `min(${target.screenX}px, calc(100vw - ${WIDTH + PADDING}px))`,
        top: `min(${target.screenY}px, calc(100vh - 320px))`,
        width: WIDTH,
        maxHeight: "60vh",
      }}
    >
      <div
        className="px-3 py-2 flex items-center gap-2"
        style={{ background: "var(--accent-sim-soft)" }}
      >
        <Zap size={14} style={{ color: "var(--accent-sim)" }} />
        <div className="flex-1 min-w-0">
          <div
            className="text-[10px] uppercase tracking-wider"
            style={{ color: "var(--accent-sim)" }}
          >
            Inject fault on
          </div>
          <div className="text-sm font-mono truncate" style={{ color: "var(--text-primary)" }}>
            {target.kind === "device" ? target.device?.hostname : target.id}
          </div>
        </div>
      </div>

      {applicable.length === 0 ? (
        <div className="px-3 py-3 text-sm" style={{ color: "var(--text-muted)" }}>
          No applicable faults for this {target.kind}.
        </div>
      ) : (
        <ul className="overflow-auto py-1">
          {applicable.map((c) => (
            <li key={c.fault_id}>
              <button
                type="button"
                onClick={() => onChoose(c)}
                className="w-full text-left px-3 py-1.5 text-sm flex items-center gap-2 hover:bg-white/5 transition"
                style={{ color: "var(--text-primary)" }}
              >
                <span
                  className="w-2 h-2 rounded-full shrink-0"
                  style={{ background: severityColour(c.severity) }}
                />
                <span className="font-mono truncate flex-1">{c.fault_id}</span>
                <span className="text-[10px]" style={{ color: "var(--text-muted)" }}>
                  {c.severity}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
