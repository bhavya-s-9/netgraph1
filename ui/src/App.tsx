import { useEffect, useState } from "react";
import { NavLink, Route, Routes, Navigate } from "react-router-dom";

import Operations from "./routes/Operations";
import Map from "./routes/Map";
import Agents from "./routes/Agents";
import Predictive from "./routes/Predictive";
import Diagnostics from "./routes/Diagnostics";
import WhatIf from "./routes/WhatIf";
import Audit from "./routes/Audit";
import CustomerOps from "./routes/CustomerOps";
import Health from "./routes/Health";
import UpgradeRoadmap from "./routes/UpgradeRoadmap";
import ChatPane from "./components/chat/ChatPane";
import ApprovalBanner from "./components/shell/ApprovalBanner";

// Tab catalogue — `tag` is the 3-letter call-sign rendered in the
// sidebar pip so the operator can hit any tab without scanning labels.
const TABS = [
  { to: "/operations", label: "Operations", tag: "OPS" },
  { to: "/map", label: "Map", tag: "MAP" },
  { to: "/agents", label: "Agents", tag: "AGT" },
  { to: "/predictive", label: "Predictive", tag: "PRD" },
  { to: "/diagnostics", label: "Diagnostics", tag: "DIA" },
  { to: "/what-if", label: "What-If", tag: "WIF" },
  { to: "/audit", label: "Audit", tag: "AUD" },
  { to: "/customer-ops", label: "Customer Ops", tag: "COP" },
  { to: "/upgrade-roadmap", label: "Roadmap", tag: "RDM" },
  { to: "/health", label: "Health", tag: "HLT" },
] as const;

/** Top chrome — brand mark, build line, live clock, signal indicator. */
function HealthStrip() {
  return (
    <header
      className="
        flex items-center gap-6 px-6 h-12
        border-b border-border-hair
        bg-bg-secondary/60 backdrop-blur-md
        shadow-panel
      "
    >
      <BrandMark />
      <Divider />
      <span className="chrome">Iter 14 · operator console</span>
      <Divider />
      <LiveClock />
      <div className="flex-1" />
      <span className="font-mono text-2xs uppercase tracking-chrome text-text-muted">
        net://default
      </span>
      <span className="signal-dot" aria-label="link healthy" />
    </header>
  );
}

function BrandMark() {
  return (
    <div className="flex items-baseline gap-2 select-none">
      {/* Octagonal node glyph drawn inline — feels engineered, not iconic. */}
      <svg
        viewBox="0 0 16 16"
        className="w-4 h-4 text-accent"
        aria-hidden="true"
      >
        <path
          d="M4 1.5h8L14.5 4v8L12 14.5H4L1.5 12V4L4 1.5z"
          stroke="currentColor"
          strokeWidth="1.25"
          fill="none"
        />
        <circle cx="8" cy="8" r="1.6" fill="currentColor" />
      </svg>
      <span className="font-display text-sm font-semibold tracking-wide2 text-text-primary">
        NETGRAPH
      </span>
      <span className="font-mono text-2xs text-text-dim">v0</span>
    </div>
  );
}

function Divider() {
  return <span aria-hidden className="h-4 w-px bg-border-hair" />;
}

function LiveClock() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const id = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(id);
  }, []);
  const stamp = `${pad(now.getUTCHours())}:${pad(now.getUTCMinutes())}:${pad(now.getUTCSeconds())} UTC`;
  return (
    <span className="font-mono text-2xs uppercase tracking-chrome text-text-secondary tnum">
      {stamp}
    </span>
  );
}

function pad(n: number): string {
  return n < 10 ? `0${n}` : `${n}`;
}

/** Left rail — tab-call-sign pips + label. Active state uses an inset
 *  signal-cyan keyline rather than a filled background block. */
function Sidebar() {
  return (
    <nav
      className="
        w-52 shrink-0 px-3 py-4 flex flex-col gap-px
        border-r border-border-hair
        bg-bg-secondary/40
      "
    >
      <span className="chrome px-3 mb-3">Console</span>
      {TABS.map((t) => (
        <NavLink
          key={t.to}
          to={t.to}
          className={({ isActive }) =>
            [
              "group flex items-center gap-3 px-3 py-2 rounded-sm",
              "text-sm font-medium transition-colors",
              isActive
                ? "bg-bg-elevated/60 text-text-primary shadow-[inset_2px_0_0_0_var(--accent)]"
                : "text-text-muted hover:bg-bg-tertiary/60 hover:text-text-secondary",
            ].join(" ")
          }
        >
          {({ isActive }) => (
            <>
              <span
                className={[
                  "font-mono text-2xs tracking-chrome",
                  isActive ? "text-accent" : "text-text-dim",
                  "group-hover:text-text-muted",
                ].join(" ")}
              >
                {t.tag}
              </span>
              <span>{t.label}</span>
            </>
          )}
        </NavLink>
      ))}

      <div className="mt-auto pt-4 border-t border-border-hair/60">
        <span className="chrome px-3 block mb-2">Build</span>
        <div className="px-3 font-mono text-2xs text-text-dim leading-relaxed">
          <div>iter · 14</div>
          <div>build · 2026.06</div>
          <div>tenant · default</div>
        </div>
      </div>
    </nav>
  );
}

export default function App() {
  return (
    <div className="min-h-screen flex flex-col bg-app-atmosphere">
      <HealthStrip />
      <ApprovalBanner />
      <div className="flex flex-1 overflow-hidden">
        <Sidebar />
        <main className="flex-1 overflow-auto px-8 py-6">
          <Routes>
            <Route path="/" element={<Navigate to="/operations" replace />} />
            <Route path="/operations" element={<Operations />} />
            <Route path="/map" element={<Map />} />
            <Route path="/agents" element={<Agents />} />
            <Route path="/predictive" element={<Predictive />} />
            <Route path="/diagnostics" element={<Diagnostics />} />
            <Route path="/diagnostics/:id" element={<Diagnostics />} />
            <Route path="/what-if" element={<WhatIf />} />
            <Route path="/audit" element={<Audit />} />
            <Route path="/customer-ops" element={<CustomerOps />} />
            <Route path="/upgrade-roadmap" element={<UpgradeRoadmap />} />
            <Route path="/health" element={<Health />} />
          </Routes>
        </main>
        <ChatPane />
      </div>
    </div>
  );
}
