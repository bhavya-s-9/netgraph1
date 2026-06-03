// Renders the LIVE Iter 4 `ImpactReport` shape from
// src/twin/whatif/engine.py — mutations + broken_paths + rerouted_paths
// + capacity_warnings + affected_devices + summary. Plus a mocked
// narration block (Iter 11 C10 / Iter 12 D-x will swap that for the
// LLM-rendered Markdown).
//
// Affected devices roll into chat scope per Iter 13 What-If rule
// ("Scenario subjects → devices + services touched").

import { useEffect } from "react";

import { useChatScope } from "../../lib/chat_scope_store";
import type { ImpactReport as ImpactReportT } from "../../lib/types";
import MarkdownResponse from "../shared/MarkdownResponse";

interface Props {
  report: ImpactReportT;
}

function summarySection(summary: Record<string, unknown>): string {
  if (!summary || Object.keys(summary).length === 0) {
    return "_(empty summary)_";
  }
  const rows = Object.entries(summary).map(([k, v]) => {
    let value: string;
    if (typeof v === "object") {
      const raw = JSON.stringify(v);
      value = raw.length > 80 ? raw.slice(0, 80) + "…" : raw;
    } else {
      value = String(v as unknown);
    }
    return `- **${k}**: ${value}`;
  });
  return rows.join("\n");
}

function fixtureNarration(report: ImpactReportT): string {
  const m = report.mutations.length;
  const broken = report.broken_paths.length;
  const reroute = report.rerouted_paths.length;
  const warn = report.capacity_warnings.length;
  return [
    "## Final Verdict",
    "",
    `Applied ${m} mutation${m === 1 ? "" : "s"} to a copied subgraph. `,
    `Result: **${broken}** broken path${broken === 1 ? "" : "s"}, `,
    `**${reroute}** rerouted, **${warn}** capacity warning${warn === 1 ? "" : "s"}.`,
    "",
    "### Summary signals",
    "",
    summarySection(report.summary),
    "",
    "_LLM narration replaces this block once Iter 11 ships `/twin/what-if/narrate` and Iter 12 wires it through the orchestrator._",
  ].join("\n");
}

export default function ImpactReport({ report }: Props) {
  const scopeAdd = useChatScope((s) => s.add);
  const scopeRemove = useChatScope((s) => s.remove);

  useEffect(() => {
    const devices = report.affected_devices;
    for (const d of devices) {
      scopeAdd({ kind: "device", id: d, source: "whatif" });
    }
    return () => {
      for (const d of devices) scopeRemove("device", d);
    };
  }, [report.affected_devices, scopeAdd, scopeRemove]);

  return (
    <section className="space-y-4">
      <h2 className="text-sm font-semibold">Impact report</h2>
      <dl className="grid grid-cols-4 gap-2 text-xs">
        <Stat label="mutations" value={report.mutations.length} />
        <Stat
          label="broken paths"
          value={report.broken_paths.length}
          tone={report.broken_paths.length > 0 ? "critical" : "muted"}
        />
        <Stat
          label="rerouted"
          value={report.rerouted_paths.length}
          tone={report.rerouted_paths.length > 0 ? "medium" : "muted"}
        />
        <Stat
          label="capacity warnings"
          value={report.capacity_warnings.length}
          tone={report.capacity_warnings.length > 0 ? "high" : "muted"}
        />
      </dl>
      <DetailsList title="Broken paths" rows={report.broken_paths} />
      <DetailsList title="Rerouted paths" rows={report.rerouted_paths} />
      <DetailsList
        title="Capacity warnings"
        rows={report.capacity_warnings}
      />
      {report.affected_devices.length > 0 && (
        <div className="text-xs">
          <span className="text-text-muted">affected devices:</span>{" "}
          <span className="font-mono">
            {report.affected_devices.join(", ")}
          </span>
        </div>
      )}
      <div className="border border-bg-tertiary rounded p-3 bg-bg-secondary">
        <div className="text-xs text-text-muted mb-2">
          Narration (fixture — Iter 11 C10 / Iter 12 wires LLM)
        </div>
        <MarkdownResponse content={fixtureNarration(report)} />
      </div>
    </section>
  );
}

function Stat({
  label,
  value,
  tone,
}: {
  label: string;
  value: number;
  tone?: "muted" | "medium" | "high" | "critical";
}) {
  const colour =
    tone === "critical"
      ? "var(--severity-critical)"
      : tone === "high"
        ? "var(--severity-high)"
        : tone === "medium"
          ? "var(--severity-medium)"
          : "var(--text-muted)";
  return (
    <div className="border border-bg-tertiary rounded p-2">
      <div className="text-text-muted text-[0.7rem] uppercase tracking-wide">
        {label}
      </div>
      <div className="text-base font-mono mt-1" style={{ color: colour }}>
        {value}
      </div>
    </div>
  );
}

function DetailsList({
  title,
  rows,
}: {
  title: string;
  rows: Record<string, unknown>[];
}) {
  if (rows.length === 0) return null;
  return (
    <details className="border border-bg-tertiary rounded">
      <summary className="px-2 py-1 text-xs cursor-pointer">
        {title} ({rows.length})
      </summary>
      <pre className="text-[0.7rem] p-2 overflow-x-auto bg-bg-secondary">
{JSON.stringify(rows, null, 2)}
      </pre>
    </details>
  );
}
