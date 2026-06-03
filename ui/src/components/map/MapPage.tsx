// Map tab — NOC-grade topology view.
//
// Sites are compound parents containing their devices; hover any
// device for blast-radius highlight + summary; click a site label
// to fit-to-view that site; click a device to push it into chat scope.

import { useMemo, useState } from "react";

import { useTopology } from "../../hooks/useTopology";
import { useChatScope } from "../../lib/chat_scope_store";
import type { Device } from "../../lib/types";
import DeviceDetailPanel from "./DeviceDetailPanel";
import NocMapCanvas from "./NocMapCanvas";

export default function MapPage() {
  const { devices, links, sites, loading, error, refresh } = useTopology();
  const [selectedHost, setSelectedHost] = useState<string | null>(null);
  const scopeAdd = useChatScope((s) => s.add);

  function handleSelectDevice(host: string) {
    setSelectedHost(host);
    scopeAdd({ kind: "device", id: host, source: "map" });
  }

  const selected = useMemo<Device | null>(
    () => selectedHost ? (devices.find((d) => d.hostname === selectedHost) ?? null) : null,
    [selectedHost, devices],
  );

  return (
    <div className="h-full flex flex-col gap-3">
      <header className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-semibold text-text-primary">Network Map</h1>
          <p className="text-text-muted text-xs mt-0.5">
            {loading ? (
              "Loading topology…"
            ) : (
              <>
                <span className="font-mono tnum text-text-secondary">
                  {devices.length.toLocaleString()}
                </span>{" "}
                devices ·{" "}
                <span className="font-mono tnum text-text-secondary">
                  {links.length.toLocaleString()}
                </span>{" "}
                links ·{" "}
                <span className="font-mono tnum text-text-secondary">
                  {sites.length}
                </span>{" "}
                sites · hover a node for blast radius
              </>
            )}
          </p>
        </div>
        <button type="button" onClick={refresh} className="btn">
          Refresh
        </button>
      </header>

      {error && (
        <div className="card-raised text-xs px-3 py-2 border-l-2"
             style={{ borderLeftColor: "var(--severity-critical)" }}>
          <span className="text-[var(--severity-critical)] font-medium">
            Twin unreachable:
          </span>{" "}
          <span className="text-text-secondary">{error.message}</span>
          <span className="text-text-muted ml-2">
            (<code className="font-mono">http://127.0.0.1:8003</code>)
          </span>
        </div>
      )}

      <div className="relative flex-1 card bg-bg-primary overflow-hidden">
        {!loading && devices.length > 0 && (
          <NocMapCanvas
            devices={devices}
            links={links}
            sites={sites}
            selectedId={selectedHost}
            onSelectDevice={handleSelectDevice}
          />
        )}
        {loading && (
          <div className="absolute inset-0 flex items-center justify-center text-text-muted text-sm">
            Loading topology…
          </div>
        )}
        {selected && (
          <DeviceDetailPanel
            device={selected}
            onClose={() => setSelectedHost(null)}
          />
        )}
      </div>
    </div>
  );
}
