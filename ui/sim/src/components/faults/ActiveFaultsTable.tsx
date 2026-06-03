// Active faults table with per-row Clear. Per docs_netgraph/08-design_plan.md
// § Sim Console › 2. Fault Injection tab "Active faults" section.
//
// Backend semantics: clear by target_hostname (src/sim/routes/scenarios.py
// ClearRequest). Only one active fault per device — so hostname uniquely
// identifies the row. The fault_instance_id concept in the original scaffold
// is fiction; iter status records the contradiction.

import { useMutation } from "@tanstack/react-query";

import { clearFault, type ActiveFault } from "../../lib/api";

interface Props {
  faults: ActiveFault[];
  loading?: boolean;
}

function ageSec(injectedAt: string): number {
  return Math.max(0, Math.floor((Date.now() - Date.parse(injectedAt)) / 1000));
}

function formatAge(s: number): string {
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  const rem = s % 60;
  return `${m}m ${rem.toString().padStart(2, "0")}s`;
}

export default function ActiveFaultsTable({ faults, loading }: Props) {
  const clear = useMutation({
    mutationFn: (hostname: string) => clearFault({ target_hostname: hostname }),
  });

  if (loading) {
    return <div className="text-sm" style={{ color: "var(--text-muted)" }}>loading…</div>;
  }
  if (!faults.length) {
    return (
      <div className="text-sm py-3" style={{ color: "var(--text-muted)" }}>
        No active faults. Inject one above or right-click on Topology.
      </div>
    );
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="text-left text-xs uppercase" style={{ color: "var(--text-muted)" }}>
            <th className="px-2 py-1.5">Fault</th>
            <th className="px-2 py-1.5">Device</th>
            <th className="px-2 py-1.5">Interface</th>
            <th className="px-2 py-1.5">Age</th>
            <th className="px-2 py-1.5">Cascade</th>
            <th className="px-2 py-1.5">Action</th>
          </tr>
        </thead>
        <tbody>
          {faults.map((f) => (
            <tr key={`${f.primary_device}-${f.fault_id}`} className="border-t" style={{ borderColor: "var(--bg-tertiary)" }}>
              <td className="px-2 py-1.5 font-mono text-xs">{f.fault_id}</td>
              <td className="px-2 py-1.5 font-mono text-xs">{f.primary_device}</td>
              <td className="px-2 py-1.5 font-mono text-xs">{f.primary_interface ?? "—"}</td>
              <td className="px-2 py-1.5">{formatAge(ageSec(f.injected_at))}</td>
              <td className="px-2 py-1.5">{f.cascade_scheduled}</td>
              <td className="px-2 py-1.5">
                <button
                  type="button"
                  onClick={() => clear.mutate(f.primary_device)}
                  disabled={clear.isPending}
                  className="px-2 py-1 text-xs rounded hover:bg-bg-tertiary"
                  style={{ color: "var(--text-primary)", border: "1px solid var(--bg-tertiary)" }}
                >
                  Clear
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
