// Trust panel. Per Decision 1 (2026-06-01) recorded in
// docs_netgraph/00-iteration_status.md § Iter 13 + netoai_parity_gaps.md E11:
// six real-network signals, NOT Verdict Oracle (which stays sim-only per
// CLAUDE.md zero-cheat boundary + ADR-0013 trust band isolation).
//
// Mock data renders for five of the six signals until Iter 14 lands
// /agents/trust-metrics (Layer G3). Sixth signal — audit-chain integrity
// — flips to LIVE today: on open, the panel POSTs against
// /agents/audit/verify (Iter 7.8) and replaces the mocked status with
// the verifier's verdict.

import { useEffect, useState } from "react";

import { agentsAPI } from "../../lib/api";

export interface TrustMetrics {
  modelCard: {
    name: string;       // e.g. "claude-opus-4-7"
    version: string;
    trainingCutoff: string; // ISO date
  };
  napiConfirmPassRate30d: number;       // 0..1
  operatorOverrideRate30d: number;      // 0..1 (denials / total)
  rollbackRate30d: number;              // 0..1 (snapshots restored / executions)
  highImpactCalibration30d: number;     // 0..1 (when agent said HIGH, did SLA breach?)
  auditChainStatus: "OK" | "BROKEN" | "UNVERIFIED";
  auditChainVerifiedAt: string | null;  // ISO timestamp
}

export const MOCK_TRUST: TrustMetrics = {
  modelCard: {
    name: "claude-opus-4-7",
    version: "1M-context",
    trainingCutoff: "2026-01",
  },
  napiConfirmPassRate30d: 0.974,
  operatorOverrideRate30d: 0.082,
  rollbackRate30d: 0.011,
  highImpactCalibration30d: 0.89,
  auditChainStatus: "OK",
  auditChainVerifiedAt: "2026-06-01T08:00:00Z",
};

interface TrustPanelProps {
  metrics: TrustMetrics;
  onClose: () => void;
}

function pct(v: number): string {
  return `${(v * 100).toFixed(1)}%`;
}

function ratingClass(value: number, goodHigh: boolean): string {
  // Reverse the comparison for "lower is better" metrics (override, rollback).
  const score = goodHigh ? value : 1 - value;
  if (score >= 0.9) return "text-[var(--confidence-high)]";
  if (score >= 0.7) return "text-[var(--confidence-medium)]";
  return "text-[var(--confidence-low)]";
}

function Row({
  label,
  value,
  hint,
  valueClass,
}: {
  label: string;
  value: string;
  hint?: string;
  valueClass?: string;
}) {
  return (
    <div className="flex flex-col gap-0.5 py-2 border-b border-bg-tertiary">
      <div className="text-xs text-text-muted">{label}</div>
      <div className={`text-sm font-mono ${valueClass ?? ""}`}>{value}</div>
      {hint && <div className="text-[10px] text-text-muted">{hint}</div>}
    </div>
  );
}

export default function TrustPanel({ metrics, onClose }: TrustPanelProps) {
  // The five other signals stay mocked until Iter 14 ships
  // /agents/trust-metrics. The audit-chain integrity dot flips to live
  // here — we POST against /agents/audit/verify (Iter 7.8) the moment
  // the panel mounts. If the endpoint isn't reachable yet, the mocked
  // value still renders so the panel never goes blank.
  const [chain, setChain] = useState<{
    status: TrustMetrics["auditChainStatus"];
    verified_at: string | null;
    live: boolean;
  }>({
    status: metrics.auditChainStatus,
    verified_at: metrics.auditChainVerifiedAt,
    live: false,
  });

  useEffect(() => {
    let cancelled = false;
    agentsAPI
      .verifyAuditChain()
      .then((res) => {
        if (cancelled) return;
        setChain({
          status: res.ok ? "OK" : "BROKEN",
          verified_at: new Date().toISOString(),
          live: true,
        });
      })
      .catch(() => {
        // Endpoint not up yet (Iter 7.8). Mock stays.
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const chainDot =
    chain.status === "OK"
      ? "bg-[var(--confidence-high)]"
      : chain.status === "BROKEN"
        ? "bg-[var(--confidence-low)]"
        : "bg-[var(--confidence-medium)]";

  return (
    <aside
      className="absolute inset-y-0 right-0 w-[340px] bg-bg-primary border-l border-bg-tertiary z-30 flex flex-col"
      aria-label="Trust panel"
    >
      <header className="flex items-center justify-between border-b border-bg-tertiary px-3 py-2">
        <div className="text-sm font-semibold">How we prevent hallucinations</div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close trust panel"
          className="text-xs text-text-muted hover:text-text-primary"
        >
          Close
        </button>
      </header>
      <div className="flex-1 overflow-y-auto px-3">
        <Row
          label="Model card"
          value={`${metrics.modelCard.name} · ${metrics.modelCard.version}`}
          hint={`training cutoff: ${metrics.modelCard.trainingCutoff}`}
        />
        <Row
          label="NAPI confirmation pass rate (30d)"
          value={pct(metrics.napiConfirmPassRate30d)}
          valueClass={ratingClass(metrics.napiConfirmPassRate30d, true)}
          hint="executions that the post-confirm twin poll validated"
        />
        <Row
          label="Operator override rate (30d)"
          value={pct(metrics.operatorOverrideRate30d)}
          valueClass={ratingClass(metrics.operatorOverrideRate30d, false)}
          hint="denials / total recommendations — lower is better"
        />
        <Row
          label="Rollback rate (30d)"
          value={pct(metrics.rollbackRate30d)}
          valueClass={ratingClass(metrics.rollbackRate30d, false)}
          hint="snapshots restored / executions — lower is better"
        />
        <Row
          label="High-impact prediction calibration (30d)"
          value={pct(metrics.highImpactCalibration30d)}
          valueClass={ratingClass(metrics.highImpactCalibration30d, true)}
          hint='when agent said "high", did SLA actually breach?'
        />
        <div className="flex items-start gap-2 py-2 border-b border-bg-tertiary">
          <span className={`inline-block w-2 h-2 rounded-full mt-2 ${chainDot}`} />
          <div className="flex-1">
            <div className="text-xs text-text-muted">
              Audit chain integrity{" "}
              <span className="text-[10px]">
                {chain.live ? "· live" : "· mock"}
              </span>
            </div>
            <div className="text-sm font-mono">{chain.status}</div>
            <div className="text-[10px] text-text-muted">
              verified at {chain.verified_at ?? "—"}
            </div>
          </div>
        </div>
        <p className="text-[11px] text-text-muted py-3 leading-relaxed">
          Five signals come from real operator activity (Iter 14 endpoint
          /agents/trust-metrics). Audit-chain integrity is live today via
          /agents/audit/verify (Iter 7.8). Verdict Oracle is sim-only per
          ADR-0013; it does not feed this panel.
        </p>
      </div>
    </aside>
  );
}
