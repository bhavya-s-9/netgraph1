import { useState } from "react";
import { NavLink, Route, Routes, Navigate } from "react-router-dom";
import {
  Activity,
  ChevronsLeft,
  ChevronsRight,
  Database,
  LayoutDashboard,
  Moon,
  Network,
  RotateCcw,
  Sun,
  Terminal,
  Zap,
} from "lucide-react";

import Topology from "./routes/Topology";
import Faults from "./routes/Faults";
import Telemetry from "./routes/Telemetry";
import Bss from "./routes/Bss";
import Reset from "./routes/Reset";
import Dashboard from "./routes/Dashboard";
import ActiveFaultsBar from "./components/faults/ActiveFaultsBar";
import { useActiveFaults, useSimInfo } from "./lib/hooks";
import { useApplyTheme, useThemeStore } from "./lib/theme_store";

// Tab order per docs_netgraph/08-design_plan.md § Sim Console plus a
// landing Dashboard added in round 4 for situational awareness at a glance.
interface TabSpec {
  to: string;
  label: string;
  Icon: typeof LayoutDashboard;
}
const TABS: TabSpec[] = [
  { to: "/dashboard", label: "Dashboard", Icon: LayoutDashboard },
  { to: "/topology", label: "Topology", Icon: Network },
  { to: "/faults", label: "Fault Injection", Icon: Zap },
  { to: "/telemetry", label: "Telemetry", Icon: Terminal },
  { to: "/bss", label: "BSS", Icon: Database },
  { to: "/reset", label: "Reset", Icon: RotateCcw },
];

function SimHealthStrip() {
  const info = useSimInfo();
  const active = useActiveFaults();
  const ready = info.data?.ready === true;
  const theme = useThemeStore((s) => s.theme);
  const toggleTheme = useThemeStore((s) => s.toggle);

  return (
    <header
      className="sim-glass border-b px-4 py-2 flex items-center gap-4 text-sm"
      style={{ borderColor: "var(--border-subtle)" }}
    >
      <div className="flex items-center gap-2">
        <Activity size={18} style={{ color: "var(--accent-sim)" }} />
        <span
          className="font-semibold tracking-wide"
          style={{ color: "var(--accent-sim)" }}
        >
          NetGraph · SIM
        </span>
      </div>

      <span
        className="inline-flex items-center gap-1.5 sim-chip"
        style={{
          borderColor: ready ? "var(--fault-cleared)" : "var(--severity-critical)",
          color: ready ? "var(--fault-cleared)" : "var(--severity-critical)",
        }}
      >
        <span
          className="inline-block w-1.5 h-1.5 rounded-full sim-pulse-dot"
          style={{
            background: ready ? "var(--fault-cleared)" : "var(--severity-critical)",
          }}
        />
        {ready ? "ready" : "starting"}
      </span>

      <div className="hidden md:flex items-center gap-3" style={{ color: "var(--text-muted)" }}>
        <span>{info.data?.devices ?? "?"} devices</span>
        <span>·</span>
        <span>{info.data?.links ?? "?"} links</span>
        <span>·</span>
        <span>{info.data?.customers ?? "?"} customers</span>
      </div>

      <span
        className="sim-chip ml-auto"
        style={{
          borderColor:
            (active.data?.count ?? 0) > 0
              ? "var(--severity-high)"
              : "var(--border-subtle)",
          color:
            (active.data?.count ?? 0) > 0
              ? "var(--severity-high)"
              : "var(--text-muted)",
        }}
      >
        <Zap size={12} />
        {active.data?.count ?? 0} active fault{(active.data?.count ?? 0) === 1 ? "" : "s"}
      </span>

      <button
        type="button"
        onClick={toggleTheme}
        title={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
        className="p-1.5 rounded-md hover:bg-white/5 transition"
        style={{ color: "var(--text-muted)" }}
      >
        {theme === "dark" ? <Sun size={16} /> : <Moon size={16} />}
      </button>

      <span className="text-xs" style={{ color: "var(--text-faint)" }}>
        :3001
      </span>
    </header>
  );
}

function Sidebar({ collapsed, onToggle }: { collapsed: boolean; onToggle: () => void }) {
  return (
    <nav
      className="sim-glass border-r flex flex-col py-3 transition-[width] duration-200"
      style={{
        borderColor: "var(--border-subtle)",
        width: collapsed ? 64 : 200,
      }}
    >
      <button
        type="button"
        onClick={onToggle}
        className="self-end mx-2 mb-3 p-1 rounded-md hover:bg-white/5 transition"
        style={{ color: "var(--text-muted)" }}
        title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
      >
        {collapsed ? <ChevronsRight size={16} /> : <ChevronsLeft size={16} />}
      </button>

      {TABS.map(({ to, label, Icon }) => (
        <NavLink
          key={to}
          to={to}
          title={collapsed ? label : undefined}
          className={({ isActive }) =>
            `mx-2 mb-1 px-3 py-2 rounded-lg flex items-center gap-3 text-sm transition-colors ${
              isActive
                ? "bg-white/5"
                : "hover:bg-white/5"
            }`
          }
          style={({ isActive }) =>
            ({
              color: isActive ? "var(--accent-sim)" : "var(--text-muted)",
            }) as React.CSSProperties
          }
        >
          <Icon size={16} />
          {!collapsed ? <span>{label}</span> : null}
        </NavLink>
      ))}
    </nav>
  );
}

export default function App() {
  // Initial mount kicks the internal-truth subscription so the active-fault
  // store starts collecting frames regardless of which route is open.
  useActiveFaults();
  useApplyTheme();
  const [collapsed, setCollapsed] = useState(false);

  return (
    <div className="sim-watermark min-h-screen flex flex-col">
      <SimHealthStrip />
      <ActiveFaultsBar />
      <div className="flex flex-1 min-h-0">
        <Sidebar collapsed={collapsed} onToggle={() => setCollapsed((c) => !c)} />
        <main className="flex-1 p-4 overflow-auto">
          <Routes>
            <Route path="/" element={<Navigate to="/dashboard" replace />} />
            <Route path="/dashboard" element={<Dashboard />} />
            <Route path="/topology" element={<Topology />} />
            <Route path="/faults" element={<Faults />} />
            <Route path="/telemetry" element={<Telemetry />} />
            <Route path="/bss" element={<Bss />} />
            <Route path="/reset" element={<Reset />} />
          </Routes>
        </main>
      </div>
    </div>
  );
}
