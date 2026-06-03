// Operator HITL action bar. POSTs to the LIVE Iter 6 endpoints
// `/approval/grant` + `/approval/deny` per src/agents/approval/routes.py.
//
// The 10-ui_component_contracts.md spec referenced
// `POST /approval/{plan_id}/approve` — the LIVE backend uses
// `/approval/grant` / `/approval/deny` with `plan_id` in the body,
// so we follow the backend. Doc divergence flagged in iteration_status.md.

import { useState } from "react";

import { agentsAPI } from "../../lib/api";
import type { Plan, Situation } from "../../lib/types";

interface Props {
  plan: Plan;
  situation: Situation;
  operator: string;
  onDecision: (decision: "granted" | "denied") => void;
}

const MIN_REASON = 20;

export default function ApprovalActionBar({
  plan,
  situation,
  operator,
  onDecision,
}: Props) {
  const [reason, setReason] = useState("");
  const [ack, setAck] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const reasonOk = reason.trim().length >= MIN_REASON;
  const approveDisabled =
    pending || !reasonOk || (plan.non_rollbackable && !ack);

  async function go(action: "grant" | "deny") {
    setPending(true);
    setError(null);
    try {
      const fn =
        action === "grant" ? agentsAPI.grantApproval : agentsAPI.denyApproval;
      const res = await fn({
        plan_id: plan.plan_id,
        reason: reason.trim() || undefined,
        situation_id: situation.id,
      });
      onDecision(res.decision);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setPending(false);
    }
  }

  return (
    <section className="border border-[var(--status-awaiting)] rounded p-3 space-y-2 bg-[var(--status-awaiting)]/10">
      <div className="flex items-baseline justify-between">
        <h2 className="text-sm font-semibold text-[var(--status-awaiting)]">
          Operator action required
        </h2>
        <span className="text-xs text-text-muted">
          operator: <code>{operator}</code>
        </span>
      </div>
      <label className="block text-xs">
        <span className="text-text-muted">
          Reason (≥ {MIN_REASON} chars; recorded as `HUMAN_APPROVAL` audit row)
        </span>
        <textarea
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          rows={3}
          className="mt-1 w-full bg-bg-secondary border border-bg-tertiary rounded p-2 text-text-primary"
          placeholder="e.g. confirmed alt-path spare via topology, ack reconvergence churn"
        />
        <span className="text-text-muted">
          {reason.trim().length}/{MIN_REASON}
        </span>
      </label>
      {plan.non_rollbackable && (
        <label className="flex items-center gap-2 text-xs text-[var(--severity-critical)]">
          <input
            type="checkbox"
            checked={ack}
            onChange={(e) => setAck(e.target.checked)}
          />
          I acknowledge this plan is non-rollbackable.
        </label>
      )}
      {error && (
        <div className="text-xs text-[var(--severity-critical)]">
          {error}
        </div>
      )}
      <div className="flex gap-2">
        <button
          type="button"
          disabled={approveDisabled}
          onClick={() => go("grant")}
          className="text-xs px-3 py-1 rounded border border-[var(--confidence-high)] text-[var(--confidence-high)] hover:bg-[var(--confidence-high)]/20 disabled:opacity-40 disabled:cursor-not-allowed"
        >
          {pending ? "Submitting…" : "Approve"}
        </button>
        <button
          type="button"
          disabled={pending || !reasonOk}
          onClick={() => go("deny")}
          className="text-xs px-3 py-1 rounded border border-[var(--severity-critical)] text-[var(--severity-critical)] hover:bg-[var(--severity-critical)]/20 disabled:opacity-40 disabled:cursor-not-allowed"
        >
          Deny
        </button>
      </div>
    </section>
  );
}
