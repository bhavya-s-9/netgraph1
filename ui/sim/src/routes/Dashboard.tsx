// Sim Console landing page. Situational-awareness dashboard with KPI cards
// + per-vendor + per-role breakdowns from the live sim. Mirrors NOC
// muscle memory — large numbers up top, distribution charts below, recent
// active-fault stream on the right.
//
// All numbers are sourced from real endpoints (/sim/info, /sim/topology/*,
// fault catalogue, internal-truth WS via active-fault store). Per the
// project CLAUDE.md rule, no fabricated values.

import { useMemo } from "react";
import { Link } from "react-router-dom";
import {
  Activity,
  Building2,
  Database,
  HardDrive,
  Network,
  ShieldAlert,
  Sparkles,
  Zap,
} from "lucide-react";

import {
  useActiveFaults,
  useDevices,
  useFaultCatalogue,
  useLinks,
  useSimInfo,
  useSites,
  useCustomers,
} from "../lib/hooks";

interface KpiProps {
  icon: typeof Activity;
  label: string;
  value: string | number;
  hint?: string;
  accent?: string;
  to?: string;
}
function Kpi({ icon: Icon, label, value, hint, accent, to }: KpiProps) {
  const inner = (
    <div className="sim-card sim-card-hover px-4 py-3 flex flex-col gap-2">
      <div className="flex items-center justify-between">
        <div
          className="text-xs uppercase tracking-wider"
          style={{ color: "var(--text-muted)" }}
        >
          {label}
        </div>
        <Icon size={16} style={{ color: accent ?? "var(--accent-sim)" }} />
      </div>
      <div
        className="text-3xl font-semibold tabular-nums"
        style={{ color: "var(--text-primary)" }}
      >
        {value}
      </div>
      {hint ? (
        <div className="text-xs" style={{ color: "var(--text-faint)" }}>
          {hint}
        </div>
      ) : null}
    </div>
  );
  return to ? <Link to={to}>{inner}</Link> : inner;
}

interface Counts {
  [key: string]: number;
}

function distribute<T>(items: T[], keyFn: (i: T) => string): Counts {
  const out: Counts = {};
  for (const i of items) {
    const k = keyFn(i);
    out[k] = (out[k] ?? 0) + 1;
  }
  return out;
}

function DistributionBar({
  title,
  counts,
  colours,
}: {
  title: string;
  counts: Counts;
  colours?: Record<string, string>;
}) {
  const total = Object.values(counts).reduce((a, b) => a + b, 0);
  if (total === 0) {
    return (
      <div className="sim-card px-4 py-3">
        <div
          className="text-xs uppercase tracking-wider mb-2"
          style={{ color: "var(--text-muted)" }}
        >
          {title}
        </div>
        <div className="text-sm" style={{ color: "var(--text-faint)" }}>
          loading…
        </div>
      </div>
    );
  }
  const entries = Object.entries(counts).sort((a, b) => b[1] - a[1]);
  return (
    <div className="sim-card px-4 py-3">
      <div
        className="text-xs uppercase tracking-wider mb-3"
        style={{ color: "var(--text-muted)" }}
      >
        {title}
      </div>
      <div className="flex flex-col gap-2">
        {entries.map(([k, n]) => {
          const pct = (n / total) * 100;
          const colour = colours?.[k] ?? "var(--accent-sim)";
          return (
            <div key={k} className="flex items-center gap-2 text-xs">
              <span
                className="w-20 truncate"
                style={{ color: "var(--text-primary)" }}
                title={k}
              >
                {k.replaceAll("_", " ")}
              </span>
              <div
                className="flex-1 h-2 rounded-full"
                style={{ background: "var(--bg-tertiary)" }}
              >
                <div
                  className="h-2 rounded-full"
                  style={{ width: `${pct}%`, background: colour }}
                />
              </div>
              <span
                className="w-10 text-right tabular-nums"
                style={{ color: "var(--text-muted)" }}
              >
                {n}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}

const VENDOR_COLOURS: Record<string, string> = {
  cisco_iosxe: "var(--vendor-cisco-iosxe)",
  cisco_iosxr: "var(--vendor-cisco-iosxr)",
  nokia_sros: "var(--vendor-nokia-sros)",
  juniper_junos: "var(--vendor-juniper-junos)",
  huawei_vrp: "var(--vendor-huawei-vrp)",
  ericsson: "var(--vendor-ericsson)",
};

export default function Dashboard() {
  const info = useSimInfo();
  const sites = useSites();
  const devices = useDevices({ limit: 3000 });
  const links = useLinks({ limit: 6000 });
  const catalogue = useFaultCatalogue();
  const customers = useCustomers({ limit: 200 });
  const active = useActiveFaults();

  const deviceItems = useMemo(() => devices.data?.items ?? [], [devices.data]);
  const byVendor = useMemo(() => distribute(deviceItems, (d) => d.vendor), [deviceItems]);
  const byRole = useMemo(() => distribute(deviceItems, (d) => d.role), [deviceItems]);
  const linkItems = useMemo(() => links.data?.items ?? [], [links.data]);
  const byLinkType = useMemo(() => distribute(linkItems, (l) => l.link_type), [linkItems]);

  return (
    <div className="flex flex-col gap-4">
      <header className="flex items-end justify-between">
        <div>
          <h1 className="text-2xl font-semibold">Lab Dashboard</h1>
          <p className="text-xs" style={{ color: "var(--text-muted)" }}>
            Live state of the simulator. KPIs poll <code>/sim/info</code> every 5s; active faults stream from <code>/sim/internal-truth/stream</code>.
          </p>
        </div>
      </header>

      <section className="grid gap-3 grid-cols-2 lg:grid-cols-4">
        <Kpi
          icon={Activity}
          label="Sim status"
          value={info.data?.ready ? "ready" : "starting"}
          hint={info.data?.profile ? `profile ${info.data.profile}` : undefined}
          accent={info.data?.ready ? "var(--fault-cleared)" : "var(--severity-medium)"}
        />
        <Kpi
          icon={Network}
          label="Devices"
          value={info.data?.devices ?? "—"}
          hint={`${sites.data?.length ?? "—"} sites`}
          to="/topology"
        />
        <Kpi
          icon={Sparkles}
          label="Links"
          value={info.data?.links ?? "—"}
          hint="backbone + access"
          to="/topology"
        />
        <Kpi
          icon={Zap}
          label="Active faults"
          value={active.data?.count ?? 0}
          hint={(active.data?.count ?? 0) > 0 ? "inspect on Topology" : "all clear"}
          accent={(active.data?.count ?? 0) > 0 ? "var(--severity-critical)" : "var(--fault-cleared)"}
          to="/faults"
        />
        <Kpi
          icon={ShieldAlert}
          label="Fault catalogue"
          value={catalogue.data?.count ?? "—"}
          hint={catalogue.data ? `v${catalogue.data.version}` : undefined}
          to="/faults"
        />
        <Kpi
          icon={Database}
          label="Customers"
          value={info.data?.customers ?? "—"}
          hint={`${customers.data?.total ?? "—"} loaded`}
          to="/bss"
        />
        <Kpi
          icon={HardDrive}
          label="Services"
          value={info.data?.services ?? "—"}
          hint="TMF-638"
          to="/bss"
        />
        <Kpi
          icon={Building2}
          label="Topology hash"
          value={info.data?.topology_hash?.slice(0, 8) ?? "—"}
          hint={info.data?.seed !== undefined ? `seed ${info.data.seed}` : undefined}
        />
      </section>

      <section className="grid gap-3 md:grid-cols-3">
        <DistributionBar
          title="Devices by vendor"
          counts={byVendor}
          colours={VENDOR_COLOURS}
        />
        <DistributionBar title="Devices by role" counts={byRole} />
        <DistributionBar title="Links by type" counts={byLinkType} />
      </section>

      <section className="sim-card px-4 py-3">
        <div className="flex items-center justify-between mb-3">
          <div
            className="text-xs uppercase tracking-wider"
            style={{ color: "var(--text-muted)" }}
          >
            Active faults stream
          </div>
          <Link
            to="/faults"
            className="text-xs"
            style={{ color: "var(--accent-sim)" }}
          >
            open Fault Injection →
          </Link>
        </div>
        {(active.data?.items.length ?? 0) === 0 ? (
          <div className="text-sm py-2" style={{ color: "var(--text-faint)" }}>
            No active faults. Inject one from the Fault Injection tab or right-click on Topology.
          </div>
        ) : (
          <ul className="grid gap-2 md:grid-cols-2">
            {(active.data?.items ?? []).map((f) => (
              <li
                key={`${f.primary_device}-${f.fault_id}`}
                className="sim-chip text-xs font-mono"
                style={{ borderColor: "var(--accent-sim)" }}
              >
                <span style={{ color: "var(--accent-sim)" }}>{f.fault_id}</span>
                <span style={{ color: "var(--text-muted)" }}> on </span>
                {f.primary_device}
                {f.primary_interface ? (
                  <span style={{ color: "var(--text-muted)" }}> @ {f.primary_interface}</span>
                ) : null}
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
