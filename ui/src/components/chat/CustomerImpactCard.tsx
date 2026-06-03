// E15 — customer-impact table renderer. Sortable client-side. Reads
// the `customers` shape produced by the Customer Ops Agent per
// prompts/customer_ops/v1_schema.json (impacted_customers +
// sla_renegotiation_proposals).

import { useMemo, useState } from "react";

import ImpactSeverityBadge from "../customer_ops/ImpactSeverityBadge";
import type {
  ImpactedCustomerRow,
  SlaRenegotiationProposal,
} from "../../lib/types";

type SortKey = "customer_id" | "service_id" | "service_class" | "impact_severity";

const SEVERITY_ORDER: Record<string, number> = {
  high: 3,
  medium: 2,
  low: 1,
};

interface Props {
  impacted: ImpactedCustomerRow[];
  proposals: SlaRenegotiationProposal[];
}

export default function CustomerImpactCard({ impacted, proposals }: Props) {
  const [sortKey, setSortKey] = useState<SortKey>("impact_severity");
  const [asc, setAsc] = useState(false);

  const rows = useMemo(() => {
    const copy = [...impacted];
    copy.sort((a, b) => {
      let av: string | number;
      let bv: string | number;
      if (sortKey === "impact_severity") {
        av = SEVERITY_ORDER[a.impact_severity] ?? 0;
        bv = SEVERITY_ORDER[b.impact_severity] ?? 0;
      } else {
        av = a[sortKey] ?? "";
        bv = b[sortKey] ?? "";
      }
      if (av < bv) return asc ? -1 : 1;
      if (av > bv) return asc ? 1 : -1;
      return 0;
    });
    return copy;
  }, [impacted, sortKey, asc]);

  function toggleSort(key: SortKey) {
    if (key === sortKey) {
      setAsc((v) => !v);
    } else {
      setSortKey(key);
      setAsc(false);
    }
  }

  function arrow(key: SortKey): string {
    if (sortKey !== key) return "";
    return asc ? " ▲" : " ▼";
  }

  return (
    <div
      className="mt-2 border border-bg-tertiary rounded p-2 bg-bg-primary"
      data-testid="customer-impact"
    >
      <div className="text-xs uppercase tracking-wide text-text-muted mb-1">
        Customer impact
      </div>
      <table className="w-full text-xs">
        <thead className="text-text-muted">
          <tr>
            <SortHeader k="customer_id" current={sortKey} asc={asc} onClick={toggleSort}>
              Customer{arrow("customer_id")}
            </SortHeader>
            <SortHeader k="service_id" current={sortKey} asc={asc} onClick={toggleSort}>
              Service{arrow("service_id")}
            </SortHeader>
            <SortHeader k="service_class" current={sortKey} asc={asc} onClick={toggleSort}>
              Class{arrow("service_class")}
            </SortHeader>
            <SortHeader k="impact_severity" current={sortKey} asc={asc} onClick={toggleSort}>
              Severity{arrow("impact_severity")}
            </SortHeader>
            <th className="px-1 py-1 text-left">Why</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr
              key={`${r.customer_id}-${r.service_id}`}
              className="border-t border-bg-tertiary"
            >
              <td className="px-1 py-1 font-mono">{r.customer_id}</td>
              <td className="px-1 py-1 font-mono">{r.service_id}</td>
              <td className="px-1 py-1">{r.service_class ?? "—"}</td>
              <td className="px-1 py-1">
                <ImpactSeverityBadge severity={r.impact_severity} />
              </td>
              <td className="px-1 py-1 text-text-muted">{r.severity_rationale}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {proposals.length > 0 && (
        <div className="mt-2">
          <div className="text-xs uppercase tracking-wide text-text-muted mb-1">
            SLA renegotiation proposals
          </div>
          <ul className="text-xs space-y-1">
            {proposals.map((p) => (
              <li key={p.service_id} className="border-t border-bg-tertiary pt-1">
                <span className="font-mono">{p.service_id}</span> — {p.justification}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

function SortHeader({
  k,
  current,
  asc,
  onClick,
  children,
}: {
  k: SortKey;
  current: SortKey;
  asc: boolean;
  onClick: (k: SortKey) => void;
  children: React.ReactNode;
}) {
  const active = k === current;
  return (
    <th className="px-1 py-1 text-left">
      <button
        type="button"
        onClick={() => onClick(k)}
        aria-sort={active ? (asc ? "ascending" : "descending") : "none"}
        className={`text-left ${active ? "text-text-primary" : "hover:text-text-primary"}`}
      >
        {children}
      </button>
    </th>
  );
}
