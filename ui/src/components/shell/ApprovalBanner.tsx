// Global HITL approval banner. Visible on every tab when at least one
// Situation is in `AWAITING_APPROVAL`. Click "Review" jumps to the
// Diagnostics drilldown for the oldest pending. Per
// docs_netgraph/10-ui_component_contracts.md § Shell components.
//
// The actual Approve / Deny posts live on the Diagnostics tab inside
// <ApprovalActionBar>; the banner is the alert surface, not the action
// surface.

import { useNavigate } from "react-router-dom";

import { usePendingApprovals } from "../../hooks/usePendingApprovals";

export default function ApprovalBanner() {
  const { pending } = usePendingApprovals();
  const navigate = useNavigate();
  if (pending.length === 0) return null;

  const oldest = [...pending].sort(
    (a, b) =>
      new Date(a.promotedAt ?? a.detectedAt).getTime() -
      new Date(b.promotedAt ?? b.detectedAt).getTime(),
  )[0];

  return (
    <div
      role="status"
      aria-live="polite"
      className="border-y border-[var(--status-awaiting)] bg-[var(--status-awaiting)]/15 text-[var(--status-awaiting)] px-4 py-2 text-sm flex items-center justify-between"
    >
      <div>
        <span className="font-semibold">
          {pending.length} pending approval{pending.length === 1 ? "" : "s"}
        </span>
        <span className="ml-3 text-text-muted text-xs">
          oldest: {oldest.headlineAlarm} on {oldest.primaryDevice}
        </span>
      </div>
      <button
        type="button"
        onClick={() => navigate(`/diagnostics/${oldest.id}`)}
        className="text-xs border border-[var(--status-awaiting)] rounded px-3 py-1 hover:bg-[var(--status-awaiting)]/30"
      >
        Review
      </button>
    </div>
  );
}
