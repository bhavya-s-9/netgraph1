// Sim Console WebSocket client.
//
// Only `/sim/internal-truth/stream` is implemented on the backend today
// (src/sim/internal_truth.py). It emits `fault.injected`, `fault.cleared`,
// and `alarm.emitted` frames. Auth is via `?key=<INTER_SERVICE_KEY>` query
// param. The telemetry-tail WS promised in 08-design_plan.md § Sim Console
// › 3. Telemetry tab does NOT exist yet — Telemetry tab polls instead.
//
// VITE_INTER_SERVICE_KEY is sourced from .env. In dev with no key set the
// stream simply fails to connect; UI degrades to polling.

import ReconnectingWebSocket from "reconnecting-websocket";
import type { ErrorEvent as RwsErrorEvent } from "reconnecting-websocket/dist/events";

export const SIM_WS_BASE = "ws://127.0.0.1:8001";

export interface SimEvent<T = unknown> {
  event: string;
  ts: string;
  data?: T;
  // Internal-truth events also carry these top-level fields per
  // InternalTruthEvent.to_json() in src/sim/internal_truth.py:
  fault_id?: string;
  primary_device?: string;
  primary_interface?: string | null;
  alarm_type?: string | null;
  primacy?: number | null;
  cleared_by?: string | null;
  // Iter 9.4 — snapshot frames sent right after WS accept carry this
  // flag so consumers can tell the initial replay apart from new live
  // events (e.g. skip toast notifications, badge animations).
  _replay?: boolean;
}

export type UnsubscribeFn = () => void;

// Dev-only fallback: when `VITE_INTER_SERVICE_KEY` is unset we used
// to send `?key=` (empty value), and the backend rejected the
// handshake with code 4401 — leaving the Sim Console silently stuck on
// the loading screen. Mirroring the operator-side default keeps dev
// usable without forcing every contributor to write a .env file.
const DEV_INTER_SERVICE_KEY = "local-dev-shared-key";

function interServiceKey(): string {
  const fromEnv = import.meta.env.VITE_INTER_SERVICE_KEY;
  if (typeof fromEnv === "string" && fromEnv.length > 0) return fromEnv;
  return import.meta.env.DEV ? DEV_INTER_SERVICE_KEY : "";
}

export function subscribeInternalTruth(
  onEvent: (e: SimEvent) => void,
  onError?: (err: RwsErrorEvent) => void,
  onOpen?: () => void,
): UnsubscribeFn {
  const key = interServiceKey();
  const url = `${SIM_WS_BASE}/sim/internal-truth/stream${key ? `?key=${encodeURIComponent(key)}` : ""}`;
  const sock = new ReconnectingWebSocket(url, [], {
    connectionTimeout: 4000,
    maxRetries: Infinity,
    maxReconnectionDelay: 8000,
    debug: false,
  });
  sock.addEventListener("message", (ev) => {
    try {
      onEvent(JSON.parse(ev.data) as SimEvent);
    } catch {
      // ignore non-JSON frames
    }
  });
  if (onError) sock.addEventListener("error", onError);
  if (onOpen) sock.addEventListener("open", onOpen);
  return () => sock.close();
}

// Generic helper retained for forward compatibility with future WS paths.
// Today only the internal-truth path is reachable; other paths will 404.
export function subscribe(
  path: string,
  onEvent: (e: SimEvent) => void,
): UnsubscribeFn {
  const sock = new ReconnectingWebSocket(`${SIM_WS_BASE}${path}`, [], {
    connectionTimeout: 4000,
    maxRetries: Infinity,
    debug: false,
  });
  sock.addEventListener("message", (ev) => {
    try {
      onEvent(JSON.parse(ev.data) as SimEvent);
    } catch {
      // ignore non-JSON frames
    }
  });
  return () => sock.close();
}
