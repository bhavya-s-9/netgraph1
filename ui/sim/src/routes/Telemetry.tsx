// Telemetry tab. Per docs_netgraph/08-design_plan.md § Sim Console
// › 3. Telemetry tab: live tails of syslog, SNMP traps, gNMI updates.
//
// CONTRADICTION: the backend has emitters
// (src/sim/telemetry/{syslog,snmp,gnmi}_emitter.py) but does NOT yet expose
// an HTTP/WS read endpoint for the UI to tail. Iter 3 wires sim→ingest
// POST; until that lands here, this tab subscribes to the
// /sim/internal-truth/stream alarm.emitted frames as a proxy view of what
// gets emitted. Real per-protocol tails ship when the backend exposes them.

import { useEffect, useMemo, useRef, useState } from "react";
import { useVirtualizer } from "@tanstack/react-virtual";

import type { SimEvent } from "../lib/ws";
import { subscribeInternalTruth } from "../lib/ws";

interface Frame {
  ts: string;
  event: string;
  fault_id?: string;
  primary_device?: string;
  primary_interface?: string | null;
  alarm_type?: string | null;
}

const MAX_FRAMES = 5_000;
const ROW_HEIGHT = 26;

export default function Telemetry() {
  const [frames, setFrames] = useState<Frame[]>([]);
  const [paused, setPaused] = useState(false);
  const pausedRef = useRef(false);
  const [filterDevice, setFilterDevice] = useState("");
  const [connected, setConnected] = useState(false);
  const scrollRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => { pausedRef.current = paused; }, [paused]);

  useEffect(() => {
    let connectedFlag = false;
    const unsub = subscribeInternalTruth(
      (e: SimEvent) => {
        connectedFlag = true;
        // Replay frames are the snapshot delivered on connect — they
        // represent past state, not new live events, so we skip them
        // in the telemetry stream to avoid a spurious burst on reload.
        if (e._replay) return;
        setConnected(true);
        if (pausedRef.current) return;
        setFrames((prev) => {
          const next: Frame = {
            ts: e.ts,
            event: e.event,
            fault_id: e.fault_id,
            primary_device: e.primary_device,
            primary_interface: e.primary_interface,
            alarm_type: e.alarm_type,
          };
          // Pre-cap prev before prepending to avoid building a MAX+1 array.
          const capped = prev.length >= MAX_FRAMES ? prev.slice(0, MAX_FRAMES - 1) : prev;
          return [next, ...capped];
        });
      },
      () => {
        if (!connectedFlag) setConnected(false);
      },
    );
    return unsub;
  }, []);

  const filtered = useMemo(
    () => filterDevice
      ? frames.filter((f) => f.primary_device?.toLowerCase().includes(filterDevice.toLowerCase()))
      : frames,
    [frames, filterDevice],
  );

  const virtualizer = useVirtualizer({
    count: filtered.length,
    getScrollElement: () => scrollRef.current,
    estimateSize: () => ROW_HEIGHT,
    overscan: 10,
  });

  return (
    <div className="flex flex-col gap-3 h-full">
      <header>
        <h1 className="text-2xl font-semibold">Telemetry</h1>
        <p className="text-xs" style={{ color: "var(--text-muted)" }}>
          Proxy view via <code>/sim/internal-truth/stream</code> — true syslog / SNMP / gNMI tails
          land when the sim exposes per-protocol read endpoints (tracked as Iter 9 open contradiction).
        </p>
      </header>

      <div className="flex items-center gap-2 text-sm">
        <span
          className="inline-block w-2 h-2 rounded-full"
          style={{ background: connected ? "var(--fault-cleared)" : "var(--severity-medium)" }}
        />
        <span style={{ color: "var(--text-muted)" }}>
          {connected ? "stream live" : "no stream (set VITE_INTER_SERVICE_KEY)"}
        </span>
        <input
          value={filterDevice}
          onChange={(e) => setFilterDevice(e.target.value)}
          placeholder="filter by device"
          className="ml-4 rounded px-2 py-1 text-xs font-mono"
          style={{ background: "var(--bg-tertiary)", color: "var(--text-primary)" }}
        />
        <button
          type="button"
          onClick={() => setPaused((p) => !p)}
          className="px-2 py-1 text-xs rounded"
          style={{ border: "1px solid var(--bg-tertiary)", color: "var(--text-primary)" }}
        >
          {paused ? "Resume" : "Pause"}
        </button>
        <button
          type="button"
          onClick={() => setFrames([])}
          className="px-2 py-1 text-xs rounded"
          style={{ border: "1px solid var(--bg-tertiary)", color: "var(--text-primary)" }}
        >
          Clear
        </button>
        <span className="ml-auto text-xs" style={{ color: "var(--text-muted)" }}>
          {filtered.length} / {frames.length} frames
        </span>
      </div>

      <div
        className="flex-1 rounded border font-mono text-xs flex flex-col"
        style={{ background: "var(--bg-primary)", borderColor: "var(--bg-tertiary)" }}
      >
        {filtered.length === 0 ? (
          <div className="p-4" style={{ color: "var(--text-muted)" }}>
            no frames yet — inject a fault to generate alarms
          </div>
        ) : (
          <>
            <div
              className="grid sticky top-0 z-10"
              style={{
                background: "var(--bg-secondary)",
                color: "var(--text-muted)",
                gridTemplateColumns: "80px 130px 1fr 1fr 1fr",
                borderBottom: "1px solid var(--bg-tertiary)",
              }}
            >
              <div className="px-2 py-1">ts</div>
              <div className="px-2 py-1">event</div>
              <div className="px-2 py-1">device</div>
              <div className="px-2 py-1">interface</div>
              <div className="px-2 py-1">alarm / fault</div>
            </div>
            <div ref={scrollRef} className="flex-1 overflow-auto">
              <div style={{ height: virtualizer.getTotalSize(), position: "relative" }}>
                {virtualizer.getVirtualItems().map((vi) => {
                  const f = filtered[vi.index];
                  return (
                    <div
                      key={vi.key}
                      className="grid border-t"
                      style={{
                        position: "absolute",
                        top: 0,
                        left: 0,
                        right: 0,
                        height: vi.size,
                        transform: `translateY(${vi.start}px)`,
                        gridTemplateColumns: "80px 130px 1fr 1fr 1fr",
                        borderColor: "var(--bg-tertiary)",
                      }}
                    >
                      <div className="px-2 py-1">{f.ts.slice(11, 19)}</div>
                      <div className="px-2 py-1">{f.event}</div>
                      <div className="px-2 py-1">{f.primary_device ?? ""}</div>
                      <div className="px-2 py-1">{f.primary_interface ?? ""}</div>
                      <div className="px-2 py-1">{f.alarm_type ?? f.fault_id ?? ""}</div>
                    </div>
                  );
                })}
              </div>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
