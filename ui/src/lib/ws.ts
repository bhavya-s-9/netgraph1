// Reconnecting WebSocket multiplex.
// Iter 0 stub. Iter 8 wires per-process subscriptions per
// docs_netgraph/10-ui_component_contracts.md "WebSocket multiplex".

import ReconnectingWebSocket from "reconnecting-websocket";

export interface WSEvent<T = unknown> {
  event: string;
  ts: string;
  tenant_id: string;
  data: T;
}

export type UnsubscribeFn = () => void;

// subscribe — generic WS helper. Wired up in Iter 8 per
// docs_netgraph/10-ui_component_contracts.md "WebSocket multiplex".
// Not yet called; kept as the planned hook point.
export function subscribe(
  url: string,
  onEvent: (e: WSEvent) => void,
): UnsubscribeFn {
  const sock = new ReconnectingWebSocket(url, [], {
    connectionTimeout: 4000,
    maxRetries: Infinity,
    debug: false,
  });
  sock.addEventListener("message", (ev) => {
    try {
      onEvent(JSON.parse(ev.data) as WSEvent);
    } catch {
      // ignore non-JSON frames
    }
  });
  return () => sock.close();
}
