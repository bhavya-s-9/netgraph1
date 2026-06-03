// Topology canvas — the centrepiece of the Sim Console.
//
// Round-4 rebuild: physics-based force-directed layout (Cytoscape `cose`),
// per-vendor node colouring with glow, animated dash-flow on every edge
// (the "data packets in transit" cue), pulse ring on active-fault nodes,
// blast-radius highlight on hover (computed from the local link graph plus
// the /bss/services/affected-by endpoint).
//
// Interaction matrix:
//   * Drag node      → physics drag, neighbours sway via cose simulation
//   * Wheel          → zoom
//   * Click + drag   → pan
//   * Hover device   → blast radius highlights + floating info card
//   * Click device   → onSelectDevice (parent opens side panel)
//   * Right-click    → onContextMenu (parent opens Inject menu)
//
// Designed to be portable to `ui/shared/` once the layout-divergence
// reconcile lands. Imports nothing from operator-side packages.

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
} from "./types";

interface Props {
  devices: CanvasDevice[];
  links: CanvasLink[];
  sites: CanvasSite[];
  faults: FaultBadge[];
  highlightedDevices?: string[];          // blast-radius set, controlled externally
  selectedId?: string | null;
  onSelectDevice?: (d: CanvasDevice) => void;
  onContextMenu?: (target: ContextMenuTarget) => void;
  onHoverDevice?: (d: CanvasDevice | null, anchor: { x: number; y: number } | null) => void;
}

// Equirectangular projection from lat/lon for the initial seed positions.
// The physics layout uses these as starting points and then relaxes the
// graph, so geography drives the rough shape without being a straitjacket.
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
    const list = bySite.get(d.site) ?? [];
    list.push(d);
    bySite.set(d.site, list);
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
          site: d.site,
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

// Reads a CSS variable from <html>. Falls back gracefully if the var is
// missing (tailwind tests sometimes inject without the theme.css). Used so
// the canvas stays in sync with the live theme tokens — including the
// light-mode swap.
function cssVar(name: string, fallback: string): string {
  if (typeof window === "undefined") return fallback;
  const v = window.getComputedStyle(document.documentElement).getPropertyValue(name).trim();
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
    style: { "background-color": "#ef4565", "border-color": "#ef4565" },
  },
  {
    selector: "node[oper_status = 'DEGRADED']",
    style: { "background-color": "#f56600", "border-color": "#f56600" },
  },
  {
    selector: "node[fault_severity = 'critical']",
    style: {
      "border-color": "#ef4565",
      "border-width": 4,
      "overlay-color": "#ef4565",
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
      "border-color": "#f08a2c",
      "border-width": 5,
      "overlay-color": "#f08a2c",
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
    style: {
      width: 3,
      "line-color": "#f5b400",
      opacity: 1,
    },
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
  const deviceMap = useMemo(() => new Map(devices.map((d) => [d.hostname, d])), [devices]);
  const linkMap = useMemo(
    () => new Map(links.map((l) => [`${l.device_a}__${l.device_b}`, l])),
    [links],
  );
  const faultMap = useMemo(() => {
    const m = new Map<string, FaultBadge>();
    for (const f of faults) m.set(f.primary_device, f);
    return m;
  }, [faults]);
  const highlighted = useMemo(() => new Set(highlightedDevices ?? []), [highlightedDevices]);

  const elements = useMemo(
    () => buildElements(devices, links, sites, faultMap, highlighted),
    [devices, links, sites, faultMap, highlighted],
  );

  // Apply per-vendor colouring once cytoscape mounts — easier than encoding
  // every vendor in the static stylesheet.
  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.batch(() => {
      cy.nodes().forEach((n) => {
        const vendor = (n.data("vendor") as string) ?? "unknown";
        const colour = vendorColour(vendor);
        // Don't stomp fault/oper-status colours.
        if (!n.data("fault_severity") && n.data("oper_status") === "UP") {
          n.style("background-color", colour);
          n.style("border-color", colour);
        }
      });
    });
  }, [elements]);

  // Event handlers — tap (click), context (right-click), hover.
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
      if (t === cy) return;
      if (t.isNode()) {
        const d = deviceMap.get(t.id());
        if (d && onContextMenu) {
          onContextMenu({ kind: "device", id: d.hostname, device: d, screenX, screenY });
        }
      } else if (t.isEdge()) {
        const l = linkMap.get(t.id());
        if (l && onContextMenu) {
          onContextMenu({ kind: "link", id: t.id(), link: l, screenX, screenY });
        }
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

  // Selection ring sync.
  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.elements().unselect();
    if (selectedId) {
      const el = cy.getElementById(selectedId);
      if (el.length > 0) el.select();
    }
  }, [selectedId]);

  // Pulse ring on fault-state nodes. Suspended when the tab is hidden
  // to avoid waking the GPU for invisible work.
  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;
    let toggle = false;
    let id: ReturnType<typeof window.setInterval> | null = null;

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

    function onVisibility() {
      if (document.visibilityState === "hidden") {
        if (id !== null) { window.clearInterval(id); id = null; }
      } else {
        if (id === null) id = window.setInterval(tick, 700);
      }
    }

    id = window.setInterval(tick, 700);
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      if (id !== null) window.clearInterval(id);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, []);

  // Animated data-packet flow — slide line-dash-offset on every edge once
  // per frame. This is the "packets in transit" visual cue. Direction
  // alternates per edge so the graph doesn't look uniformly one-way.
  //
  // Skip the animation entirely above ~1000 edges: at 4700+ edges the
  // per-frame style writes (one per edge, every rAF) freeze the browser.
  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;
    if (links.length > 1000) return;
    let offset = 0;
    let raf = 0;
    let last = performance.now();
    const tick = (now: number) => {
      const dt = (now - last) / 1000;
      last = now;
      offset = (offset + dt * 25) % 1000;
      cy.batch(() => {
        cy.edges().forEach((e, i) => {
          const dir = i % 2 === 0 ? -1 : 1;
          e.style("line-dash-offset", offset * dir);
        });
      });
      raf = window.requestAnimationFrame(tick);
    };
    raf = window.requestAnimationFrame(tick);
    return () => window.cancelAnimationFrame(raf);
  }, [elements, links.length]);

  // Blast-radius edge highlight follows the highlighted-node set.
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

  return (
    <CytoscapeComponent
      elements={elements}
      style={{ width: "100%", height: "100%" }}
      stylesheet={BASE_STYLE}
      // Layout: cose physics is O(n²) per iteration × 1200 iterations —
      // freezes the browser above ~500 nodes. Switch to `preset` (uses
      // the lat/lon positions already baked into every node's `position`
      // field by buildElements) for large topologies. Small topologies
      // still get the spring-settled look.
      layout={(devices.length > 500
        ? { name: "preset", fit: true, padding: 40 }
        : {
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
          }) as unknown as LayoutOptions}
      minZoom={0.15}
      maxZoom={4}
      wheelSensitivity={0.25}
      cy={(cy) => {
        cyRef.current = cy;
      }}
    />
  );
}

