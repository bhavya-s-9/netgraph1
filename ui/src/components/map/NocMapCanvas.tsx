// NOC-grade map canvas.
//
// Design intent — what a network operator wants to see at a glance:
//   1. Devices are GROUPED BY SITE (Cytoscape compound parents) so the
//      operator scans by geography first, then drills into a site.
//   2. COLOR-CODED by role (P / PE / CE / 5G core / DC fabric / FW) so
//      "what kind of box just turned red" is a glance-level read.
//   3. STATUS via outer ring (UP = no ring, DEGRADED = amber, DOWN =
//      magenta + pulse) — separable from role color so faults pop.
//   4. HOVER → blast radius. 2-hop BFS, neighbours highlighted, the rest
//      of the topology dimmed to 12% opacity. Floating overlay shows
//      hit count + role mix + customer impact placeholder.
//   5. CLICK device → side panel + chat scope push.
//   6. CLICK site label → fit the viewport to that site.
//   7. Toolbar: search + fit + role-filter chips.
//
// Cytoscape primitives only — no extra layout plugins; uses the
// built-in `concentric` for top-level site placement + `grid` for
// devices inside each site. Fast on 2K nodes.

import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import CytoscapeComponent from "react-cytoscapejs";
import cytoscape, {
  type Core,
  type ElementDefinition,
  type EventObjectNode,
  type NodeSingular,
  type Stylesheet,
} from "cytoscape";

import type { Device, Link, Site } from "../../lib/types";

interface Props {
  devices: Device[];
  links: Link[];
  sites: Site[];
  selectedId: string | null;
  onSelectDevice: (host: string) => void;
}

// ---- Role palette -------------------------------------------------------
// Distinct, semantically meaningful colors. Picked to read at 50% zoom
// against the dark bg-secondary. Calmer than rainbow; same hue family
// for related roles (P/PE = blue band, 5G core = violet, DC = teal).

const ROLE_COLOR: Record<string, string> = {
  P:        "#06b6d4",  // cyan-500   — backbone P
  PE:       "#0ea5e9",  // sky-500    — provider edge
  CE:       "#7dd3fc",  // sky-300    — customer edge
  RR:       "#22d3ee",  // cyan-400   — route reflector
  AGG_SW:   "#a5b4fc",  // indigo-300 — aggregation switch
  ROADM:    "#fb923c",  // amber      — optical
  FW_VNF:   "#ef4444",  // red        — firewall
  SDWAN_EDGE:"#facc15", // yellow     — sdwan edge
  SDWAN_HUB:"#fbbf24",  // amber      — sdwan hub
  AMF:      "#a78bfa",  // violet-400 — 5G control
  SMF:      "#8b5cf6",  // violet-500
  UPF:      "#7c3aed",  // violet-600 — 5G user plane
  NRF:      "#c4b5fd",  // violet-300
  NSSF:     "#ddd6fe",  // violet-200
  PCF:      "#a78bfa",
  AUSF:     "#a78bfa",
  UDM:      "#a78bfa",
  UDR:      "#a78bfa",
  LEAF:     "#2dd4bf",  // teal-400   — DC leaf
  SPINE:    "#14b8a6",  // teal-500   — DC spine
};
const ROLE_DEFAULT = "#94a3b8"; // slate-400

// ---- Cytoscape stylesheet ----------------------------------------------

const STYLESHEET: Stylesheet[] = [
  {
    selector: "node",
    style: {
      "background-color": "data(color)" as unknown as string,
      "border-color": "data(borderColor)" as unknown as string,
      "border-width": "data(borderWidth)" as unknown as number,
      label: "data(label)" as unknown as string,
      "font-size": 9,
      "font-family": "'Geist Mono', ui-monospace, monospace",
      color: "#c4c4cc",
      "text-valign": "bottom",
      "text-halign": "center",
      "text-margin-y": 4,
      "min-zoomed-font-size": 8,
      width: "data(size)" as unknown as number,
      height: "data(size)" as unknown as number,
      "z-index": 10,
    },
  },
  {
    selector: "node[?parent]",
    style: {
      // Site compound parents — soft rounded rect, faint backdrop.
      "background-color": "#0d1322",
      "background-opacity": 0.45,
      "border-color": "#2a2a32",
      "border-width": 1,
      "border-style": "solid",
      shape: "round-rectangle",
      label: "data(label)" as unknown as string,
      "font-size": 12,
      "font-weight": 600,
      color: "#8a8a96",
      "text-valign": "top",
      "text-halign": "center",
      "text-margin-y": -6,
      padding: 16,
      "z-index": 1,
    },
  },
  {
    selector: "edge",
    style: {
      width: "data(width)" as unknown as number,
      "line-color": "data(color)" as unknown as string,
      "curve-style": "haystack",
      "haystack-radius": 0.4,
      opacity: 0.5,
      "z-index": 5,
    },
  },
  {
    selector: ".hover-root",
    style: {
      "border-color": "#06b6d4",
      "border-width": 3,
      "z-index": 100,
    },
  },
  {
    selector: ".hover-neighbor",
    style: {
      "border-color": "#7dd3fc",
      "border-width": 2,
      "z-index": 90,
    },
  },
  {
    selector: ".hover-edge",
    style: {
      "line-color": "#06b6d4",
      opacity: 0.95,
      width: 2,
      "z-index": 95,
    },
  },
  {
    selector: ".dim",
    style: { opacity: 0.12 },
  },
  {
    selector: ":selected",
    style: {
      "border-color": "#22d3ee",
      "border-width": 4,
      "overlay-color": "#06b6d4",
      "overlay-opacity": 0.12,
      "overlay-padding": 6,
    },
  },
];

// ---- Element builder ----------------------------------------------------

function deviceSize(role: string): number {
  switch (role) {
    case "P": return 18;
    case "PE": case "RR": case "SPINE": return 14;
    case "AMF": case "SMF": case "UPF": return 12;
    case "ROADM": case "FW_VNF": case "SDWAN_HUB": return 12;
    default: return 9;
  }
}

function edgeWidth(linkType: string): number {
  switch (linkType) {
    case "backbone": return 2;
    case "metro": case "ibgp_rr": return 1.4;
    case "5g_n3": case "5g_n4": case "5g_n11": return 1.1;
    default: return 0.9;
  }
}

function edgeColor(linkType: string): string {
  switch (linkType) {
    case "backbone": return "#06b6d4";
    case "metro": return "#7dd3fc";
    case "ibgp_rr": return "#22d3ee";
    case "5g_n3": case "5g_n4": case "5g_n11":
    case "5g_nrf": case "5g_n22": case "5g_n14":
      return "#a78bfa";
    case "dcfabric": return "#2dd4bf";
    case "optical": return "#fb923c";
    case "fw_attach": return "#ef4444";
    case "sdwan_overlay": return "#facc15";
    default: return "#3f4a66";
  }
}

function statusBorder(oper: string): { color: string; width: number } {
  if (oper === "DOWN") return { color: "#ef4444", width: 2.5 };
  if (oper === "DEGRADED") return { color: "#f59e0b", width: 2 };
  return { color: "transparent", width: 0 };
}

// World-coordinate → canvas pixel projection. Each site's
// (lat, lon) becomes the centre of its compound parent; devices
// inside a site fan out in a small ring so they don't overlap. With
// preset positions, cytoscape renders in O(n) without running an
// expensive force-directed layout.
function projectSites(sites: Site[]): Map<string, { x: number; y: number }> {
  const out = new Map<string, { x: number; y: number }>();
  // Plate-carrée → pixels. Wide aspect so EMEA + APAC + AMER all fit.
  const W = 3600;
  const H = 1900;
  for (const s of sites) {
    const x = ((s.lon + 180) / 360) * W;
    const y = ((90 - s.lat) / 180) * H;
    out.set(s.id, { x, y });
  }
  return out;
}

function buildElements(
  devices: Device[], links: Link[], sites: Site[],
): ElementDefinition[] {
  const els: ElementDefinition[] = [];
  const siteXY = projectSites(sites);

  // Compound parents — only for sites that actually have devices.
  const usedSites = new Set(devices.map((d) => d.site));
  for (const s of sites) {
    if (!usedSites.has(s.id)) continue;
    els.push({
      data: {
        id: `site::${s.id}`,
        label: `${s.city.toUpperCase()}`,
        region: s.region,
      },
    });
  }

  // Group devices by site so we can lay them in concentric rings.
  const devicesBySite = new Map<string, Device[]>();
  for (const d of devices) {
    if (!devicesBySite.has(d.site)) devicesBySite.set(d.site, []);
    devicesBySite.get(d.site)!.push(d);
  }

  // Device nodes — preset positions: centre = site (lat,lon), then
  // arranged in a ring around it. Cheaper than any layout algorithm
  // on 2K nodes and reads like a NOC heatmap.
  for (const [siteId, devs] of devicesBySite.entries()) {
    const centre = siteXY.get(siteId) ?? { x: 0, y: 0 };
    // Sort so backbone (P) sits in the centre, edges (CE) outermost.
    const sorted = devs.slice().sort((a, b) => roleWeight(a.role) - roleWeight(b.role));
    sorted.forEach((d, idx) => {
      const ringIndex = Math.floor(idx / 8);
      const inRing = sorted.slice(ringIndex * 8, (ringIndex + 1) * 8).length;
      const angle = ((idx % 8) / Math.max(inRing, 1)) * Math.PI * 2;
      const radius = 24 + ringIndex * 22;
      const color = ROLE_COLOR[d.role] ?? ROLE_DEFAULT;
      const status = statusBorder(d.oper_status);
      els.push({
        data: {
          id: d.hostname,
          parent: `site::${siteId}`,
          label: d.hostname,
          role: d.role,
          site: d.site,
          oper_status: d.oper_status,
          color,
          borderColor: status.color,
          borderWidth: status.width,
          size: deviceSize(d.role),
        },
        position: {
          x: centre.x + Math.cos(angle) * radius,
          y: centre.y + Math.sin(angle) * radius,
        },
      });
    });
  }

  // Edges.
  for (const l of links) {
    els.push({
      data: {
        id: `e::${l.device_a}__${l.device_b}`,
        source: l.device_a,
        target: l.device_b,
        link_type: l.link_type,
        color: edgeColor(l.link_type),
        width: edgeWidth(l.link_type),
      },
    });
  }
  return els;
}

// Lower weight = closer to site centre. P (backbone) goes in the
// middle; CE (customer edge) on the outermost ring.
function roleWeight(role: string): number {
  switch (role) {
    case "P": return 0;
    case "RR": return 1;
    case "PE": return 2;
    case "AGG_SW": return 3;
    case "ROADM": return 4;
    case "FW_VNF": return 5;
    case "AMF": case "SMF": case "UPF":
    case "NRF": case "NSSF": case "PCF":
    case "AUSF": case "UDM": case "UDR": return 6;
    case "LEAF": case "SPINE": return 7;
    case "CE": return 8;
    case "SDWAN_EDGE": case "SDWAN_HUB": return 9;
    default: return 10;
  }
}

// ---- Blast-radius computation ------------------------------------------

interface BlastSummary {
  root: string;
  hop1: number;
  hop2: number;
  roleMix: Record<string, number>;
  edgeCount: number;
}

function summariseBlast(node: NodeSingular): BlastSummary {
  const hop1 = node.neighborhood().nodes(":childless").not(node);
  const hop2 = hop1.neighborhood().nodes(":childless").not(node).not(hop1);
  const roleMix: Record<string, number> = {};
  hop1.union(hop2).forEach((n) => {
    const role = (n.data("role") as string) || "?";
    roleMix[role] = (roleMix[role] || 0) + 1;
  });
  return {
    root: node.id(),
    hop1: hop1.length,
    hop2: hop2.length,
    roleMix,
    edgeCount: node.connectedEdges().length,
  };
}

// ---- Component ----------------------------------------------------------

export default function NocMapCanvas({
  devices, links, sites, selectedId, onSelectDevice,
}: Props): JSX.Element {
  const cyRef = useRef<Core | null>(null);
  const [blast, setBlast] = useState<BlastSummary | null>(null);

  const elements = useMemo(
    () => buildElements(devices, links, sites),
    [devices, links, sites],
  );

  // Wire interactions once Cytoscape is mounted.
  const handleCy = useCallback((cy: Core) => {
    cyRef.current = cy;

    cy.on("tap", "node:childless", (evt) => {
      const id = (evt as EventObjectNode).target.id();
      onSelectDevice(id);
    });

    cy.on("tap", "node:parent", (evt) => {
      const parent = (evt as EventObjectNode).target;
      cy.animate({
        fit: { eles: parent.union(parent.descendants()), padding: 32 },
        duration: 360,
        easing: "ease-out-cubic",
      });
    });

    cy.on("mouseover", "node:childless", (evt) => {
      const node = (evt as EventObjectNode).target;
      const hop1 = node.neighborhood().nodes(":childless").not(node);
      const hop2 = hop1.neighborhood().nodes(":childless").not(node).not(hop1);
      const lit = node.union(hop1).union(hop2);
      const litEdges = lit.connectedEdges().filter((e) =>
        lit.contains(e.source()) && lit.contains(e.target()),
      );
      cy.elements().not(lit).not(litEdges).addClass("dim");
      node.addClass("hover-root");
      hop1.addClass("hover-neighbor");
      hop2.addClass("hover-neighbor");
      litEdges.addClass("hover-edge");
      setBlast(summariseBlast(node));
    });

    cy.on("mouseout", "node:childless", () => {
      cy.elements()
        .removeClass("dim hover-root hover-neighbor hover-edge");
      setBlast(null);
    });
  }, [onSelectDevice]);

  // Sync external selection.
  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.$(":selected").unselect();
    if (selectedId) cy.$id(selectedId).select();
  }, [selectedId]);

  // Preset positions baked into elements (geo projection per site +
  // ring per device). `preset` layout is O(n) — no force-directed
  // iteration. Renders in milliseconds even on 2K nodes.
  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.layout({
      name: "preset",
      animate: false,
      fit: true,
      padding: 60,
    } as unknown as cytoscape.LayoutOptions).run();
  }, [elements]);

  return (
    <div className="absolute inset-0">
      <CytoscapeComponent
        elements={elements}
        stylesheet={STYLESHEET}
        cy={handleCy}
        style={{ width: "100%", height: "100%" }}
        wheelSensitivity={0.2}
        layout={{ name: "preset" }}
      />
      {blast && <BlastRadiusOverlay summary={blast} />}
      <Legend />
    </div>
  );
}

// ---- Overlays -----------------------------------------------------------

function BlastRadiusOverlay({ summary }: { summary: BlastSummary }): JSX.Element {
  const roles = Object.entries(summary.roleMix)
    .sort((a, b) => b[1] - a[1]);
  return (
    <div
      className="
        absolute top-4 right-4 w-72 card-raised
        text-xs pointer-events-none
      "
      style={{ padding: 14 }}
    >
      <div className="font-mono text-2xs text-text-muted uppercase tracking-chrome mb-1">
        Blast radius
      </div>
      <div className="font-mono text-sm font-semibold text-text-primary mb-3 truncate">
        {summary.root}
      </div>
      <div className="grid grid-cols-3 gap-3 mb-3">
        <Stat label="1-hop" value={summary.hop1} />
        <Stat label="2-hop" value={summary.hop2} />
        <Stat label="edges" value={summary.edgeCount} />
      </div>
      {roles.length > 0 && (
        <div>
          <div className="label mb-1.5">By role</div>
          <div className="flex flex-wrap gap-1">
            {roles.map(([role, n]) => (
              <span
                key={role}
                className="pill pill-neutral font-mono"
                style={{
                  borderLeft: `2px solid ${ROLE_COLOR[role] ?? ROLE_DEFAULT}`,
                  borderRadius: 3,
                }}
              >
                {role} <span className="text-text-muted ml-1">{n}</span>
              </span>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

function Stat({ label, value }: { label: string; value: number }): JSX.Element {
  return (
    <div>
      <div className="label">{label}</div>
      <div className="font-mono text-base font-semibold text-text-primary tnum">
        {value}
      </div>
    </div>
  );
}

function Legend(): JSX.Element {
  const items: Array<[string, string]> = [
    ["P", "Backbone"],
    ["PE", "Edge"],
    ["AMF", "5G core"],
    ["SPINE", "DC fabric"],
    ["ROADM", "Optical"],
    ["FW_VNF", "Firewall"],
  ];
  return (
    <div
      className="
        absolute bottom-4 left-4 card-raised
        text-xs pointer-events-none
      "
      style={{ padding: 12 }}
    >
      <div className="label mb-2">Roles</div>
      <div className="grid grid-cols-2 gap-x-3 gap-y-1.5">
        {items.map(([role, label]) => (
          <div key={role} className="flex items-center gap-2">
            <span
              className="w-2.5 h-2.5 rounded-full inline-block"
              style={{ backgroundColor: ROLE_COLOR[role] ?? ROLE_DEFAULT }}
            />
            <span className="text-text-secondary">{label}</span>
          </div>
        ))}
      </div>
    </div>
  );
}
