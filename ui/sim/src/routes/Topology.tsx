// Ground-truth topology graph — the highlight of the Sim Console.
// Physics-based layout, animated packet flow, vendor-coloured nodes,
// blast-radius highlight on hover, floating glassmorphic info card,
// right-click → applicable-fault context menu. Per
// docs_netgraph/08-design_plan.md § Sim Console › 1. Topology tab.

import { useEffect, useMemo, useState } from "react";

import TopologyCanvas from "../components/canvas/TopologyCanvas";
import ContextMenu from "../components/canvas/ContextMenu";
import DeviceSidePanel from "../components/canvas/DeviceSidePanel";
import FloatingDeviceCard from "../components/canvas/FloatingDeviceCard";
import FaultInjectForm from "../components/faults/FaultInjectForm";
import type {
  CanvasDevice,
  ContextMenuTarget,
  FaultBadge,
  Severity,
} from "../components/canvas/types";
import {
  useActiveFaults,
  useDevices,
  useFaultCatalogue,
  useLinks,
  useSites,
} from "../lib/hooks";
import { getServicesAffectedBy, type FaultCatalogueEntry } from "../lib/api";

function severityFor(catEntry: FaultCatalogueEntry | undefined): Severity {
  const sev = catEntry?.severity ?? "medium";
  if (sev === "critical" || sev === "high" || sev === "medium" || sev === "low") {
    return sev;
  }
  return "medium";
}

interface BlastRadius {
  services: number;
  customers: number;
  devicesAffected: number;
  affectedHostnames: string[];
}

export default function Topology() {
  const sites = useSites();
  const devices = useDevices({ limit: 3000 });
  const links = useLinks({ limit: 6000 });
  const catalogue = useFaultCatalogue();
  const active = useActiveFaults();

  const [selectedDevice, setSelectedDevice] = useState<CanvasDevice | null>(null);
  const [contextTarget, setContextTarget] = useState<ContextMenuTarget | null>(null);
  const [injectPrefill, setInjectPrefill] = useState<{
    device: string;
    interface?: string;
    fault: FaultCatalogueEntry;
  } | null>(null);
  const [hoverDevice, setHoverDevice] = useState<CanvasDevice | null>(null);
  const [hoverAnchor, setHoverAnchor] = useState<{ x: number; y: number } | null>(null);
  const [blast, setBlast] = useState<BlastRadius | null>(null);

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

  // Resolve blast radius whenever the hovered device changes. Debounced
  // 150ms to avoid N concurrent fetches on rapid mouse movements.
  useEffect(() => {
    if (!hoverDevice) {
      setBlast(null);
      return;
    }
    let cancelled = false;
    const timer = setTimeout(() => {
      if (cancelled) return;
      getServicesAffectedBy(hoverDevice.hostname)
        .then((resp) => {
          if (cancelled) return;
          const hosts = new Set<string>();
          const customers = new Set<string>();
          for (const s of resp.items) {
            for (const h of s.primary_path) hosts.add(h);
            for (const h of s.backup_path ?? []) hosts.add(h);
            customers.add(s.customer_id);
          }
          hosts.delete(hoverDevice.hostname);
          setBlast({
            services: resp.total,
            customers: customers.size,
            devicesAffected: hosts.size,
            affectedHostnames: [...hosts, hoverDevice.hostname],
          });
        })
        .catch(() => {
          if (!cancelled) setBlast(null);
        });
    }, 150);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [hoverDevice]);

  const isLoading =
    sites.isLoading || devices.isLoading || links.isLoading || catalogue.isLoading;
  const error = sites.error ?? devices.error ?? links.error ?? catalogue.error;

  if (error) {
    return (
      <div className="text-sm" style={{ color: "var(--severity-high)" }}>
        Sim unreachable. Start the sim backend on port 8001 (
        <code>uvicorn src.sim.main:app --port 8001</code>) and reload.
      </div>
    );
  }

  const hoverFaults =
    hoverDevice && active.data
      ? active.data.items.filter((f) => f.primary_device === hoverDevice.hostname)
      : [];

  return (
    <div className="flex h-full -m-4">
      <div className="flex-1 relative" style={{ background: "var(--bg-primary)" }}>
        {isLoading ? (
          <div className="absolute inset-0 grid place-items-center text-text-muted">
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
            highlightedDevices={blast?.affectedHostnames ?? []}
            selectedId={selectedDevice?.hostname ?? null}
            onSelectDevice={(d) => {
              setSelectedDevice(d);
              setContextTarget(null);
            }}
            onContextMenu={(t) => setContextTarget(t)}
            onHoverDevice={(d, anchor) => {
              setHoverDevice(d);
              setHoverAnchor(anchor);
            }}
          />
        )}

        {/* Floating hover card — only when hovering and no context menu open */}
        {hoverDevice && hoverAnchor && !contextTarget ? (
          <FloatingDeviceCard
            device={hoverDevice}
            vendor={hoverDevice.vendor}
            role={hoverDevice.role}
            site={hoverDevice.site}
            faults={hoverFaults}
            blastRadius={
              blast
                ? {
                    services: blast.services,
                    customers: blast.customers,
                    devicesAffected: blast.devicesAffected,
                  }
                : undefined
            }
            anchor={hoverAnchor}
          />
        ) : null}

        {contextTarget && catalogue.data ? (
          <ContextMenu
            target={contextTarget}
            catalogue={catalogue.data.faults}
            deviceVendor={contextTarget.device?.vendor}
            deviceRole={contextTarget.device?.role}
            onChoose={(entry) => {
              const device = contextTarget.device?.hostname ?? contextTarget.link?.device_a ?? "";
              setInjectPrefill({ device, fault: entry });
              setContextTarget(null);
            }}
            onClose={() => setContextTarget(null)}
          />
        ) : null}
      </div>

      {selectedDevice
        ? (() => {
            const full = devices.data?.items.find((d) => d.hostname === selectedDevice.hostname);
            if (!full) return null;
            return (
              <DeviceSidePanel
                device={full}
                activeFaults={active.data?.items ?? []}
                onInjectClick={() => {
                  const first = catalogue.data?.faults.find(
                    (c) =>
                      c.applicable_vendors.includes(full.vendor) ||
                      c.applicable_vendors.includes("any"),
                  );
                  if (first) {
                    setInjectPrefill({ device: full.hostname, fault: first });
                  }
                }}
                onClose={() => setSelectedDevice(null)}
              />
            );
          })()
        : null}

      {injectPrefill ? (
        <FaultInjectForm
          catalogue={catalogue.data?.faults ?? []}
          initialFaultId={injectPrefill.fault.fault_id}
          initialDevice={injectPrefill.device}
          initialInterface={injectPrefill.interface ?? ""}
          onClose={() => setInjectPrefill(null)}
        />
      ) : null}
    </div>
  );
}
