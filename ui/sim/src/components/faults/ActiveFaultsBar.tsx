// Sim-only header bar listing every active fault — what / where / when.
// Sourced from the internal-truth WebSocket via the zustand store so the
// bar updates in real time without polling. Operator console never renders
// this view; it is part of the sim-side ground-truth surface.
//
// Round-4 polish: glassmorphic chrome, severity-coloured chips, animated
// pulse dot, link to Topology when a fault chip is clicked.

import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Radio, Zap } from "lucide-react";

import { useActiveFaultsStore } from "../../lib/active_faults_store";
import { useFaultCatalogue } from "../../lib/hooks";

function ageSec(injectedAt: string, now: number): number {
  return Math.max(0, Math.floor((now - Date.parse(injectedAt)) / 1000));
}

function formatAge(s: number): string {
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  return `${m}m ${(s % 60).toString().padStart(2, "0")}s`;
}

function severityColour(severity: string): string {
  switch (severity) {
    case "critical":
      return "var(--severity-critical)";
    case "high":
      return "var(--severity-high)";
    case "medium":
      return "var(--severity-medium)";
    case "low":
      return "var(--severity-low)";
    default:
      return "var(--accent-sim)";
  }
}

export default function ActiveFaultsBar() {
  const faults = useActiveFaultsStore((s) => s.faults);
  const ready = useActiveFaultsStore((s) => s.ready);
  const catalogue = useFaultCatalogue();
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, []);

  const sevByFault = useMemo(() => {
    const m = new Map<string, string>();
    for (const c of catalogue.data?.faults ?? []) m.set(c.fault_id, c.severity);
    return m;
  }, [catalogue.data]);

  if (!ready) {
    return (
      <div
        className="sim-glass border-b px-4 py-1.5 flex items-center gap-2 text-xs"
        style={{ borderColor: "var(--border-subtle)" }}
      >
        <Radio size={12} style={{ color: "var(--text-muted)" }} />
        <span style={{ color: "var(--text-muted)" }}>
          connecting to internal-truth stream…
        </span>
      </div>
    );
  }

  return (
    <div
      className="sim-glass border-b px-4 py-1.5 flex items-center gap-2 overflow-x-auto"
      style={{ borderColor: "var(--border-subtle)" }}
    >
      <Radio
        size={12}
        className={faults.length > 0 ? "sim-pulse-dot" : ""}
        style={{ color: faults.length > 0 ? "var(--severity-critical)" : "var(--text-muted)" }}
      />
      <span
        className="text-xs uppercase tracking-wide shrink-0"
        style={{ color: "var(--text-muted)" }}
      >
        Active faults · <span style={{ color: "var(--text-primary)" }}>{faults.length}</span>
      </span>

      {faults.length === 0 ? (
        <span className="text-xs italic" style={{ color: "var(--text-faint)" }}>
          all clear
        </span>
      ) : (
        faults.map((f) => {
          const sev = sevByFault.get(f.fault_id) ?? "medium";
          const colour = severityColour(sev);
          return (
            <Link
              key={`${f.primary_device}-${f.fault_id}`}
              to="/topology"
              className="text-xs font-mono px-2 py-0.5 rounded-full shrink-0 flex items-center gap-1.5 hover:scale-105 transition-transform"
              style={{
                background: "var(--bg-tertiary)",
                color: "var(--text-primary)",
                border: `1px solid ${colour}`,
                boxShadow: `0 0 0 1px ${colour}33`,
              }}
              title={`Click to open Topology · ${f.fault_id} on ${f.primary_device}${f.primary_interface ? " @ " + f.primary_interface : ""} · injected at ${f.injected_at}`}
            >
              <Zap size={10} style={{ color: colour }} />
              <span style={{ color: colour }}>{f.fault_id}</span>
              <span style={{ color: "var(--text-muted)" }}>·</span>
              <span>{f.primary_device}</span>
              {f.primary_interface ? (
                <span style={{ color: "var(--text-muted)" }}>· {f.primary_interface}</span>
              ) : null}
              <span style={{ color: "var(--text-faint)" }}>· {formatAge(ageSec(f.injected_at, now))}</span>
            </Link>
          );
        })
      )}
    </div>
  );
}
