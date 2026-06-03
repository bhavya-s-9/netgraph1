// BSS tab. Per docs_netgraph/08-design_plan.md § Sim Console › 4. BSS tab.
// Customers (TMF-629) + Services (TMF-638). Tickets (TMF-676) and
// notifications endpoints are promised in the BSS module docstring but not
// yet exposed in src/sim/routes/bss.py — tracked as Iter 9 open contradiction.

import { useMemo, useState } from "react";

import { useCustomers, useCustomerServices } from "../lib/hooks";

export default function Bss() {
  const [region, setRegion] = useState<string>("");
  const [slaTier, setSlaTier] = useState<string>("");
  const [selectedCustomer, setSelectedCustomer] = useState<string | null>(null);

  const customers = useCustomers({
    region: region || undefined,
    sla_tier: slaTier || undefined,
    limit: 200,
  });
  const services = useCustomerServices(selectedCustomer);

  // Fetch all customers (unfiltered) so the regions dropdown shows every
  // available region even when a filter is already active.
  const allCustomers = useCustomers({ limit: 5000 });
  const regions = useMemo(() => {
    const set = new Set<string>();
    for (const c of allCustomers.data?.items ?? []) set.add(c.region);
    return [...set].sort();
  }, [allCustomers.data]);

  return (
    <div className="flex h-full -m-4">
      <div className="flex-1 flex flex-col gap-3 p-4 overflow-auto">
        <header>
          <h1 className="text-2xl font-semibold">BSS</h1>
          <p className="text-xs" style={{ color: "var(--text-muted)" }}>
            Customers + services as the sim holds them. Tickets / notifications
            endpoints land when sim BSS exposes TMF-676.
          </p>
        </header>

        <div className="flex items-center gap-2 text-sm">
          <select
            value={region}
            onChange={(e) => setRegion(e.target.value)}
            className="rounded px-2 py-1 text-xs"
            style={{ background: "var(--bg-tertiary)", color: "var(--text-primary)" }}
          >
            <option value="">all regions</option>
            {regions.map((r) => (
              <option key={r} value={r}>
                {r}
              </option>
            ))}
          </select>
          <select
            value={slaTier}
            onChange={(e) => setSlaTier(e.target.value)}
            className="rounded px-2 py-1 text-xs"
            style={{ background: "var(--bg-tertiary)", color: "var(--text-primary)" }}
          >
            <option value="">all tiers</option>
            <option value="gold">gold</option>
            <option value="silver">silver</option>
            <option value="bronze">bronze</option>
          </select>
          <span className="ml-auto text-xs" style={{ color: "var(--text-muted)" }}>
            {customers.data?.total ?? 0} customers
          </span>
        </div>

        <div className="overflow-auto rounded border" style={{ borderColor: "var(--bg-tertiary)" }}>
          <table className="w-full text-sm">
            <thead style={{ background: "var(--bg-secondary)" }}>
              <tr className="text-xs uppercase" style={{ color: "var(--text-muted)" }}>
                <th className="px-2 py-1.5 text-left">Customer</th>
                <th className="px-2 py-1.5 text-left">Region</th>
                <th className="px-2 py-1.5 text-left">Tier</th>
                <th className="px-2 py-1.5 text-left">NPS</th>
                <th className="px-2 py-1.5 text-left">€/mo</th>
              </tr>
            </thead>
            <tbody>
              {(customers.data?.items ?? []).map((c) => (
                <tr
                  key={c.id}
                  onClick={() => setSelectedCustomer(c.id)}
                  className={`cursor-pointer border-t hover:bg-bg-tertiary ${selectedCustomer === c.id ? "bg-bg-tertiary" : ""}`}
                  style={{ borderColor: "var(--bg-tertiary)" }}
                >
                  <td className="px-2 py-1.5">{c.name}</td>
                  <td className="px-2 py-1.5">{c.region}</td>
                  <td className="px-2 py-1.5">{c.sla_tier}</td>
                  <td className="px-2 py-1.5">{c.current_nps.toFixed(0)}</td>
                  <td className="px-2 py-1.5">{Math.round(c.contract_monthly_eur).toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {selectedCustomer ? (
        <aside
          className="w-96 shrink-0 border-l p-4 overflow-auto flex flex-col gap-3"
          style={{ background: "var(--bg-secondary)", borderColor: "var(--bg-tertiary)" }}
        >
          <header className="flex items-start justify-between">
            <div>
              <h2 className="text-lg font-semibold">Services</h2>
              <p className="text-xs font-mono" style={{ color: "var(--text-muted)" }}>
                customer {selectedCustomer}
              </p>
            </div>
            <button
              type="button"
              onClick={() => setSelectedCustomer(null)}
              className="text-xs px-2 py-1 rounded hover:bg-bg-tertiary"
              style={{ color: "var(--text-muted)" }}
            >
              close
            </button>
          </header>

          {services.isLoading ? (
            <div className="text-sm" style={{ color: "var(--text-muted)" }}>
              loading…
            </div>
          ) : services.error ? (
            <div className="text-sm" style={{ color: "var(--severity-critical)" }}>
              services failed to load: {(services.error as Error).message}
            </div>
          ) : services.data?.items.length === 0 ? (
            <div className="text-sm" style={{ color: "var(--text-muted)" }}>
              no services
            </div>
          ) : (
            <ul className="flex flex-col gap-2 text-xs">
              {(services.data?.items ?? []).map((s) => (
                <li
                  key={s.id}
                  className="rounded border p-2"
                  style={{ borderColor: "var(--bg-tertiary)" }}
                >
                  <div className="font-mono">{s.id}</div>
                  <div style={{ color: "var(--text-muted)" }}>
                    {s.service_type} · {s.bandwidth_gbps} Gbps · {s.current_sla_state}
                  </div>
                  <div className="mt-1 font-mono text-[10px]" style={{ color: "var(--text-muted)" }}>
                    {s.ingress_device} → {s.egress_device}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </aside>
      ) : null}
    </div>
  );
}
