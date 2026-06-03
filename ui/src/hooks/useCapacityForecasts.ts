// Capacity forecasts come from the LIVE Iter 4 endpoint
// `GET /forecast/capacity?metric=&threshold=&top=`. Polls every 60s —
// the underlying historian window is hours, no need to re-query
// faster than that.

import { useQuery, useQueryClient } from "@tanstack/react-query";

import { twinAPI } from "../lib/api";
import type { CapacityForecast } from "../lib/types";

export interface CapacityForecastsState {
  forecasts: CapacityForecast[];
  loading: boolean;
  error: Error | null;
  refresh: () => void;
}

const POLL_MS = 60_000;

interface Args {
  metric?: string;
  threshold?: number;
  top?: number;
}

export function useCapacityForecasts(args: Args = {}): CapacityForecastsState {
  const queryClient = useQueryClient();
  const queryKey = ["capacity-forecasts", args.metric, args.threshold, args.top];

  const { data, isLoading, error } = useQuery({
    queryKey,
    queryFn: () => twinAPI.forecastCapacity(args),
    refetchInterval: POLL_MS,
  });

  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey });
  };

  return {
    forecasts: data ?? [],
    loading: isLoading,
    error: (error as Error | null) ?? null,
    refresh,
  };
}
