// Fault-injection preview pane — calls POST /sim/faults/preview (Iter 9.5)
// to get server-rendered syslog/SNMP templates and cascade schedule for
// the chosen fault before the operator commits the inject.

import { useEffect, useState } from "react";

import { previewFault, type FaultPreviewResponse } from "../../lib/api";

interface Props {
  faultId: string;
  device: string;
  iface: string;
  onClose: () => void;
}

function Section({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-1">
      <div className="text-xs uppercase tracking-wide" style={{ color: "var(--text-muted)" }}>
        {label}
      </div>
      <div className="text-sm">{children}</div>
    </div>
  );
}

export default function FaultPreview({ faultId, device, iface, onClose }: Props) {
  const [data, setData] = useState<FaultPreviewResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    previewFault({ fault_id: faultId, target_hostname: device, target_interface: iface || null })
      .then((r) => { if (!cancelled) { setData(r); setLoading(false); } })
      .catch((e: Error) => { if (!cancelled) { setError(e.message); setLoading(false); } });
    return () => { cancelled = true; };
  }, [faultId, device, iface]);

  return (
    <div
      className="fixed inset-0 z-50 grid place-items-center"
      style={{ background: "rgba(0,0,0,0.55)" }}
      onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}
    >
      <div
        className="rounded p-4 w-[600px] max-w-full max-h-[80vh] overflow-auto flex flex-col gap-3 border"
        style={{ background: "var(--bg-secondary)", borderColor: "var(--bg-tertiary)" }}
      >
        <div className="flex items-start justify-between">
          <div>
            <h2 className="text-lg font-semibold">Preview · {faultId}</h2>
            <p className="text-xs" style={{ color: "var(--text-muted)" }}>
              Server-rendered via POST /sim/faults/preview — does not fire the inject.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="text-xs px-2 py-1 rounded hover:bg-bg-tertiary"
            style={{ color: "var(--text-muted)" }}
          >
            close
          </button>
        </div>

        {loading && <div className="text-sm" style={{ color: "var(--text-muted)" }}>Loading preview…</div>}
        {error && <div className="text-xs" style={{ color: "var(--severity-critical)" }}>{error}</div>}

        {data && (
          <>
            <div className="grid grid-cols-2 gap-3">
              <Section label="target device">
                <span className="font-mono text-xs">{data.target_hostname}</span>
              </Section>
              <Section label="interface">
                <span className="font-mono text-xs">{data.target_interface}</span>
              </Section>
              <Section label="severity">
                <span style={{
                  color:
                    data.fault_severity === "critical" ? "var(--severity-critical)" :
                    data.fault_severity === "high" ? "var(--severity-high)" :
                    data.fault_severity === "medium" ? "var(--severity-medium)" :
                    "var(--severity-low)",
                }}>{data.fault_severity}</span>
              </Section>
              <Section label="primary alarm type">
                <span className="font-mono text-xs" style={{ color: "var(--accent-sim)" }}>
                  {data.primary_alarm.type}
                </span>
              </Section>
            </div>

            {Object.keys(data.primary_alarm.syslog_per_vendor).length > 0 && (
              <Section label="syslog (per vendor)">
                {Object.entries(data.primary_alarm.syslog_per_vendor).map(([v, msg]) => (
                  <div key={v} className="font-mono text-xs mb-1">
                    <span style={{ color: "var(--text-muted)" }}>[{v}]</span> {msg}
                  </div>
                ))}
              </Section>
            )}

            {data.cascade_steps.length > 0 && (
              <Section label={`cascade (${data.cascade_steps.length} step${data.cascade_steps.length === 1 ? "" : "s"})`}>
                {data.cascade_steps.map((s, i) => (
                  <div key={i} className="font-mono text-xs mb-0.5" style={{ color: "var(--text-muted)" }}>
                    t+{s.delay_ms}ms → {s.alarm} (primacy {s.primacy})
                    {s.conditional ? ` [if ${s.conditional}]` : ""}
                  </div>
                ))}
              </Section>
            )}
          </>
        )}
      </div>
    </div>
  );
}
