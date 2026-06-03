// Reset tab. Per docs_netgraph/08-design_plan.md § Sim Console › 5. Reset.
// Destructive actions behind confirmation modals.
//
// Backend reality vs spec:
//   * Clear-all-faults: no batched endpoint; we iterate /sim/faults/active
//     and POST /sim/faults/clear per device.
//   * Reset sim state: POST /sim/reset rebuilds from the configured seed
//     (src/sim/routes/topology.py sim_reset). This subsumes "regenerate
//     topology" since the bootstrap path runs the topology builder.
//   * Replay scenario: client-side runner; same path as Faults tab.
//   * Audit-chain write on destructive sim actions: design says yes, audit
//     chain is Iter 6 — deferred. Tracked as Iter 9 open contradiction.

import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { clearFault, resetSim } from "../lib/api";
import { useActiveFaultsStore } from "../lib/active_faults_store";
import ScenarioRunner from "../components/faults/ScenarioRunner";

type Action = "clear_all" | "reset_sim" | null;

interface ConfirmModalProps {
  title: string;
  body: string;
  confirmLabel: string;
  busy: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

function ConfirmModal({ title, body, confirmLabel, busy, onConfirm, onCancel }: ConfirmModalProps) {
  return (
    <div className="fixed inset-0 z-40 grid place-items-center" style={{ background: "rgba(0,0,0,0.5)" }}>
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="confirm-dialog-title"
        className="rounded p-4 w-[440px] max-w-full border flex flex-col gap-3"
        style={{ background: "var(--bg-secondary)", borderColor: "var(--bg-tertiary)" }}
      >
        <h2 id="confirm-dialog-title" className="text-lg font-semibold">{title}</h2>
        <p className="text-sm" style={{ color: "var(--text-muted)" }}>{body}</p>
        <p className="text-xs" style={{ color: "var(--text-muted)" }}>
          Audit-chain write on destructive sim actions is deferred until Iter 6 ships the audit chain.
        </p>
        <div className="flex justify-end gap-2">
          <button
            type="button"
            onClick={onCancel}
            disabled={busy}
            className="px-3 py-1.5 text-sm rounded hover:bg-bg-tertiary"
            style={{ color: "var(--text-muted)" }}
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={onConfirm}
            disabled={busy}
            className="px-3 py-1.5 text-sm rounded font-semibold"
            style={{ background: "var(--severity-critical)", color: "#fff", opacity: busy ? 0.6 : 1 }}
          >
            {busy ? "working…" : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}

export default function Reset() {
  const qc = useQueryClient();
  const [confirm, setConfirm] = useState<Action>(null);
  const [scenarioOpen, setScenarioOpen] = useState(false);
  const [lastResult, setLastResult] = useState<string | null>(null);

  const clearAll = useMutation({
    mutationFn: async () => {
      // Source of truth for active faults is the WS-driven store —
      // no HTTP fallback per sim-only WS direction.
      const snapshot = useActiveFaultsStore.getState().faults;
      // Fire all clears in parallel — sequential iteration blocked the UI
      // for N×200ms on large fault sets.
      const results = await Promise.allSettled(
        snapshot.map((f) => clearFault({ target_hostname: f.primary_device })),
      );
      const cleared = results.filter((r) => r.status === "fulfilled").length;
      return { cleared, attempted: snapshot.length };
    },
    onSuccess: (r) => {
      setLastResult(`Cleared ${r.cleared}/${r.attempted} active faults.`);
    },
    onError: (err) => setLastResult(err instanceof Error ? err.message : String(err)),
  });

  const reset = useMutation({
    mutationFn: () => resetSim(),
    onSuccess: (r) => {
      setLastResult(`Sim reset: ${r.status}.`);
      void qc.invalidateQueries({ queryKey: ["sim"] });
    },
    onError: (err) => setLastResult(err instanceof Error ? err.message : String(err)),
  });

  function handleConfirm() {
    // TODO(iter-6): once src/agents/audit/chain.py ships, POST a
    // {event_type: "sim.reset_destructive", actor: "sim_console_ui",
    //  action: confirm, ts: ...} entry to /audit/events before firing the
    // destructive call. Spec: 00-implementation_plan.md:242
    // ("each action ... writes to audit chain").
    if (confirm === "clear_all") {
      clearAll.mutate();
    } else if (confirm === "reset_sim") {
      reset.mutate();
    }
    setConfirm(null);
  }

  return (
    <div className="flex flex-col gap-4">
      <header>
        <h1 className="text-2xl font-semibold">Reset</h1>
        <p className="text-xs" style={{ color: "var(--text-muted)" }}>
          Demo + lab housekeeping. Destructive actions confirm before firing.
        </p>
      </header>

      <section className="grid gap-3 md:grid-cols-2">
        <div className="rounded border p-4 flex flex-col gap-2" style={{ background: "var(--bg-secondary)", borderColor: "var(--bg-tertiary)" }}>
          <h2 className="text-base font-semibold">Clear all active faults</h2>
          <p className="text-sm" style={{ color: "var(--text-muted)" }}>
            Iterates the in-memory active-fault store and clears each via <code>DELETE /sim/faults/active</code>. Fast restart between demos.
          </p>
          <button
            type="button"
            onClick={() => setConfirm("clear_all")}
            disabled={clearAll.isPending}
            className="self-start px-3 py-1.5 text-sm rounded"
            style={{ border: "1px solid var(--severity-critical)", color: "var(--severity-critical)" }}
          >
            Clear all
          </button>
        </div>

        <div className="rounded border p-4 flex flex-col gap-2" style={{ background: "var(--bg-secondary)", borderColor: "var(--bg-tertiary)" }}>
          <h2 className="text-base font-semibold">Reset sim state</h2>
          <p className="text-sm" style={{ color: "var(--text-muted)" }}>
            Rebuilds topology + registry + BSS from the configured seed.
            Invalidates the twin (Iter 4) once it lands.
          </p>
          <button
            type="button"
            onClick={() => setConfirm("reset_sim")}
            disabled={reset.isPending}
            className="self-start px-3 py-1.5 text-sm rounded"
            style={{ border: "1px solid var(--severity-critical)", color: "var(--severity-critical)" }}
          >
            Reset sim
          </button>
        </div>

        <div className="rounded border p-4 flex flex-col gap-2" style={{ background: "var(--bg-secondary)", borderColor: "var(--bg-tertiary)" }}>
          <h2 className="text-base font-semibold">Replay scenario</h2>
          <p className="text-sm" style={{ color: "var(--text-muted)" }}>
            Pick a saved cascade and re-run it via the client-side step runner.
          </p>
          <button
            type="button"
            onClick={() => setScenarioOpen(true)}
            className="self-start px-3 py-1.5 text-sm rounded"
            style={{ border: "1px solid var(--bg-tertiary)", color: "var(--text-primary)" }}
          >
            Pick scenario…
          </button>
        </div>

        <div className="rounded border p-4 flex flex-col gap-2 opacity-60" style={{ background: "var(--bg-secondary)", borderColor: "var(--bg-tertiary)" }}>
          <h2 className="text-base font-semibold">Regenerate topology (custom seed)</h2>
          <p className="text-sm" style={{ color: "var(--text-muted)" }}>
            Not yet exposed — backend <code>/sim/reset</code> reuses the configured seed only.
            Deferred until a seed-override endpoint ships.
          </p>
        </div>
      </section>

      {lastResult ? (
        <div className="text-sm rounded p-3" style={{ background: "var(--bg-secondary)", color: "var(--text-primary)" }}>
          {lastResult}
        </div>
      ) : null}

      {confirm === "clear_all" ? (
        <ConfirmModal
          title="Clear all active faults?"
          body="Every active fault will be cleared. Cascades-in-progress are not rolled back."
          confirmLabel="Clear all"
          busy={clearAll.isPending}
          onConfirm={handleConfirm}
          onCancel={() => setConfirm(null)}
        />
      ) : null}
      {confirm === "reset_sim" ? (
        <ConfirmModal
          title="Reset entire sim state?"
          body="Rebuilds devices, links, BSS from the configured seed. Active faults discarded; counters reset."
          confirmLabel="Reset sim"
          busy={reset.isPending}
          onConfirm={handleConfirm}
          onCancel={() => setConfirm(null)}
        />
      ) : null}

      {scenarioOpen ? <ScenarioRunner onClose={() => setScenarioOpen(false)} /> : null}
    </div>
  );
}
