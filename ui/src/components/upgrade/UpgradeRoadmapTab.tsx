// Backbone Health & Upgrade Roadmap. Per netoai_parity_gaps.md E10 +
// docs_netgraph/00-iteration_status.md § Iter 13: new top-level tab
// that surfaces the Iter 10 B10 aggregator (`/twin/upgrade-roadmap`).
// Until that endpoint lands the page renders a fixture-shaped list
// keyed by the same fields the live route will return; clicking a
// link pushes both endpoints into chat scope per the Iter 13 mapping
// (Upgrade Roadmap → clicked link → devices).

import { useEffect, useState } from "react";

import { authedFetch, BASE } from "../../lib/api";
import { useChatScope } from "../../lib/chat_scope_store";

interface RoadmapItem {
  link_id: string;
  device_a: string;
  device_b: string;
  region: string;
  current_gbps: number;
  forecast_breach_eta_days: number | null;
  recommended_action: "monitor" | "upgrade" | "reengineer";
  rationale: string;
}

const FIXTURE: RoadmapItem[] = [
  {
    link_id: "par-core-02__str-core-01",
    device_a: "par-core-02",
    device_b: "str-core-01",
    region: "EU-West",
    current_gbps: 100,
    forecast_breach_eta_days: 41,
    recommended_action: "upgrade",
    rationale: "91% peak utilisation; gold-tier headroom < 10 Gbps under single-fault reroute.",
  },
  {
    link_id: "bru-core-01__fra-edge-01",
    device_a: "bru-core-01",
    device_b: "fra-edge-01",
    region: "EU-West",
    current_gbps: 100,
    forecast_breach_eta_days: 67,
    recommended_action: "upgrade",
    rationale: "Carries reroute spill from par↔str. Forecast slope crosses 90% in 9 weeks.",
  },
  {
    link_id: "mil-core-01__mun-core-01",
    device_a: "mil-core-01",
    device_b: "mun-core-01",
    region: "EU-South",
    current_gbps: 40,
    forecast_breach_eta_days: 124,
    recommended_action: "monitor",
    rationale: "Steady 64% utilisation; well within FlexAlgo-128 reservation budget.",
  },
  {
    link_id: "mad-core-01__lis-core-01",
    device_a: "mad-core-01",
    device_b: "lis-core-01",
    region: "EU-South",
    current_gbps: 10,
    forecast_breach_eta_days: 12,
    recommended_action: "reengineer",
    rationale: "Single-vendor path; recent ALARM_PRED hit; topology lacks alt-route.",
  },
];

function actionStyle(action: RoadmapItem["recommended_action"]): string {
  switch (action) {
    case "upgrade":
      return "border-[var(--severity-high)] text-[var(--severity-high)]";
    case "reengineer":
      return "border-[var(--severity-critical)] text-[var(--severity-critical)]";
    default:
      return "border-[var(--severity-low)] text-[var(--severity-low)]";
  }
}

export default function UpgradeRoadmapTab() {
  const [items, setItems] = useState<RoadmapItem[]>(FIXTURE);
  const [live, setLive] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const add = useChatScope((s) => s.add);

  // Best-effort live fetch — Iter 10 B10. Endpoint may 404 today; we
  // keep the fixture render so the page never goes blank.
  useEffect(() => {
    let cancelled = false;
    authedFetch(`${BASE.twin}/twin/upgrade-roadmap`)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`status ${r.status}`))))
      .then((body: { items: RoadmapItem[] }) => {
        if (cancelled) return;
        setItems(body.items);
        setLive(true);
      })
      .catch((e: Error) => {
        if (cancelled) return;
        setError(e.message);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  function focusLink(item: RoadmapItem) {
    add({ kind: "device", id: item.device_a, source: "upgrade" });
    add({ kind: "device", id: item.device_b, source: "upgrade" });
  }

  return (
    <section className="flex flex-col gap-3">
      <header className="flex items-center justify-between">
        <h1 className="text-lg font-semibold">Backbone Health & Upgrade Roadmap</h1>
        <span className="text-xs text-text-muted">
          {live ? "live · /twin/upgrade-roadmap" : "mock · Iter 10 B10 pending"}
          {error && ` (last error: ${error})`}
        </span>
      </header>
      <div className="overflow-x-auto border border-bg-tertiary rounded">
        <table className="w-full text-sm">
          <thead className="bg-bg-secondary">
            <tr className="text-left text-xs text-text-muted">
              <th className="px-2 py-1">Link</th>
              <th className="px-2 py-1">Region</th>
              <th className="px-2 py-1 text-right">Current (Gbps)</th>
              <th className="px-2 py-1 text-right">Breach ETA (days)</th>
              <th className="px-2 py-1">Action</th>
              <th className="px-2 py-1">Rationale</th>
            </tr>
          </thead>
          <tbody>
            {items.map((item) => (
              <tr
                key={item.link_id}
                className="border-t border-bg-tertiary hover:bg-bg-secondary cursor-pointer"
                onClick={() => focusLink(item)}
              >
                <td className="px-2 py-1 font-mono text-xs">
                  {item.device_a} ↔ {item.device_b}
                </td>
                <td className="px-2 py-1">{item.region}</td>
                <td className="px-2 py-1 text-right font-mono">{item.current_gbps}</td>
                <td className="px-2 py-1 text-right font-mono">
                  {item.forecast_breach_eta_days ?? "—"}
                </td>
                <td className="px-2 py-1">
                  <span
                    className={`inline-block rounded-full border px-2 py-0.5 text-xs ${actionStyle(item.recommended_action)}`}
                  >
                    {item.recommended_action}
                  </span>
                </td>
                <td className="px-2 py-1 text-xs text-text-muted">{item.rationale}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="text-xs text-text-muted">
        Click any row to focus its endpoints in the chat pane, then ask the
        agent to plan the upgrade.
      </p>
    </section>
  );
}
