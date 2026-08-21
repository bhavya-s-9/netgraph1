// NOC landing — unified Splunk + ServiceNow situational awareness.
// 6 status tiles, mini world map, live alarm ticker, incident+change panel,
// 24h trend spark, top affected sites/codes. Everything polls every 5-30s.

import { useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';

import { dashboardAPI, type Severity, type TimelineBucket } from '../lib/api';
import { MiniHealthMap } from '../components/topology/MiniHealthMap';

const SEV_COLOR: Record<Severity, string> = {
  good: 'var(--sev-good, #37cd83)',
  warn: 'var(--sev-warn, #eba23e)',
  critical: 'var(--sev-crit, #fb6258)',
};
const SEV_LABEL: Record<Severity, string> = {
  good: 'All systems normal',
  warn: 'Attention required',
  critical: 'Active incidents',
};

function fmtEUR(n: number): string {
  if (n === 0) return '€0';
  if (n >= 1_000_000) return `€${(n / 1_000_000).toFixed(1)}M`;
  if (n >= 1_000) return `€${(n / 1_000).toFixed(1)}k`;
  return `€${n.toFixed(0)}`;
}
function fmtN(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}k`;
  return String(n);
}
function fmtAge(m: number): string {
  if (m < 60) return `${m}m`;
  if (m < 60 * 24) return `${(m / 60).toFixed(1)}h`;
  return `${Math.round(m / 60 / 24)}d`;
}
function fmtTime(iso: string | null | undefined): string {
  if (!iso) return '—';
  try {
    return new Date(iso).toLocaleTimeString(undefined, {
      hour: '2-digit', minute: '2-digit', second: '2-digit',
    });
  } catch { return '—'; }
}
function fmtDateShort(iso: string | null | undefined): string {
  if (!iso) return '—';
  try {
    const d = new Date(iso);
    return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
      + ' ' + d.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' });
  } catch { return '—'; }
}

export function DashboardPage() {
  const summaryQ = useQuery({
    queryKey: ['dashboard', 'summary'],
    queryFn: dashboardAPI.summary,
    refetchInterval: 15_000, staleTime: 10_000,
  });
  const faultsQ = useQuery({
    queryKey: ['dashboard', 'faults'],
    queryFn: dashboardAPI.faults,
    refetchInterval: 15_000, staleTime: 10_000,
  });
  const incidentsQ = useQuery({
    queryKey: ['dashboard', 'incidents'],
    queryFn: dashboardAPI.incidents,
    refetchInterval: 20_000, staleTime: 15_000,
  });
  const timelineQ = useQuery({
    queryKey: ['dashboard', 'timeline'],
    queryFn: () => dashboardAPI.timeline(24),
    refetchInterval: 60_000, staleTime: 55_000,
  });
  const eventsQ = useQuery({
    queryKey: ['dashboard', 'recent-events'],
    queryFn: () => dashboardAPI.recentEvents(20),
    refetchInterval: 5_000, staleTime: 4_000,
  });
  const downtimeQ = useQuery({
    queryKey: ['dashboard', 'downtime'],
    queryFn: dashboardAPI.downtime,
    refetchInterval: 15_000, staleTime: 10_000,
  });

  const s = summaryQ.data;
  const sev: Severity = s?.severity ?? 'good';
  const asOf = useMemo(() => fmtTime(s?.as_of), [s?.as_of]);

  return (
    <div className="ng-dashboard">
      {/* ── Header ────────────────────────────────────────────── */}
      <header className="ng-dash-head">
        <div>
          <h1 className="ng-dash-title">NOC Overview</h1>
          <p className="ng-dash-sub">Live · updated {asOf} · auto-refresh</p>
        </div>
        <div
          className="ng-dash-status-pill"
          style={{ borderColor: SEV_COLOR[sev], color: SEV_COLOR[sev] }}
        >
          <span className="ng-dash-status-dot" style={{ background: SEV_COLOR[sev] }} />
          {SEV_LABEL[sev]}
        </div>
      </header>

      {summaryQ.error && (
        <div className="ng-dash-err">
          Failed to load dashboard: {(summaryQ.error as Error).message}
        </div>
      )}

      {/* ── Row 1: 6 status tiles (GDC-style) ─────────────────── */}
      <div className="ng-dash-tiles-6">
        <StatTile
          label="Online" icon="check_circle"
          value={s?.devices.online ?? 0}
          severity="good"
          sub={`of ${s?.devices.total ?? 0} devices`}
        />
        <StatTile
          label="Offline" icon="cancel"
          value={s?.devices.offline ?? 0}
          severity={(s?.devices.offline ?? 0) > 0 ? 'critical' : 'good'}
          sub={(s?.devices.offline ?? 0) > 0 ? 'devices unreachable' : 'none'}
        />
        <StatTile
          label="Active faults" icon="report"
          value={s?.active_faults.n_cuts ?? 0}
          severity={
            (s?.active_faults.n_cuts ?? 0) >= 3 ? 'critical'
            : (s?.active_faults.n_cuts ?? 0) >= 1 ? 'warn'
            : 'good'
          }
          sub={`${s?.active_faults.n_services_at_risk ?? 0} svcs at risk`}
          linkTo={(s?.active_faults.n_cuts ?? 0) > 0 ? '/faults' : undefined}
          linkLabel="Queue →"
        />
        <StatTile
          label="Alarms (24h)" icon="notifications_active"
          value={fmtN(s?.events_last_24h.n_events ?? 0)}
          severity={
            (s?.events_last_24h.by_severity.error ?? 0) > 20 ? 'warn' : 'good'
          }
          sub={`${s?.events_last_24h.by_severity.error ?? 0}err · ${s?.events_last_24h.by_severity.warning ?? 0}warn`}
        />
        <StatTile
          label="Open INCs" icon="assignment_late"
          value={s?.snow.open_incidents ?? 0}
          severity={
            (s?.snow.open_incidents ?? 0) >= 8 ? 'critical'
            : (s?.snow.open_incidents ?? 0) >= 3 ? 'warn'
            : 'good'
          }
          sub={`${s?.snow.engineers_dispatched ?? 0} engineers on-site`}
        />
        <StatTile
          label="Change tickets" icon="fact_check"
          value={s?.snow.change_tickets_total ?? 0}
          severity="good"
          sub={
            s
            ? `${s.snow.change_scheduled} scheduled · ${s.snow.change_in_progress} live`
            : ''
          }
        />
      </div>

      {/* ── Row 2: map + ticker + trend spark ─────────────────── */}
      <div className="ng-dash-row3">
        <section className="ng-dash-card">
          <header className="ng-dash-card-head">
            <h2>Live map</h2>
            <Link to="/topology" className="ng-dash-link">Expand →</Link>
          </header>
          <MiniHealthMap width={520} height={260} />
        </section>

        <section className="ng-dash-card ng-dash-ticker-card">
          <header className="ng-dash-card-head">
            <h2>Alarm ticker</h2>
            <span className="ng-dash-tinylabel">last 20 · polls 5s</span>
          </header>
          <ul className="ng-dash-ticker">
            {eventsQ.isLoading && <li className="ng-dash-tick-empty">Loading…</li>}
            {eventsQ.data && eventsQ.data.length === 0 && (
              <li className="ng-dash-tick-empty">No recent alarms.</li>
            )}
            {(eventsQ.data ?? []).slice(0, 20).map((ev, i) => {
              const sevKey = String(ev.severity ?? 'info').toLowerCase();
              const cls = sevKey === 'error' || sevKey === 'critical' ? 'critical'
                : sevKey === 'warning' ? 'warn'
                : 'neutral';
              // Real events use occurred_at; older shapes used timestamp.
              const ts = ev.occurred_at ?? ev.received_at ?? ev.timestamp;
              return (
                <li key={i} className={`ng-dash-tick-row ${cls}`}>
                  <span className="ng-dash-tick-t">{fmtTime(ts)}</span>
                  <span className="ng-dash-tick-sev">{sevKey.slice(0, 4)}</span>
                  <span className="ng-dash-tick-code">{ev.code ?? '—'}</span>
                  <span className="ng-dash-tick-dev">{ev.device ?? ev.site ?? '—'}</span>
                </li>
              );
            })}
          </ul>
        </section>

        <section className="ng-dash-card">
          <header className="ng-dash-card-head">
            <h2>24h volume</h2>
          </header>
          <TrendSpark buckets={timelineQ.data?.buckets ?? []}
                      peak={timelineQ.data?.peak_total ?? 0} />
          <div className="ng-dash-severity-summary">
            <div><span className="dot err" /> error: {s?.events_last_24h.by_severity.error ?? 0}</div>
            <div><span className="dot warn" /> warning: {s?.events_last_24h.by_severity.warning ?? 0}</div>
            <div><span className="dot ok" /> notice: {s?.events_last_24h.by_severity.notice ?? 0}</div>
          </div>
        </section>
      </div>

      {/* ── Row 3: fault queue + incidents/changes/maintenance ─ */}
      <div className="ng-dash-row2">
        <section className="ng-dash-card">
          <header className="ng-dash-card-head">
            <h2>Fault queue</h2>
            <Link to="/faults" className="ng-dash-link">Open queue →</Link>
          </header>
          {faultsQ.data && faultsQ.data.n_tickets === 0 && (
            <p className="ng-dash-empty">No active faults right now. Network is quiet.</p>
          )}
          {faultsQ.data && faultsQ.data.n_tickets > 0 && (
            <ul className="ng-dash-tickets">
              {faultsQ.data.tickets.slice(0, 5).map((t) => {
                const dt = downtimeQ.data?.per_cut.find((d) => d.link_id === t.link_id);
                return (
                <li key={t.link_id} className="ng-dash-ticket">
                  <div className="ng-dash-ticket-head">
                    <span className="ng-dash-ticket-id">
                      {t.a?.split('-')[0]} ↔ {t.b?.split('-')[0]}
                    </span>
                    <span className={`ng-dash-ticket-sev ${
                      t.credit_eur >= 10_000 ? 'critical'
                      : t.credit_eur >= 1_000 ? 'warn' : 'good'
                    }`}>
                      {fmtEUR(t.credit_eur)}
                    </span>
                  </div>
                  <div className="ng-dash-ticket-body">
                    <code>{t.link_id}</code>
                    <div className="ng-dash-ticket-meta">
                      {t.n_services} svcs · {t.n_customers} customers ·
                      {' '}{t.n_breaches} breach{t.n_breaches === 1 ? '' : 'es'} ·
                      {' '}heals {t.remaining_hours.toFixed(1)}h
                    </div>
                    {dt && (
                      <div className="ng-dash-ticket-meta">
                        {dt.isolated
                          ? <span style={{ color: 'var(--sev-crit)' }}>⚠ ISOLATED — no alternate paths</span>
                          : <>alt paths: {dt.n_alternate_paths} · latencies {dt.alt_latencies_ms.map((l) => `${l}ms`).join(' / ')}</>
                        }
                      </div>
                    )}
                  </div>
                </li>
              );})}
            </ul>
          )}
        </section>

        <section className="ng-dash-card">
          <header className="ng-dash-card-head">
            <h2>ServiceNow</h2>
            <span className="ng-dash-tinylabel">unified INC + change + maintenance</span>
          </header>
          <IncidentsPanel data={incidentsQ.data} />
        </section>
      </div>

      <footer className="ng-dash-foot">
        Tip: press <kbd>Ctrl</kbd><kbd>K</kbd> anywhere for the command palette.
      </footer>
    </div>
  );
}

function StatTile({
  label, icon, value, severity, sub, linkTo, linkLabel,
}: {
  label: string;
  icon: string;
  value: string | number;
  severity: Severity;
  sub?: string;
  linkTo?: string;
  linkLabel?: string;
}) {
  return (
    <div className="ng-stat-tile-v2" style={{ borderTopColor: SEV_COLOR[severity] }}>
      <div className="ng-stat-tile-topline">
        <span className="ng-stat-label">{label}</span>
        <span className="ms ng-stat-icon" style={{ color: SEV_COLOR[severity] }}>
          {icon}
        </span>
      </div>
      <div className="ng-stat-value">{value}</div>
      {sub && <div className="ng-stat-sub">{sub}</div>}
      {linkTo && <Link to={linkTo} className="ng-stat-link">{linkLabel ?? 'Open'}</Link>}
    </div>
  );
}

function TrendSpark({
  buckets, peak,
}: { buckets: TimelineBucket[]; peak: number }) {
  const W = 260, H = 90, P = 4;
  if (buckets.length === 0 || peak === 0) {
    return <div className="ng-dash-empty" style={{ height: H }}>No timeline data.</div>;
  }
  const bw = (W - P * 2) / buckets.length;
  return (
    <svg width="100%" height={H} viewBox={`0 0 ${W} ${H}`} className="ng-spark">
      {buckets.map((b, i) => {
        const errH = (b.error / peak) * (H - P * 2);
        const warnH = (b.warning / peak) * (H - P * 2);
        const otherH = ((b.total - b.error - b.warning) / peak) * (H - P * 2);
        const x = P + i * bw;
        let yCursor = H - P;
        return (
          <g key={i}>
            <rect x={x} y={yCursor - otherH} width={bw - 1} height={otherH}
                  fill="rgba(155,168,200,0.35)" />
            {(() => { yCursor -= otherH; return null; })()}
            <rect x={x} y={yCursor - warnH} width={bw - 1} height={warnH}
                  fill="var(--sev-warn, #eba23e)" opacity={0.85} />
            {(() => { yCursor -= warnH; return null; })()}
            <rect x={x} y={yCursor - errH} width={bw - 1} height={errH}
                  fill="var(--sev-crit, #fb6258)" opacity={0.95} />
          </g>
        );
      })}
    </svg>
  );
}

function IncidentsPanel({ data }: { data?: import('../lib/api').DashboardIncidents }) {
  if (!data) return <p className="ng-dash-empty">Loading…</p>;
  const incs = data.open_incidents ?? [];
  const chgs = data.change_tickets?.active ?? [];
  const maints = data.upcoming_maintenance ?? [];

  return (
    <div className="ng-inc-panel">
      <div className="ng-inc-block">
        <h3>Open incidents <span className="ng-inc-n">({incs.length})</span></h3>
        {incs.length === 0 && <p className="ng-inc-empty">No open incidents.</p>}
        {incs.slice(0, 4).map((i) => (
          <div key={i.inc_id} className="ng-inc-row">
            <div className="ng-inc-row-head">
              <span className={`ng-inc-badge state-${i.state}`}>{i.state}</span>
              <code className="ng-inc-id">{i.inc_id}</code>
              {i.field_engineer_dispatched && (
                <span className="ng-inc-tag">👷 on-site</span>
              )}
              <span className="ng-inc-age">{fmtAge(i.age_minutes)} old</span>
            </div>
            <div className="ng-inc-desc">{i.short_description}</div>
          </div>
        ))}
      </div>

      <div className="ng-inc-block">
        <h3>Change tickets <span className="ng-inc-n">({chgs.length})</span></h3>
        {chgs.length === 0 && <p className="ng-inc-empty">No active changes.</p>}
        {chgs.slice(0, 4).map((t) => (
          <div key={t.change_id} className="ng-inc-row">
            <div className="ng-inc-row-head">
              <span className={`ng-inc-badge state-${t.state}`}>{t.state}</span>
              <code className="ng-inc-id">{t.change_id}</code>
              {t.requires_two_person_approval && (
                <span className={`ng-inc-tag ${t.approvers.length >= 2 ? 'ok' : 'warn'}`}>
                  2p · {t.approvers.length}/2
                </span>
              )}
              {t.requested_window_start && (
                <span className="ng-inc-age">{fmtDateShort(t.requested_window_start)}</span>
              )}
            </div>
            <div className="ng-inc-desc">{t.summary} <span className="ng-inc-cust">— {t.customer_id}</span></div>
          </div>
        ))}
      </div>

      <div className="ng-inc-block">
        <h3>Upcoming maintenance <span className="ng-inc-n">({maints.length})</span></h3>
        {maints.length === 0 && <p className="ng-inc-empty">No scheduled maintenance in the next 14 days.</p>}
        {maints.slice(0, 3).map((w) => (
          <div key={w.id} className="ng-inc-row">
            <div className="ng-inc-row-head">
              <span className="ng-inc-badge state-scheduled">maint</span>
              <code className="ng-inc-id">{w.id}</code>
              <span className="ng-inc-age">{fmtDateShort(w.starts_at)}</span>
            </div>
            <div className="ng-inc-desc">
              {w.n_devices} device{w.n_devices === 1 ? '' : 's'} · {w.n_links} link{w.n_links === 1 ? '' : 's'}
              {w.affected_devices.length > 0 && (
                <> · <code>{w.affected_devices.slice(0, 2).join(', ')}</code></>
              )}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
