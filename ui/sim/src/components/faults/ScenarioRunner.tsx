// Client-side scenario chain runner. Per docs_netgraph/08-design_plan.md
// § Sim Topology tab + § Sim Console: "Bulk Scenario button — chains
// multiple injections with offsets (e.g. fiber cut at t=0, BGP flap at
// t=30s)". The backend doesn't expose a multi-step scenario endpoint
// today, so the runner schedules per-step injects via setTimeout and the
// existing /sim/faults/inject route.

import { useState } from "react";

import { injectFault } from "../../lib/api";

export interface ScenarioStep {
  offset_seconds: number;
  fault_id: string;
  target_hostname: string;
  target_interface?: string;
  label?: string;
}

export interface SavedScenario {
  id: string;
  name: string;
  steps: ScenarioStep[];
}

// Hardcoded demo scenarios — match the cascade examples in
// docs_netgraph/02-fault_catalogue_seed.md. A real catalogue picker can
// load these from /sim/scenarios when the backend ships that endpoint.
export const DEMO_SCENARIOS: SavedScenario[] = [
  {
    id: "fiber_cut_then_bgp_flap",
    name: "Fiber cut → BGP flap (tier-1 cascade)",
    steps: [
      { offset_seconds: 0, fault_id: "fiber_cut", target_hostname: "FRA-P-01", label: "Fiber cut FRA-P-01" },
      { offset_seconds: 30, fault_id: "bgp_session_down", target_hostname: "FRA-B-01", label: "BGP flap FRA-B-01" },
    ],
  },
];

interface Props {
  onClose: () => void;
}

export default function ScenarioRunner({ onClose }: Props) {
  const [selected, setSelected] = useState<string>(DEMO_SCENARIOS[0]?.id ?? "");
  const [running, setRunning] = useState(false);
  const [log, setLog] = useState<string[]>([]);

  function append(line: string) {
    setLog((prev) => [...prev, `${new Date().toISOString().slice(11, 19)}  ${line}`]);
  }

  async function run() {
    const scenario = DEMO_SCENARIOS.find((s) => s.id === selected);
    if (!scenario) return;
    setRunning(true);
    setLog([]);
    append(`▶ ${scenario.name} (${scenario.steps.length} step(s))`);
    for (const step of scenario.steps) {
      await new Promise((res) => setTimeout(res, step.offset_seconds * 1000));
      try {
        const resp = await injectFault({
          fault_id: step.fault_id,
          target_hostname: step.target_hostname,
          target_interface: step.target_interface,
        });
        append(`✓ ${step.label ?? step.fault_id} → ${resp.primary_device}`);
      } catch (err) {
        const msg = err instanceof Error ? err.message : String(err);
        append(`✗ ${step.label ?? step.fault_id} failed: ${msg}`);
      }
    }
    append("done");
    setRunning(false);
  }

  return (
    <div
      className="fixed inset-0 z-40 grid place-items-center"
      style={{ background: "rgba(0,0,0,0.4)" }}
      onClick={(e) => {
        if (e.target === e.currentTarget && !running) onClose();
      }}
    >
      <div
        className="rounded p-4 w-[560px] max-w-full border flex flex-col gap-3"
        style={{ background: "var(--bg-secondary)", borderColor: "var(--bg-tertiary)" }}
      >
        <div className="flex items-start justify-between">
          <div>
            <h2 className="text-lg font-semibold">Run scenario</h2>
            <p className="text-xs" style={{ color: "var(--text-muted)" }}>
              Client-side step runner — backend lacks a chained-scenario endpoint.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={running}
            className="text-xs px-2 py-1 rounded hover:bg-bg-tertiary"
            style={{ color: "var(--text-muted)" }}
          >
            close
          </button>
        </div>

        <label className="flex flex-col gap-1 text-sm">
          <span style={{ color: "var(--text-muted)" }}>Scenario</span>
          <select
            value={selected}
            onChange={(e) => setSelected(e.target.value)}
            disabled={running}
            className="rounded px-2 py-1"
            style={{ background: "var(--bg-tertiary)", color: "var(--text-primary)" }}
          >
            {DEMO_SCENARIOS.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </select>
        </label>

        <div className="text-xs font-mono rounded p-2 h-40 overflow-auto" style={{ background: "var(--bg-primary)" }}>
          {log.length === 0 ? (
            <span style={{ color: "var(--text-muted)" }}>idle</span>
          ) : (
            log.map((l, i) => (
              <div key={i} style={{ color: l.startsWith("✗") ? "var(--severity-critical)" : "var(--text-primary)" }}>
                {l}
              </div>
            ))
          )}
        </div>

        <div className="flex justify-end gap-2">
          <button
            type="button"
            onClick={run}
            disabled={running}
            className="px-3 py-1.5 text-sm rounded font-semibold"
            style={{ background: "var(--accent-sim)", color: "#fff", opacity: running ? 0.6 : 1 }}
          >
            {running ? "Running…" : "Run"}
          </button>
        </div>
      </div>
    </div>
  );
}
