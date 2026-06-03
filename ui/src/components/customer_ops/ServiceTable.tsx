import type { CustomerService, ImpactedCustomerRow } from "../../lib/types";
import ImpactSeverityBadge from "./ImpactSeverityBadge";

interface Props {
  services: CustomerService[];
  impactedById: Map<string, ImpactedCustomerRow>;
  loading: boolean;
}

export default function ServiceTable({
  services,
  impactedById,
  loading,
}: Props) {
  if (loading) {
    return <p className="text-text-muted text-xs">Loading services…</p>;
  }
  if (services.length === 0) {
    return <p className="text-text-muted text-xs">No services for this customer.</p>;
  }
  return (
    <div className="border border-bg-tertiary rounded overflow-hidden">
      <div className="grid grid-cols-[1fr_5rem_5rem_5rem_6rem_5rem_5rem] gap-2 px-2 py-1 text-[0.7rem] uppercase tracking-wide text-text-muted bg-bg-secondary">
        <span>service</span>
        <span>state</span>
        <span className="text-right">gbps</span>
        <span className="text-right">avail</span>
        <span className="text-right">lat ms</span>
        <span>ingress</span>
        <span>impact</span>
      </div>
      <ul className="divide-y divide-bg-tertiary">
        {services.map((s) => {
          const impact = impactedById.get(s.id);
          return (
            <li
              key={s.id}
              className="grid grid-cols-[1fr_5rem_5rem_5rem_6rem_5rem_5rem] gap-2 px-2 py-1 text-xs items-center"
            >
              <span className="font-mono truncate" title={s.id}>
                {s.id}
              </span>
              <span className="text-text-muted">{s.state}</span>
              <span className="text-right">{s.bandwidth_gbps ?? "—"}</span>
              <span className="text-right">{s.sla_target_avail ?? "—"}</span>
              <span className="text-right">
                {s.sla_target_latency_ms ?? "—"}
              </span>
              <span className="font-mono text-text-muted truncate">
                {s.ingress_device ?? "—"}
              </span>
              <span>
                {impact ? (
                  <ImpactSeverityBadge severity={impact.impact_severity} />
                ) : (
                  <span className="text-text-muted">—</span>
                )}
              </span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
