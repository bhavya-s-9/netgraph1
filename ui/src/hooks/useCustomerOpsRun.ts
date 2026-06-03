// Customer Ops Agent output loader. Backend `/agents/runs?agent=
// customer_ops&customer_id=…` lands Iter 7.8. Until then this returns
// a deterministic fixture keyed by customer id so the impact_severity
// + sla_renegotiation_proposals panels can be wired against the live
// schema (prompts/customer_ops/v1_schema.json).

import { useMemo } from "react";

import type {
  CustomerOpsRun,
  CustomerService,
} from "../lib/types";

interface Args {
  customer_id: string | null;
  services: CustomerService[];
}

function deriveSeverity(svc: CustomerService): {
  severity: "high" | "medium" | "low";
  rationale: string;
} {
  // Driven by the service-class taxonomy (data/service_classes.yaml +
  // 01-service_classes.md). Until the agent runs, we approximate from
  // the SLA latency target — tighter SLA → higher impact.
  const lat = svc.sla_target_latency_ms;
  if (lat !== null && lat <= 10) {
    return {
      severity: "high",
      rationale:
        "Sub-10 ms latency target — sensitivity profile matches the BROADCAST_VIDEO / 5G_BACKHAUL bucket.",
    };
  }
  if (lat !== null && lat <= 30) {
    return {
      severity: "medium",
      rationale:
        "10–30 ms latency budget; CDN / MPLS-L3VPN sensitivity bracket.",
    };
  }
  return {
    severity: "low",
    rationale:
      "Latency budget > 30 ms — ENTERPRISE_DIA / IOT_TELEMETRY bracket; outage tolerates short reroute.",
  };
}

function fixtureRun(customer_id: string, services: CustomerService[]): CustomerOpsRun {
  const recorded_at = new Date(Date.now() - 60_000).toISOString();
  const impacted = services.map((s) => {
    const { severity, rationale } = deriveSeverity(s);
    return {
      customer_id,
      service_id: s.id,
      service_class:
        s.service_type ||
        (severity === "high"
          ? "5G_BACKHAUL"
          : severity === "medium"
            ? "MPLS_L3VPN"
            : "ENTERPRISE_DIA"),
      impact_severity: severity,
      severity_rationale: rationale,
    } as const;
  });

  const proposals = services
    .filter(
      (s) => s.sla_target_avail !== null && s.sla_target_avail >= 99.95,
    )
    .slice(0, 2)
    .map((s) => ({
      service_id: s.id,
      current_target: {
        availability_pct: s.sla_target_avail,
        latency_ms: s.sla_target_latency_ms,
      },
      suggested_target: {
        availability_pct: Math.max(
          (s.sla_target_avail ?? 99.95) - 0.05,
          99.5,
        ),
        latency_ms: (s.sla_target_latency_ms ?? 30) + 5,
        monthly_budget_minutes: 25,
      },
      justification:
        "Worst-case projection (Iter 4 what-if + reliability_3m_pct) shows current target unattainable on the existing backup path. Loosening availability by 0.05 pp keeps the customer above the floor while permitting realistic maintenance windows.",
    }));

  return {
    customer_id,
    recorded_at,
    impacted_customers: impacted,
    sla_renegotiation_proposals: proposals,
  };
}

export function useCustomerOpsRun({ customer_id, services }: Args) {
  const run = useMemo(
    () => (customer_id ? fixtureRun(customer_id, services) : null),
    [customer_id, services],
  );
  return { run, source: "fixture" as const };
}
