// Fault Injection tab. Per docs_netgraph/08-design_plan.md § Sim Console
// › 2. Fault Injection tab.
//
// Round-5 layout: split view. Left pane carries the live topology graph so
// the lab manager can pick a target visually without leaving the tab; right
// pane stacks the inline inject form, active-faults table, and scenario
// runner. Click a node → form's target updates. Right-click → applicability-
// filtered Inject menu, same UX as the Topology tab.

import { useMemo, useState } from "react";
import { CornerDownRight, Zap } from "lucide-react";

import ActiveFaultsTable from "../components/faults/ActiveFaultsTable";
import FaultInjectForm from "../components/faults/FaultInjectForm";
import ScenarioRunner from "../components/faults/ScenarioRunner";
import TopologyCanvas from "../components/canvas/TopologyCanvas";
import ContextMenu from "../components/canvas/ContextMenu";
import type {
  CanvasDevice,
  ContextMenuTarget,
  FaultBadge,
  Severity,
} from "../components/canvas/types";
import type { FaultCatalogueEntry } from "../lib/api";
import {
  useActiveFaults,
  useDevices,
  useFaultCatalogue,
  useLinks,
  useSites,
} from "../lib/hooks";

function severityFor(c?: FaultCatalogueEntry): Severity {
  const s = c?.severity ?? "medium";
  if (s === "critical" || s === "high" || s === "medium" || s === "low") return s;
  return "medium";
}

export default function Faults() {
  const catalogue = useFaultCatalogue();
  const active = useActiveFaults();
  const sites = useSites();
  const devices = useDevices({ limit: 3000 });
  const links = useLinks({ limit: 6000 });

  const [scenarioOpen, setScenarioOpen] = useState(false);
  const [targetDevice, setTargetDevice] = useState<string>("");
  const [contextTarget, setContextTarget] = useState<ContextMenuTarget | null>(null);
  const [contextFault, setContextFault] = useState<FaultCatalogueEntry | null>(null);

  const catalogueById = useMemo(() => {
    const m = new Map<string, FaultCatalogueEntry>();
    for (const c of catalogue.data?.faults ?? []) m.set(c.fault_id, c);
    return m;
  }, [catalogue.data]);

  const faultBadges: FaultBadge[] = useMemo(() => {
    const items = active.data?.items ?? [];
    return items.map((f) => ({
      fault_id: f.fault_id,
      primary_device: f.primary_device,
      primary_interface: f.primary_interface,
      severity: severityFor(catalogueById.get(f.fault_id)),
    }));
  }, [active.data, catalogueById]);

  if (catalogue.error) {
    return (
      <div className="text-sm" style={{ color: "var(--severity-high)" }}>
        Failed to load fault catalogue. Is the sim backend up on port 8001?
      </div>
    );
  }

  const canvasLoading =
    sites.isLoading || devices.isLoading || links.isLoading;

  return (
    <div className="flex flex-col gap-4 h-full">
      <header className="flex items-end justify-between gap-2">
        <div>
          <h1 className="text-2xl font-semibold">Fault Injection</h1>
          <p className="text-xs" style={{ color: "var(--text-muted)" }}>
            {catalogue.data
              ? `${catalogue.data.count} fault types · catalogue v${catalogue.data.version}`
              : "loading catalogue…"}
            {" · "}
            <span style={{ color: "var(--accent-sim)" }}>
              <CornerDownRight size={11} className="inline -mt-0.5" /> click a node to target it · right-click for quick inject
            </span>
          </p>
        </div>
        <div className="flex gap-2">
          <button
            type="button"
            onClick={() => setScenarioOpen(true)}
            className="px-3 py-1.5 text-sm rounded-lg hover:bg-white/5"
            style={{
              border: "1px solid var(--border-strong)",
              color: "var(--text-primary)",
            }}
          >
            <Zap size={12} className="inline mr-1.5" />
            Run scenario…
          </button>
        </div>
      </header>

      <div className="flex flex-1 gap-4 min-h-0">
        {/* Left: topology canvas for visual target picking. */}
        <section
          className="sim-card flex-1 min-w-0 relative overflow-hidden"
          style={{ background: "var(--bg-primary)" }}
        >
          {canvasLoading ? (
            <div className="absolute inset-0 grid place-items-center">
              <div className="sim-glass rounded-xl px-6 py-4 text-sm">
                loading topology…
              </div>
            </div>
          ) : (
            <TopologyCanvas
              devices={devices.data?.items ?? []}
              links={links.data?.items ?? []}
              sites={sites.data ?? []}
              faults={faultBadges}
              selectedId={targetDevice || null}
              onSelectDevice={(d: CanvasDevice) => {
                setTargetDevice(d.hostname);
                setContextTarget(null);
              }}
              onContextMenu={(t) => setContextTarget(t)}
            />
          )}

          {/* Hint overlay so the lab manager knows the graph is interactive */}
          <div
            className="absolute bottom-3 left-3 sim-glass rounded-lg px-3 py-2 text-[11px] flex items-center gap-2 pointer-events-none"
            style={{ color: "var(--text-muted)" }}
          >
            <CornerDownRight size={11} style={{ color: "var(--accent-sim)" }} />
            {targetDevice ? (
              <span>
                target locked: <span className="font-mono" style={{ color: "var(--accent-sim)" }}>{targetDevice}</span>
              </span>
            ) : (
              <span>click any node to target it · right-click for fault menu</span>
            )}
          </div>

          {contextTarget && catalogue.data ? (
            <ContextMenu
              target={contextTarget}
              catalogue={catalogue.data.faults}
              deviceVendor={contextTarget.device?.vendor}
              deviceRole={contextTarget.device?.role}
              onChoose={(entry) => {
                const host = contextTarget.device?.hostname ?? contextTarget.link?.device_a ?? "";
                setTargetDevice(host);
                setContextFault(entry);
                setContextTarget(null);
              }}
              onClose={() => setContextTarget(null)}
            />
          ) : null}
        </section>

        {/* Right: stacked panels — inline form + active table + scenario. */}
        <section className="w-[420px] shrink-0 flex flex-col gap-4 overflow-auto">
          {catalogue.data ? (
            <FaultInjectForm
              asModal={false}
              catalogue={catalogue.data.faults}
              initialFaultId={contextFault?.fault_id}
              controlledDevice={targetDevice || null}
              onTargetChange={(host) => setTargetDevice(host)}
              onClose={() => {
                /* form lives inline */
              }}
            />
          ) : (
            <div className="text-sm" style={{ color: "var(--text-muted)" }}>
              loading…
            </div>
          )}

          <div className="sim-card px-4 py-3">
            <h2 className="text-base font-semibold mb-2 flex items-center gap-2">
              <Zap size={14} style={{ color: "var(--severity-critical)" }} />
              Active faults
              {active.data ? (
                <span
                  className="ml-1 text-xs"
                  style={{ color: "var(--text-muted)" }}
                >
                  {active.data.count}
                </span>
              ) : null}
            </h2>
            <ActiveFaultsTable
              faults={active.data?.items ?? []}
              loading={active.isLoading}
            />
          </div>
        </section>
      </div>

      {scenarioOpen ? (
        <ScenarioRunner onClose={() => setScenarioOpen(false)} />
      ) : null}
    </div>
  );
}
