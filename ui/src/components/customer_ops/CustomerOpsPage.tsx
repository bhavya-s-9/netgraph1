// Customer Ops tab. Customer + service lists come from LIVE Iter 4
// TMF endpoints. A9 impact_severity + D11 sla_renegotiation_proposals
// from the Customer Ops Agent live behind `/agents/runs?agent=
// customer_ops` (Iter 7.8) — until then we synthesise from the
// service's SLA targets so the surface lines up with the eventual
// shape (prompts/customer_ops/v1_schema.json).
//
// Chat-scope rule (Iter 13): "Customer Ops → customer + services +
// carrying devices" — we push the customer, every service id, and the
// ingress/egress devices into the chat scope on selection.

import { useEffect, useMemo, useState } from "react";

import { useCustomerOpsRun } from "../../hooks/useCustomerOpsRun";
import {
  useCustomerServices,
  useCustomers,
} from "../../hooks/useCustomers";
import { useChatScope } from "../../lib/chat_scope_store";
import type { Customer, ImpactedCustomerRow } from "../../lib/types";
import CustomerList from "./CustomerList";
import ServiceTable from "./ServiceTable";
import SlaRenegotiationPanel from "./SlaRenegotiationPanel";

export default function CustomerOpsPage() {
  const { customers, loading: cLoading, error: cError } = useCustomers();
  const [selected, setSelected] = useState<Customer | null>(null);
  const { services, loading: sLoading, error: sError } = useCustomerServices(
    selected?.id ?? null,
  );
  const { run, source } = useCustomerOpsRun({
    customer_id: selected?.id ?? null,
    services,
  });
  const scopeAdd = useChatScope((s) => s.add);
  const scopeRemove = useChatScope((s) => s.remove);

  const impactedById = useMemo(() => {
    const m = new Map<string, ImpactedCustomerRow>();
    for (const row of run?.impacted_customers ?? []) {
      m.set(row.service_id, row);
    }
    return m;
  }, [run]);

  useEffect(() => {
    if (!selected) return;
    const added: Array<{ kind: "service" | "device"; id: string }> = [];
    for (const s of services) {
      scopeAdd({ kind: "service", id: s.id, source: "customer-ops" });
      added.push({ kind: "service", id: s.id });
      if (s.ingress_device) {
        scopeAdd({ kind: "device", id: s.ingress_device, source: "customer-ops" });
        added.push({ kind: "device", id: s.ingress_device });
      }
      if (s.egress_device) {
        scopeAdd({ kind: "device", id: s.egress_device, source: "customer-ops" });
        added.push({ kind: "device", id: s.egress_device });
      }
    }
    return () => {
      for (const item of added) scopeRemove(item.kind, item.id);
    };
  }, [selected, services, scopeAdd, scopeRemove]);

  return (
    <div className="space-y-3">
      <div>
        <h1 className="text-2xl font-semibold">Customer Ops</h1>
        <p className="text-text-muted text-xs">
          {cLoading
            ? "Loading customers…"
            : `${customers.length} customer${customers.length === 1 ? "" : "s"} loaded`}
          {source === "fixture" &&
            " · impact + renegotiation fixture (waits Iter 7.8 `/agents/runs?agent=customer_ops`)"}
        </p>
      </div>
      {cError && (
        <div className="border border-[var(--severity-critical)] text-[var(--severity-critical)] rounded p-2 text-xs">
          /tmf629 unreachable: {cError.message}
        </div>
      )}
      <div className="grid grid-cols-[18rem_1fr] gap-3">
        <CustomerList
          customers={customers}
          selectedId={selected?.id ?? null}
          onSelect={setSelected}
        />
        <div className="space-y-3">
          {!selected && (
            <p className="text-text-muted text-xs">
              Select a customer to view services + impact severity + SLA
              renegotiation proposals.
            </p>
          )}
          {selected && (
            <div className="border border-bg-tertiary rounded p-3 text-xs space-y-2">
              <div className="flex items-baseline justify-between">
                <div className="font-semibold text-sm">{selected.name}</div>
                <span className="text-text-muted">
                  {selected.sla_tier ?? "—"} ·{" "}
                  {selected.region ?? "—"}
                </span>
              </div>
              {selected.contract_monthly_eur !== null && (
                <div className="text-text-muted">
                  contract €
                  {selected.contract_monthly_eur.toLocaleString()}/mo
                </div>
              )}
            </div>
          )}
          {selected && sError && (
            <div className="border border-[var(--severity-critical)] text-[var(--severity-critical)] rounded p-2 text-xs">
              /tmf638 unreachable: {sError.message}
            </div>
          )}
          {selected && (
            <ServiceTable
              services={services}
              impactedById={impactedById}
              loading={sLoading}
            />
          )}
          {run && run.sla_renegotiation_proposals.length > 0 && (
            <section>
              <h2 className="text-sm font-semibold mb-2">
                SLA renegotiation proposals
              </h2>
              <SlaRenegotiationPanel proposals={run.sla_renegotiation_proposals} />
            </section>
          )}
        </div>
      </div>
    </div>
  );
}
