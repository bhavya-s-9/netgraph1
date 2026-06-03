// Slim device side panel. Per docs_netgraph/10-ui_component_contracts.md
// § Map tab. Full device card (metrics, alarms, recent CLI events) lands
// when the relevant backends ship — this renders the static facts twin
// returns today.

import type { Device } from "../../lib/types";

interface Props {
  device: Device;
  onClose: () => void;
}

export default function DeviceDetailPanel({ device, onClose }: Props) {
  return (
    <aside className="absolute top-0 right-0 w-72 h-full bg-bg-secondary border-l border-bg-tertiary p-3 overflow-y-auto">
      <div className="flex items-center justify-between mb-2">
        <div className="text-sm font-semibold">{device.hostname}</div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close panel"
          className="text-text-muted hover:text-text-primary text-xs"
        >
          ×
        </button>
      </div>
      <dl className="text-xs grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
        <dt className="text-text-muted">vendor</dt>
        <dd>{device.vendor}</dd>
        <dt className="text-text-muted">role</dt>
        <dd>{device.role}</dd>
        <dt className="text-text-muted">site</dt>
        <dd>{device.site ?? "—"}</dd>
        <dt className="text-text-muted">region</dt>
        <dd>{device.region ?? "—"}</dd>
        <dt className="text-text-muted">oper</dt>
        <dd>{device.oper_status}</dd>
        <dt className="text-text-muted">admin</dt>
        <dd>{device.admin_status}</dd>
        <dt className="text-text-muted">os</dt>
        <dd>{device.os_version ?? "—"}</dd>
        <dt className="text-text-muted">mgmt</dt>
        <dd className="break-all">{device.management_ip ?? "—"}</dd>
        <dt className="text-text-muted">loopback</dt>
        <dd className="break-all">{device.loopback_ip ?? "—"}</dd>
      </dl>
    </aside>
  );
}
