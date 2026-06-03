// Fault injection form. Per docs_netgraph/08-design_plan.md § Sim Console
// › 2. Fault Injection tab. Modal-style overlay so it can be opened from
// Topology tab right-click as well as from the Faults tab.
//
// Backend constraints (src/sim/routes/scenarios.py InjectRequest):
//   * fields accepted: fault_id, target_hostname, target_interface
//   * one active fault per device — duplicate inject returns HTTP 409.
//     (Multi-fault-per-device is a planned change; see iter_status.)
//
// Round-4 polish: glassmorphic surface, severity-coloured fault chip,
// device count indicator, action bar with primary/secondary CTAs.

import { useEffect, useMemo, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { CheckCircle2, X, Zap } from "lucide-react";

import {
  injectFault,
  type FaultCatalogueEntry,
  type InjectFaultRequest,
} from "../../lib/api";
import { useDevices } from "../../lib/hooks";
import FaultPreview from "./FaultPreview";

interface Props {
  catalogue: FaultCatalogueEntry[];
  initialFaultId?: string;
  initialDevice?: string;
  initialInterface?: string;
  onClose: () => void;
  asModal?: boolean;
  // Optional controlled target — when set, the form's device field follows
  // the parent. Lets external surfaces (e.g. the topology canvas on the
  // Fault Injection tab) drive the form by clicking a node.
  controlledDevice?: string | null;
  onTargetChange?: (hostname: string) => void;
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

export default function FaultInjectForm({
  catalogue,
  initialFaultId,
  initialDevice,
  initialInterface,
  onClose,
  asModal = true,
  controlledDevice,
  onTargetChange,
}: Props) {
  const [faultId, setFaultId] = useState<string>(
    initialFaultId ?? catalogue[0]?.fault_id ?? "",
  );
  const [device, setDevice] = useState<string>(initialDevice ?? "");
  const [iface, setIface] = useState<string>(initialInterface ?? "");
  const [durationSec, setDurationSec] = useState<string>("");
  const [error, setError] = useState<string | null>(null);
  const [okMessage, setOkMessage] = useState<string | null>(null);
  const [previewOpen, setPreviewOpen] = useState(false);

  // Follow external target updates (e.g. graph click on the Fault Injection
  // tab). The form remains writable — picking a different device in the
  // dropdown also calls back via onTargetChange so the graph selection ring
  // stays in sync.
  useEffect(() => {
    if (controlledDevice !== undefined && controlledDevice !== null) {
      setDevice(controlledDevice);
    }
  }, [controlledDevice]);

  // Same for initialFaultId — when the parent picks a fault via the
  // topology right-click menu, sync the dropdown.
  useEffect(() => {
    if (initialFaultId) setFaultId(initialFaultId);
  }, [initialFaultId]);

  const selected = useMemo(
    () => catalogue.find((c) => c.fault_id === faultId),
    [catalogue, faultId],
  );

  const devices = useDevices({ limit: 3000 });
  const targetDevices = useMemo(() => {
    const items = devices.data?.items ?? [];
    if (!selected) return items;
    return items.filter(
      (d) =>
        (selected.applicable_roles.includes(d.role) ||
          selected.applicable_roles.includes("any")) &&
        (selected.applicable_vendors.includes(d.vendor) ||
          selected.applicable_vendors.includes("any")),
    );
  }, [devices.data, selected]);

  const mutation = useMutation({
    mutationFn: (req: InjectFaultRequest) => injectFault(req),
    onSuccess: (resp) => {
      setError(null);
      setOkMessage(
        `Injected ${resp.fault_id} on ${resp.primary_device} (${resp.scheduled_cascade_fires} cascade fires scheduled).`,
      );
    },
    onError: (err: unknown) => {
      setOkMessage(null);
      const msg = err instanceof Error ? err.message : String(err);
      setError(msg);
    },
  });

  function submit() {
    if (!faultId || !device) {
      setError("Fault and device are required.");
      return;
    }
    const dur = parseFloat(durationSec);
    mutation.mutate({
      fault_id: faultId,
      target_hostname: device,
      target_interface: iface || undefined,
      duration_seconds: Number.isFinite(dur) && dur > 0 ? dur : null,
    });
  }

  const sevColour = selected ? severityColour(selected.severity) : "var(--accent-sim)";

  const body = (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="inject-fault-dialog-title"
      className="sim-glass rounded-xl shadow-2xl w-[520px] max-w-full flex flex-col gap-4 p-5"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-start gap-2 min-w-0">
          <div
            className="rounded-lg p-2 shrink-0"
            style={{ background: "var(--accent-sim-soft)" }}
          >
            <Zap size={18} style={{ color: "var(--accent-sim)" }} />
          </div>
          <div className="min-w-0">
            <h2 id="inject-fault-dialog-title" className="text-lg font-semibold leading-tight">Inject fault</h2>
            <p className="text-xs mt-0.5" style={{ color: "var(--text-muted)" }}>
              POST /sim/faults/inject · one active fault per device today
            </p>
          </div>
        </div>
        {asModal ? (
          <button
            type="button"
            onClick={onClose}
            className="p-1 rounded-md hover:bg-white/5"
            style={{ color: "var(--text-muted)" }}
          >
            <X size={14} />
          </button>
        ) : null}
      </div>

      <label className="flex flex-col gap-1.5 text-sm">
        <span
          className="text-[10px] uppercase tracking-wider"
          style={{ color: "var(--text-muted)" }}
        >
          Fault type
        </span>
        <div className="relative">
          <select
            value={faultId}
            onChange={(e) => setFaultId(e.target.value)}
            className="w-full rounded-lg px-3 py-2 font-mono text-xs appearance-none"
            style={{
              background: "var(--bg-tertiary)",
              color: "var(--text-primary)",
              border: `1px solid ${sevColour}`,
            }}
          >
            {catalogue.map((c) => (
              <option key={c.fault_id} value={c.fault_id}>
                {c.fault_id} ({c.category} · {c.severity})
              </option>
            ))}
          </select>
          <span
            className="absolute right-3 top-1/2 -translate-y-1/2 w-2 h-2 rounded-full pointer-events-none"
            style={{ background: sevColour }}
          />
        </div>
        {selected ? (
          <span
            className="text-[11px] mt-0.5"
            style={{ color: "var(--text-muted)" }}
          >
            {selected.description}
          </span>
        ) : null}
      </label>

      <label className="flex flex-col gap-1.5 text-sm">
        <span
          className="text-[10px] uppercase tracking-wider flex items-center justify-between"
          style={{ color: "var(--text-muted)" }}
        >
          <span>Target device</span>
          <span style={{ color: "var(--text-faint)" }}>
            {targetDevices.length} applicable
          </span>
        </span>
        <select
          value={device}
          onChange={(e) => {
            setDevice(e.target.value);
            if (onTargetChange) onTargetChange(e.target.value);
          }}
          className="rounded-lg px-3 py-2 font-mono text-xs"
          style={{
            background: "var(--bg-tertiary)",
            color: "var(--text-primary)",
            border: "1px solid var(--border-subtle)",
          }}
        >
          <option value="">— pick a device —</option>
          {targetDevices.map((d) => (
            <option key={d.hostname} value={d.hostname}>
              {d.hostname} ({d.vendor} · {d.role})
            </option>
          ))}
        </select>
      </label>

      <label className="flex flex-col gap-1.5 text-sm">
        <span
          className="text-[10px] uppercase tracking-wider"
          style={{ color: "var(--text-muted)" }}
        >
          Target interface (optional)
        </span>
        <input
          value={iface}
          onChange={(e) => setIface(e.target.value)}
          placeholder="e.g. HundredGigE0/0/0/1"
          className="rounded-lg px-3 py-2 font-mono text-xs"
          style={{
            background: "var(--bg-tertiary)",
            color: "var(--text-primary)",
            border: "1px solid var(--border-subtle)",
          }}
        />
      </label>

      <label className="flex flex-col gap-1.5 text-sm">
        <span
          className="text-[10px] uppercase tracking-wider"
          style={{ color: "var(--text-muted)" }}
        >
          Auto-clear after (seconds, optional)
        </span>
        <input
          type="number"
          min={1}
          max={86400}
          value={durationSec}
          onChange={(e) => setDurationSec(e.target.value)}
          placeholder="e.g. 60 — leave blank for manual clear"
          className="rounded-lg px-3 py-2 font-mono text-xs"
          style={{
            background: "var(--bg-tertiary)",
            color: "var(--text-primary)",
            border: "1px solid var(--border-subtle)",
          }}
        />
      </label>

      {error ? (
        <div
          className="rounded-lg px-3 py-2 text-xs"
          style={{
            background: "rgba(239, 69, 101, 0.08)",
            color: "var(--severity-critical)",
            border: "1px solid var(--severity-critical)",
          }}
        >
          {error}
        </div>
      ) : null}
      {okMessage ? (
        <div
          className="rounded-lg px-3 py-2 text-xs flex items-center gap-2"
          style={{
            background: "rgba(46, 160, 67, 0.08)",
            color: "var(--fault-cleared)",
            border: "1px solid var(--fault-cleared)",
          }}
        >
          <CheckCircle2 size={14} />
          {okMessage}
        </div>
      ) : null}

      <div className="flex justify-end gap-2 pt-1">
        {asModal ? (
          <button
            type="button"
            onClick={onClose}
            className="px-3 py-1.5 text-sm rounded-lg hover:bg-white/5"
            style={{ color: "var(--text-muted)" }}
          >
            Cancel
          </button>
        ) : null}
        <button
          type="button"
          onClick={() => setPreviewOpen(true)}
          disabled={!selected}
          className="px-3 py-1.5 text-sm rounded-lg hover:bg-white/5"
          style={{
            border: "1px solid var(--border-strong)",
            color: "var(--text-primary)",
            opacity: !selected ? 0.5 : 1,
          }}
        >
          Preview
        </button>
        <button
          type="button"
          onClick={submit}
          disabled={mutation.isPending}
          className="px-4 py-1.5 text-sm rounded-lg font-semibold flex items-center gap-1.5 transition hover:scale-[1.02]"
          style={{
            background: "var(--accent-sim)",
            color: "#0f1419",
            opacity: mutation.isPending ? 0.6 : 1,
            boxShadow: "var(--accent-sim-glow)",
          }}
        >
          <Zap size={14} />
          {mutation.isPending ? "Injecting…" : "Inject"}
        </button>
      </div>

      {previewOpen && faultId ? (
        <FaultPreview
          faultId={faultId}
          device={device || "<no device chosen>"}
          iface={iface}
          onClose={() => setPreviewOpen(false)}
        />
      ) : null}
    </div>
  );

  if (!asModal) return body;

  return (
    <div
      className="fixed inset-0 z-40 grid place-items-center backdrop-blur-sm"
      style={{ background: "rgba(11, 16, 32, 0.55)" }}
      onClick={(e) => {
        if (e.target === e.currentTarget && !mutation.isPending) onClose();
      }}
    >
      {body}
    </div>
  );
}
