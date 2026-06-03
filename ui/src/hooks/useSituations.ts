// Situations fetcher + poller. Iter 3 backend live (HTTP). WS at
// /situations/stream requires inter-service key auth (see
// src/ingest/routes/situations.py:85); UI cookie-auth wiring lands later
// in Iter 8 — until then, 5s HTTP poll.
//
// Uses TanStack Query so multiple consumers (ApprovalBanner + OperationsPage
// + DiagnosticsPage) share a single in-flight request rather than each
// spawning an independent poller.

import { useQuery, useQueryClient } from "@tanstack/react-query";

import { ingestAPI } from "../lib/api";
import type { Situation, SituationFilters } from "../lib/types";

export interface SituationsState {
  situations: Situation[];
  loading: boolean;
  error: Error | null;
  refresh: () => void;
}

const POLL_MS = 5000;

export function useSituations(filters: SituationFilters = {}): SituationsState {
  const queryClient = useQueryClient();
  const queryKey = ["situations", filters.limit, filters.statuses?.join(",")];

  const { data, isLoading, error } = useQuery({
    queryKey,
    queryFn: () => ingestAPI.listSituations(filters),
    refetchInterval: (query) => (query.state.error ? POLL_MS * 4 : POLL_MS),
  });

  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey });
  };

  return {
    situations: data ?? [],
    loading: isLoading,
    error: (error as Error | null) ?? null,
    refresh,
  };
}
