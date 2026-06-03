// Derives the pending-approval queue from the live /situations stream.
// Iter 6 backend marks a Situation `AWAITING_APPROVAL` once the
// Troubleshooting Agent has emitted a plan + safety checks pass; the
// HITL banner reads that filter.

import { useMemo } from "react";

import { useSituations } from "./useSituations";
import type { Situation } from "../lib/types";

export interface PendingApprovalsState {
  pending: Situation[];
  loading: boolean;
  error: Error | null;
}

export function usePendingApprovals(): PendingApprovalsState {
  const { situations, loading, error } = useSituations({ limit: 200 });
  const pending = useMemo(
    () => situations.filter((s) => s.status === "AWAITING_APPROVAL"),
    [situations],
  );
  return { pending, loading, error };
}
