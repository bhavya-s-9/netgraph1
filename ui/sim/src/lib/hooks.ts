// React Query hooks for the Sim Console. Centralised so routes stay thin.

import { useQuery } from "@tanstack/react-query";

import {
  getCustomers,
  getCustomerServices,
  getDevices,
  getFaultCatalogue,
  getLinks,
  getSimInfo,
  getSites,
} from "./api";
import { useActiveFaultsLive } from "./active_faults_store";

export function useSimInfo() {
  return useQuery({ queryKey: ["sim", "info"], queryFn: ({ signal }) => getSimInfo(signal), refetchInterval: 5_000 });
}

export function useFaultCatalogue() {
  return useQuery({
    queryKey: ["sim", "faults", "catalogue"],
    queryFn: ({ signal }) => getFaultCatalogue(signal),
    staleTime: 60_000,
  });
}

// Active faults are now sourced from the internal-truth WebSocket (sim-only,
// inter-service-key gated). No background polling; no REST exposure for
// downstream consumers. See lib/active_faults_store.ts. The return shape
// mimics a React Query result so existing callsites (`.data?.items`,
// `.data?.count`, `.isLoading`) continue to work.
export function useActiveFaults() {
  const { faults, ready } = useActiveFaultsLive();
  return {
    data: { count: faults.length, items: faults },
    isLoading: !ready,
    error: null,
  };
}

export function useSites() {
  return useQuery({ queryKey: ["sim", "sites"], queryFn: ({ signal }) => getSites(signal), staleTime: 5 * 60_000 });
}

export function useDevices(params: { site?: string; role?: string; vendor?: string; limit?: number } = {}) {
  return useQuery({
    queryKey: ["sim", "devices", params],
    queryFn: ({ signal }) => getDevices(params, signal),
    staleTime: 30_000,
  });
}

export function useLinks(params: { device?: string; link_type?: string; limit?: number } = {}) {
  return useQuery({
    queryKey: ["sim", "links", params],
    queryFn: ({ signal }) => getLinks(params, signal),
    staleTime: 30_000,
  });
}

export function useCustomers(params: { region?: string; sla_tier?: string; limit?: number } = {}) {
  return useQuery({
    queryKey: ["bss", "customers", params],
    queryFn: ({ signal }) => getCustomers(params, signal),
    staleTime: 30_000,
  });
}

export function useCustomerServices(customerId: string | null) {
  return useQuery({
    queryKey: ["bss", "customers", customerId, "services"],
    queryFn: ({ signal }) => getCustomerServices(customerId!, signal),
    enabled: !!customerId,
    staleTime: 30_000,
  });
}
