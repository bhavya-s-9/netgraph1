// Zustand store for active faults. **WebSocket-only** by direction —
// no HTTP fallback. Driven entirely by /sim/internal-truth/stream frames
// (`fault.injected`, `fault.cleared`). This is the Sim Console's sole
// view of ground-truth fault state; the operator-side REST endpoint
// `/sim/faults/active` is deliberately not called here.
//
// Snapshot on connect: the backend sends a `fault.injected` frame for each
// active fault immediately after the WS opens, so the UI recovers full state
// without a page refresh. The `markReady()` call is wired to `onOpen` so the
// store transitions to ready as soon as the connection is established,
// regardless of whether any fault frames arrive.

import { useEffect } from "react";
import { create } from "zustand";

import type { ActiveFault } from "./api";
import { subscribeInternalTruth, type SimEvent } from "./ws";

interface ActiveFaultsState {
  faults: ActiveFault[];
  ready: boolean;
  upsertInjected: (e: SimEvent) => void;
  removeCleared: (e: SimEvent) => void;
  markReady: () => void;
}

export const useActiveFaultsStore = create<ActiveFaultsState>((set) => ({
  faults: [],
  ready: false,
  markReady: () => set({ ready: true }),
  upsertInjected: (e) =>
    set((prev) => {
      if (!e.fault_id || !e.primary_device) return prev;
      // Iter 9 multi-fault: a single device can carry several
      // concurrent faults. Dedupe key is (primary_device, fault_id) —
      // the prior (primary_device-only) key dropped every existing
      // fault on a device whenever a new one was injected, silently
      // making the Active Faults panel under-report by N-1.
      const without = prev.faults.filter(
        (f) => !(f.primary_device === e.primary_device && f.fault_id === e.fault_id),
      );
      return {
        ready: true,
        faults: [
          {
            fault_id: e.fault_id,
            primary_device: e.primary_device,
            primary_interface: e.primary_interface ?? null,
            injected_at: e.ts,
            cascade_scheduled: 0,
          },
          ...without,
        ],
      };
    }),
  removeCleared: (e) =>
    set((prev) => ({
      ready: true,
      faults: prev.faults.filter(
        (f) =>
          // If the backend named a fault_id, clear only that one;
          // otherwise (clear-all on device) drop every row for the
          // device.
          e.fault_id
            ? !(f.primary_device === e.primary_device && f.fault_id === e.fault_id)
            : f.primary_device !== e.primary_device,
      ),
    })),
}));

export function useActiveFaultsLive() {
  const faults = useActiveFaultsStore((s) => s.faults);
  const ready = useActiveFaultsStore((s) => s.ready);
  const markReady = useActiveFaultsStore((s) => s.markReady);
  const upsertInjected = useActiveFaultsStore((s) => s.upsertInjected);
  const removeCleared = useActiveFaultsStore((s) => s.removeCleared);

  useEffect(() => {
    const unsub = subscribeInternalTruth(
      (e) => {
        if (e.event === "fault.injected") upsertInjected(e);
        else if (e.event === "fault.cleared") removeCleared(e);
      },
      undefined,
      // Mark ready as soon as the socket opens so the UI doesn't stay
      // in a perpetual loading state when there are no active faults.
      markReady,
    );
    return unsub;
  }, [markReady, removeCleared, upsertInjected]);

  return { faults, ready };
}
