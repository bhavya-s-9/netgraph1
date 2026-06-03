// Topology fetcher for the Map tab. Iter 4 twin backend is live
// (src/twin/routes/topology.py). The aggregate-links endpoint does
// not exist yet — we fan-out `/topology/device/{hostname}` per device
// and dedupe (a,b) pairs client-side. Polls every 30s.
//
// WS `/twin/events` exists (twin.state_changed) but is gated by
// `?key=<INTER_SERVICE_KEY>`. The operator UI uses cookie auth, so
// connecting today closes 4401. Mirroring the Operations tab pattern:
// HTTP poll until inter-service-key wiring lands. WS hookup is a
// follow-up TODO inside `subscribeTopologyEvents` below.

import { useCallback, useEffect, useRef, useState } from "react";

import { twinAPI } from "../lib/api";
import type { Device, Link, Site } from "../lib/types";

export interface TopologyState {
  devices: Device[];
  links: Link[];
  sites: Site[];
  loading: boolean;
  error: Error | null;
  refresh: () => void;
}

const POLL_MS = 30_000;

function dedupeLinks(rows: Link[]): Link[] {
  const seen = new Map<string, Link>();
  for (const l of rows) {
    const key =
      l.device_a < l.device_b
        ? `${l.device_a}__${l.device_b}`
        : `${l.device_b}__${l.device_a}`;
    if (!seen.has(key)) seen.set(key, l);
  }
  return Array.from(seen.values());
}

/** Drop edges whose endpoints aren't both in the device set.
 *  Without this, Cytoscape throws "Can not create edge ... with
 *  nonexistent target" the moment any device is missing from the
 *  node list — which happens any time the API limit is below the
 *  fleet size or a per-device fetch 500s. */
function filterDanglingEdges(
  rows: Link[],
  hostnames: Set<string>,
): Link[] {
  return rows.filter(
    (l) => hostnames.has(l.device_a) && hostnames.has(l.device_b),
  );
}

export function useTopology(): TopologyState {
  const [devices, setDevices] = useState<Device[]>([]);
  const [links, setLinks] = useState<Link[]>([]);
  const [sites, setSites] = useState<Site[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<Error | null>(null);
  const [tick, setTick] = useState(0);
  const errorCountRef = useRef(0);

  const refresh = useCallback(() => setTick((n) => n + 1), []);

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    setLoading(true);
    (async () => {
      try {
        // Fleet is ~2,119 devices today; raised cap to 5,000 so the
        // node list covers every hostname any edge may reference.
        const [devs, sts] = await Promise.all([
          twinAPI.listDevices(5000, signal),
          twinAPI.listSites(signal),
        ]);
        if (signal.aborted) return;
        setDevices(devs);
        setSites(sts);
        const hostSet = new Set(devs.map((d) => d.hostname));
        // Cap per-device fan-out at a sensible parallelism so we don't
        // open 200 sockets at once. Run in chunks of 16.
        const out: Link[] = [];
        for (let i = 0; i < devs.length; i += 16) {
          const slice = devs.slice(i, i + 16);
          const linkBatches = await Promise.all(
            slice.map((d) =>
              twinAPI.deviceLinks(d.hostname, signal).catch(() => [] as Link[]),
            ),
          );
          for (const batch of linkBatches) out.push(...batch);
          if (signal.aborted) return;
        }
        if (signal.aborted) return;
        setLinks(filterDanglingEdges(dedupeLinks(out), hostSet));
        setError(null);
        errorCountRef.current = 0;
      } catch (e) {
        if (!signal.aborted) {
          errorCountRef.current += 1;
          setError(e as Error);
        }
      } finally {
        if (!signal.aborted) setLoading(false);
      }
    })();
    return () => {
      controller.abort();
    };
  }, [tick]);

  useEffect(() => {
    const backoffMs = Math.min(POLL_MS * (1 + errorCountRef.current), POLL_MS * 8);
    const id = window.setTimeout(refresh, backoffMs);
    return () => window.clearTimeout(id);
  }, [tick, refresh]);

  return { devices, links, sites, loading, error, refresh };
}
