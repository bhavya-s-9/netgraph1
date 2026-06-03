// Shared topology canvas. Iter 8.3 (2026-06-01) — promoted from
// `ui/src/components/map/TopologyCanvas.tsx` so the Operator Console and
// (when sim chat re-targets) the Sim Console can both import from one
// place. Per F6.10/F6.11 + § Iter 8/Iter 9 in `00-iteration_status.md`.
//
// The sim copy at `ui/sim/src/components/canvas/TopologyCanvas.tsx`
// stays as the sim chat's local copy until they re-target their imports
// to this shared module. The operator-side now re-exports from here.
//
// Interaction semantics: drag, zoom, click → select, hover, pulse-ring
// on fault, dashflow animation, blast-radius highlight. The operator
// variant omits onContextMenu (no fault injection from operator UI).

import { useEffect, useMemo, useRef } from "react";
import CytoscapeComponent from "react-cytoscapejs";
import type {
  Core,
  ElementDefinition,
  EventObject,
  LayoutOptions,
  StylesheetStyle,
} from "cytoscape";

import type {
  CanvasDevice,
  CanvasLink,
  CanvasSite,
  ContextMenuTarget,
  FaultBadge,
  OperatorFaultBadge,
} from "./types";

const COSE_LAYOUT: LayoutOptions = {
  name: "cose",
  animate: "end",
  animationDuration: 600,
  randomize: false,
  nodeRepulsion: () => 12_000,
  idealEdgeLength: () => 80,
  edgeElasticity: () => 100,
  gravity: 0.25,
  numIter: 1200,
  fit: true,
  padding: 40,
} as unknown as LayoutOptions;

interface Props {
  devices: CanvasDevice[];
  links: CanvasLink[];
  sites: CanvasSite[];
  faults: FaultBadge[];
  highlightedDevices?: string[];
  selectedId?: string | null;
  onSelectDevice?: (d: CanvasDevice) => void;
  onSelectLink?: (l: CanvasLink) => void;
  onContextMenu?: (target: ContextMenuTarget) => void;
  onHoverDevice?: (
    d: CanvasDevice | null,
    anchor: { x: number; y: number } | null,
  ) => void;
}

// Equirectangular (flat-Earth) projection — acceptable for a fleet spanning
// a few thousand km; Mercator correction would be < 5% error at these scales.
function project(lat: number, lon: number): { x: number; y: number } {
  return { x: lon * 18, y: -lat * 18 };
}

function siteOffset(index: number, fanCount: number): { dx: number; dy: number } {
  if (fanCount <= 1) return { dx: 0, dy: 0 };
  const radius = 40 + Math.min(fanCount, 14) * 4;
  const angle = (index / fanCount) * 2 * Math.PI;
  return { dx: Math.cos(angle) * radius, dy: Math.sin(angle) * radius };
}

function buildElements(
  devices: CanvasDevice[],
  links: CanvasLink[],
  sites: CanvasSite[],
  faultsByDevice: Map<string, FaultBadge>,
  highlighted: Set<string>,
): ElementDefinition[] {
  const sitesById = new Map(sites.map((s) => [s.id, s]));
  const bySite = new Map<string, CanvasDevice[]>();
  for (const d of devices) {
    const k = d.site ?? "_unsited";
    const list = bySite.get(k) ?? [];
    list.push(d);
    bySite.set(k, list);
  }

  const elements: ElementDefinition[] = [];
  for (const [siteId, ds] of bySite) {
    const site = sitesById.get(siteId);
    const base = site ? project(site.lat, site.lon) : { x: 0, y: 0 };
    ds.forEach((d, i) => {
      const off = siteOffset(i, ds.length);
      const fault = faultsByDevice.get(d.hostname);
      elements.push({
        group: "nodes",
        data: {
          id: d.hostname,
          label: d.hostname,
          vendor: d.vendor,
          role: d.role,
          site: d.site ?? "",
          oper_status: d.oper_status,
          fault_severity: fault?.severity ?? null,
          highlighted: highlighted.has(d.hostname),
        },
        position: { x: base.x + off.dx, y: base.y + off.dy },
      });
    });
  }
  const edgeIds = new Set<string>();
  for (const l of links) {
    const id = `${l.device_a}__${l.device_b}`;
    if (edgeIds.has(id)) continue;
    edgeIds.add(id);
    elements.push({
      group: "edges",
      data: {
        id,
        source: l.device_a,
        target: l.device_b,
        link_type: l.link_type,
        bandwidth_gbps: l.bandwidth_gbps,
      },
    });
  }
  return elements;
}

function cssVar(name: string, fallback: string): string {
  if (typeof window === "undefined") return fallback;
  const v = window
    .getComputedStyle(document.documentElement)
    .getPropertyValue(name)
    .trim();
  return v || fallback;
}

function vendorColour(vendor: string): string {
  const key = `--vendor-${vendor.replaceAll("_", "-")}`;
  return cssVar(key, cssVar("--vendor-unknown", "#8a93a3"));
}

const BASE_STYLE: StylesheetStyle[] = [
  {
    selector: "node",
    style: {
      "background-color": "#1a1f2e",
      "border-color": "#8a93a3",
      "border-width": 2,
      label: "data(label)",
      color: "#e8eef5",
      "font-size": 8,
      "text-valign": "bottom",
      "text-margin-y": 6,
      "text-outline-color": "#0b1020",
      "text-outline-width": 2,
      width: 18,
      height: 18,
    },
  },
  {
    selector: "node[oper_status = 'DOWN']",
    style: { "background-color": "#d4263e", "border-color": "#d4263e" },
  },
  {
    selector: "node[oper_status = 'DEGRADED']",
    style: { "background-color": "#f56600", "border-color": "#f56600" },
  },
  {
    selector: "node[fault_severity = 'critical']",
    style: {
      "border-color": "#d4263e",
      "border-width": 4,
      "overlay-color": "#d4263e",
      "overlay-padding": 8,
      "overlay-opacity": 0.4,
    },
  },
  {
    selector: "node[fault_severity = 'high']",
    style: {
      "border-color": "#f56600",
      "border-width": 4,
      "overlay-color": "#f56600",
      "overlay-padding": 8,
      "overlay-opacity": 0.4,
    },
  },
  {
    selector: "node[fault_severity = 'medium']",
    style: {
      "border-color": "#f5b400",
      "border-width": 4,
      "overlay-color": "#f5b400",
      "overlay-padding": 8,
      "overlay-opacity": 0.4,
    },
  },
  {
    selector: "node[?highlighted]",
    style: {
      "border-color": "#f5b400",
      "border-width": 3,
      "overlay-color": "#f5b400",
      "overlay-padding": 6,
      "overlay-opacity": 0.25,
    },
  },
  {
    selector: "node:selected",
    style: {
      "border-color": "#0066cc",
      "border-width": 5,
      "overlay-color": "#0066cc",
      "overlay-padding": 10,
      "overlay-opacity": 0.3,
    },
  },
  {
    selector: "edge",
    style: {
      width: 1.4,
      "line-color": "#3a4254",
      "curve-style": "straight",
      "line-style": "dashed",
      "line-dash-pattern": [6, 4],
      opacity: 0.7,
    },
  },
  {
    selector: "edge[link_type = 'backbone']",
    style: { "line-color": "#5d6a82", width: 2.5 },
  },
  {
    selector: "edge[link_type *= '5g']",
    style: { "line-color": "#4287f5" },
  },
  {
    selector: "edge.blast",
    style: { width: 3, "line-color": "#f5b400", opacity: 1 },
  },
];

export default function TopologyCanvas({
  devices,
  links,
  sites,
  faults,
  highlightedDevices,
  selectedId,
  onSelectDevice,
  onSelectLink,
  onContextMenu,
  onHoverDevice,
}: Props) {
  const cyRef = useRef<Core | null>(null);
  const layoutDeviceCountRef = useRef(-1);

  // H14: Destroy Cytoscape instance on unmount to prevent memory leak.
  useEffect(() => {
    return () => {
      if (cyRef.current) {
        cyRef.current.destroy();
        cyRef.current = null;
      }
    };
  }, []);

  const deviceMap = useMemo(
    () => new Map(devices.map((d) => [d.hostname, d])),
    [devices],
  );
  const linkMap = useMemo(
    () => new Map(links.map((l) => [`${l.device_a}__${l.device_b}`, l])),
    [links],
  );
  const faultMap = useMemo(() => {
    const m = new Map<string, FaultBadge>();
    for (const f of faults) m.set(f.primary_device, f);
    return m;
  }, [faults]);
  const highlighted = useMemo(
    () => new Set(highlightedDevices ?? []),
    [highlightedDevices],
  );

  const elements = useMemo(
    () => buildElements(devices, links, sites, faultMap, highlighted),
    [devices, links, sites, faultMap, highlighted],
  );

  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.batch(() => {
      cy.nodes().forEach((n) => {
        const vendor = (n.data("vendor") as string) ?? "unknown";
        const colour = vendorColour(vendor);
        if (!n.data("fault_severity") && n.data("oper_status") === "UP") {
          n.style("background-color", colour);
          n.style("border-color", colour);
        }
      });
    });
  }, [elements]);

  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;

    const handleTap = (ev: EventObject) => {
      const t = ev.target;
      if (t === cy) return;
      if (t.isNode()) {
        const d = deviceMap.get(t.id());
        if (d && onSelectDevice) onSelectDevice(d);
      } else if (t.isEdge()) {
        const l = linkMap.get(t.id());
        if (l && onSelectLink) onSelectLink(l);
      }
    };

    const handleCtx = (ev: EventObject) => {
      ev.preventDefault?.();
      const t = ev.target;
      const pos = ev.originalEvent as MouseEvent | undefined;
      const screenX = pos?.clientX ?? 0;
      const screenY = pos?.clientY ?? 0;
      if (t === cy || !onContextMenu) return;
      if (t.isNode()) {
        const d = deviceMap.get(t.id());
        if (d) onContextMenu({ kind: "device", id: d.hostname, device: d, screenX, screenY });
      } else if (t.isEdge()) {
        const l = linkMap.get(t.id());
        if (l) onContextMenu({ kind: "link", id: t.id(), link: l, screenX, screenY });
      }
    };

    const handleHover = (ev: EventObject) => {
      const d = deviceMap.get(ev.target.id());
      if (!d || !onHoverDevice) return;
      const pos = ev.originalEvent as MouseEvent | undefined;
      onHoverDevice(d, pos ? { x: pos.clientX, y: pos.clientY } : null);
    };

    const handleHoverEnd = () => {
      if (onHoverDevice) onHoverDevice(null, null);
    };

    cy.on("tap", handleTap);
    cy.on("cxttap", handleCtx);
    cy.on("mouseover", "node", handleHover);
    cy.on("mouseout", "node", handleHoverEnd);

    return () => {
      cy.off("tap", handleTap);
      cy.off("cxttap", handleCtx);
      cy.off("mouseover", "node", handleHover);
      cy.off("mouseout", "node", handleHoverEnd);
    };
  }, [deviceMap, linkMap, onContextMenu, onHoverDevice, onSelectDevice, onSelectLink]);

  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.elements().unselect();
    if (selectedId) {
      const el = cy.getElementById(selectedId);
      if (el.length > 0) el.select();
    }
  }, [selectedId]);

  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;
    let toggle = false;
    const tick = () => {
      toggle = !toggle;
      const pad = toggle ? 12 : 6;
      const op = toggle ? 0.25 : 0.5;
      cy.batch(() => {
        cy.nodes("[fault_severity]").forEach((n) => {
          n.style("overlay-padding", pad);
          n.style("overlay-opacity", op);
        });
      });
    };
    const id = window.setInterval(tick, 700);
    return () => window.clearInterval(id);
  }, []);

  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;
    let offset = 0;
    let raf = 0;
    let last = performance.now();
    const FRAME_INTERVAL_MS = 100; // ~10 fps keeps dash animation smooth without hammering the GPU
    const tick = (now: number) => {
      raf = window.requestAnimationFrame(tick);
      if (now - last < FRAME_INTERVAL_MS) return;
      const dt = (now - last) / 1000;
      last = now;
      offset = (offset + dt * 25) % 1000;
      cy.batch(() => {
        cy.edges().forEach((e, i) => {
          const dir = i % 2 === 0 ? -1 : 1;
          e.style("line-dash-offset", offset * dir);
        });
      });
    };
    raf = window.requestAnimationFrame(tick);
    return () => window.cancelAnimationFrame(raf);
  }, [elements]);

  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.batch(() => {
      cy.edges().removeClass("blast");
      if (highlighted.size === 0) return;
      cy.edges().forEach((e) => {
        if (highlighted.has(e.source().id()) && highlighted.has(e.target().id())) {
          e.addClass("blast");
        }
      });
    });
  }, [highlighted]);

  // H13: Run expensive cose layout only when the device count changes
  // (structural topology change), not on every 30s status-only poll.
  useEffect(() => {
    const cy = cyRef.current;
    if (!cy || cy.nodes().length === 0) return;
    if (devices.length === layoutDeviceCountRef.current) return;
    layoutDeviceCountRef.current = devices.length;
    cy.layout(COSE_LAYOUT).run();
  }, [elements, devices.length]);

  return (
    <CytoscapeComponent
      elements={elements}
      style={{ width: "100%", height: "100%" }}
      stylesheet={BASE_STYLE}
      layout={{ name: "preset" } as LayoutOptions}
      minZoom={0.15}
      maxZoom={4}
      wheelSensitivity={0.25}
      cy={(cy) => {
        cyRef.current = cy;
      }}
    />
  );
}
