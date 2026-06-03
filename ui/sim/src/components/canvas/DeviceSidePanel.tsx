// Side panel rendered when a device is selected on the topology canvas.
// Raw sim state per docs_netgraph/08-design_plan.md § Sim Topology tab.
// Round-4 polish: glassmorphic surface, segmented key/value grid, icon
// header, prominent inject CTA.

import { Cpu, Network, X, Zap } from "lucide-react";

import type { ActiveFault, DeviceRecord } from "../../lib/api";

interface Props {
  device: DeviceRecord;
  activeFaults: ActiveFault[];
  onInjectClick: () => void;
  onClose: () => void;
}

function Row({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <>
      <span className="text-xs" style={{ color: "var(--text-muted)" }}>
        {label}
      </span>
      <span className="text-sm font-mono" style={{ color: "var(--text-primary)" }}>
        {value}
      </span>
    </>
  );
}

export default function DeviceSidePanel({
  device,
  activeFaults,
  onInjectClick,
  onClose,
}: Props) {
  const onDevice = activeFaults.filter((f) => f.primary_device === device.hostname);
  return (
    <aside
      className="sim-glass w-80 shrink-0 border-l flex flex-col gap-4 overflow-auto p-4"
      style={{ borderColor: "var(--border-subtle)" }}
    >
      <header className="flex items-start justify-between gap-2">
        <div className="flex items-start gap-2 min-w-0">
          <div
            className="rounded-lg p-2 shrink-0"
            style={{ background: "var(--accent-sim-soft)" }}
          >
            <Network size={18} style={{ color: "var(--accent-sim)" }} />
          </div>
          <div className="min-w-0">
            <h2 className="text-base font-semibold truncate">{device.hostname}</h2>
            <div className="text-xs" style={{ color: "var(--text-muted)" }}>
              {device.vendor} · {device.os_version}
            </div>
          </div>
        </div>
        <button
          type="button"
          onClick={onClose}
          className="p-1 rounded-md hover:bg-white/5"
          style={{ color: "var(--text-muted)" }}
        >
          <X size={14} />
        </button>
      </header>

      <section
        className="sim-card px-3 py-3 grid grid-cols-2 gap-y-2 gap-x-3"
      >
        <Row label="role" value={device.role} />
        <Row label="site" value={device.site} />
        <Row label="region" value={device.region} />
        <Row label="tier" value={device.tier} />
        <Row label="oper" value={
          <span style={{
            color: device.oper_status === "UP" ? "var(--fault-cleared)" : "var(--severity-critical)",
          }}>
            {device.oper_status}
          </span>
        } />
        <Row label="admin" value={device.admin_status} />
        <Row label="BGP AS" value={device.bgp_as} />
        <Row label="interfaces" value={device.interface_count} />
      </section>

      <section className="sim-card px-3 py-3">
        <div
          className="text-[10px] uppercase tracking-wider mb-2 flex items-center gap-1.5"
          style={{ color: "var(--text-muted)" }}
        >
          <Cpu size={11} /> Addresses
        </div>
        <div className="grid gap-1 text-[11px] font-mono">
          <div>
            <span style={{ color: "var(--text-muted)" }}>mgmt:</span> {device.management_ip}
          </div>
          <div>
            <span style={{ color: "var(--text-muted)" }}>lo4:</span> {device.loopback_ip}
          </div>
          {device.loopback_ipv6 ? (
            <div>
              <span style={{ color: "var(--text-muted)" }}>lo6:</span> {device.loopback_ipv6}
            </div>
          ) : null}
        </div>
      </section>

      <section className="sim-card px-3 py-3">
        <div
          className="text-[10px] uppercase tracking-wider mb-2 flex items-center gap-1.5"
          style={{
            color:
              onDevice.length > 0 ? "var(--severity-critical)" : "var(--text-muted)",
          }}
        >
          <Zap size={11} /> Active faults · {onDevice.length}
        </div>
        {onDevice.length === 0 ? (
          <div className="text-xs italic" style={{ color: "var(--text-faint)" }}>
            none
          </div>
        ) : (
          <ul className="text-xs space-y-1">
            {onDevice.map((f) => (
              <li key={f.fault_id} className="font-mono">
                <span style={{ color: "var(--severity-critical)" }}>{f.fault_id}</span>
                {f.primary_interface ? (
                  <span style={{ color: "var(--text-muted)" }}> @ {f.primary_interface}</span>
                ) : null}
              </li>
            ))}
          </ul>
        )}
      </section>

      <button
        type="button"
        onClick={onInjectClick}
        className="mt-auto rounded-lg py-2.5 text-sm font-semibold flex items-center justify-center gap-2 transition hover:scale-[1.02]"
        style={{
          background: "var(--accent-sim)",
          color: "#0f1419",
          boxShadow: "var(--accent-sim-glow)",
        }}
      >
        <Zap size={14} />
        Inject fault here
      </button>
    </aside>
  );
}
