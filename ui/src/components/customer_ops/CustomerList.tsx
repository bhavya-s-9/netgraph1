import type { Customer } from "../../lib/types";

interface Props {
  customers: Customer[];
  selectedId: string | null;
  onSelect: (c: Customer) => void;
}

function tierColour(tier: string | null): string {
  if (tier === "gold") return "var(--severity-medium)";
  if (tier === "silver") return "var(--text-muted)";
  if (tier === "bronze") return "var(--severity-low)";
  return "var(--text-muted)";
}

export default function CustomerList({
  customers,
  selectedId,
  onSelect,
}: Props) {
  if (customers.length === 0) {
    return <p className="text-text-muted text-xs">No customers loaded.</p>;
  }
  return (
    <ul className="border border-bg-tertiary rounded divide-y divide-bg-tertiary overflow-y-auto max-h-[70vh]">
      {customers.map((c) => {
        const active = selectedId === c.id;
        return (
          <li
            key={c.id}
            role="button"
            tabIndex={0}
            onClick={() => onSelect(c)}
            onKeyDown={(e) => {
              if (e.key === "Enter" || e.key === " ") onSelect(c);
            }}
            className={`p-2 text-xs cursor-pointer ${
              active ? "bg-bg-tertiary" : "hover:bg-bg-secondary"
            }`}
          >
            <div className="flex justify-between gap-2">
              <span className="font-mono truncate">{c.name}</span>
              {c.sla_tier && (
                <span style={{ color: tierColour(c.sla_tier) }}>
                  {c.sla_tier}
                </span>
              )}
            </div>
            <div className="text-text-muted mt-1">
              {c.region ?? "—"}
              {c.contract_monthly_eur !== null &&
                ` · €${c.contract_monthly_eur.toLocaleString()}/mo`}
            </div>
          </li>
        );
      })}
    </ul>
  );
}
