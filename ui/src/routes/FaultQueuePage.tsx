// Fault queue — every active cut as a ticket, sorted by credit exposure.
// One-click "Run mitigation" deep-links into the chat with the anchor prompt
// pre-filled, so the operator goes from ticket → diagnosis in one step.

import { useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link, useNavigate } from 'react-router-dom';

import { dashboardAPI, type FaultTicket } from '../lib/api';

function fmtEUR(n: number): string {
  if (n === 0) return '€0';
  if (n >= 1_000_000) return `€${(n / 1_000_000).toFixed(1)}M`;
  if (n >= 1_000) return `€${(n / 1_000).toFixed(1)}k`;
  return `€${n.toFixed(0)}`;
}

function fmtHours(h: number): string {
  if (h < 1) return `${Math.round(h * 60)}m`;
  return `${h.toFixed(1)}h`;
}

function severityForCredit(eur: number): 'good' | 'warn' | 'critical' {
  if (eur >= 10_000) return 'critical';
  if (eur >= 1_000) return 'warn';
  return 'good';
}

export function FaultQueuePage() {
  const navigate = useNavigate();
  const q = useQuery({
    queryKey: ['dashboard', 'faults'],
    queryFn: dashboardAPI.faults,
    refetchInterval: 15_000,
    staleTime: 10_000,
  });

  const tickets = q.data?.tickets ?? [];

  const openMitigation = (t: FaultTicket) => {
    // Deep-link into chat: `?prompt=` triggers ChatPanel's auto-submit.
    const corridor = t.a && t.b
      ? `${t.a.split('-')[0]}-${t.b.split('-')[0]}`
      : t.link_id;
    const prompt = `What breaks if ${corridor} stays down for ${Math.max(1, Math.round(t.remaining_hours))} hours? Propose a mitigation.`;
    navigate(`/chat?agent=mitigation&prompt=${encodeURIComponent(prompt)}`);
  };

  const asOf = useMemo(() => {
    if (!q.data?.as_of) return '—';
    try {
      return new Date(q.data.as_of).toLocaleTimeString(undefined, {
        hour: '2-digit', minute: '2-digit', second: '2-digit',
      });
    } catch { return '—'; }
  }, [q.data?.as_of]);

  return (
    <div className="ng-fq">
      <header className="ng-fq-head">
        <div>
          <h1>Fault queue</h1>
          <p className="ng-fq-sub">Live · updated {asOf}</p>
        </div>
        <div className="ng-fq-summary">
          <div>
            <span className="ng-fq-num">{q.data?.n_tickets ?? 0}</span>
            <span className="ng-fq-lbl">active</span>
          </div>
          <div>
            <span className="ng-fq-num">
              {fmtEUR(q.data?.total_credit_exposure_eur ?? 0)}
            </span>
            <span className="ng-fq-lbl">exposure</span>
          </div>
          <div>
            <span className="ng-fq-num">{q.data?.total_services_at_risk ?? 0}</span>
            <span className="ng-fq-lbl">services at risk</span>
          </div>
        </div>
      </header>

      {q.isLoading && <p className="ng-fq-loading">Loading…</p>}
      {q.error && (
        <div className="ng-fq-err">
          Failed to load: {(q.error as Error).message}
        </div>
      )}
      {q.data && tickets.length === 0 && (
        <div className="ng-fq-empty">
          <h2>Network is quiet</h2>
          <p>
            No active faults right now. Netgraph will surface any new incident
            here the moment it fires — usually within 30&nbsp;seconds of the alarm
            cluster hitting the Splunk adapter.
          </p>
          <p className="ng-fq-empty-hint">
            Try <Link to="/chat">the chat</Link> to ask about historical faults
            or run a hypothetical what-if.
          </p>
        </div>
      )}
      {tickets.length > 0 && (
        <ul className="ng-fq-list">
          {tickets.map((t) => {
            const sev = severityForCredit(t.credit_eur);
            return (
              <li key={t.link_id} className={`ng-fq-ticket ${sev}`}>
                <div className="ng-fq-ticket-l">
                  <div className="ng-fq-corridor">
                    {t.a?.split('-')[0]} ↔ {t.b?.split('-')[0]}
                  </div>
                  <code className="ng-fq-linkid">{t.link_id}</code>
                  <div className="ng-fq-time">
                    heals in {fmtHours(t.remaining_hours)}
                  </div>
                </div>
                <div className="ng-fq-ticket-m">
                  <div className="ng-fq-metric">
                    <span className="ng-fq-metric-v">{t.n_services}</span>
                    <span className="ng-fq-metric-l">services</span>
                  </div>
                  <div className="ng-fq-metric">
                    <span className="ng-fq-metric-v">{t.n_customers}</span>
                    <span className="ng-fq-metric-l">customers</span>
                  </div>
                  <div className="ng-fq-metric">
                    <span className={`ng-fq-metric-v ${t.n_breaches > 0 ? 'crit' : ''}`}>
                      {t.n_breaches}
                    </span>
                    <span className="ng-fq-metric-l">breaches</span>
                  </div>
                  <div className="ng-fq-metric">
                    <span className={`ng-fq-metric-v ${
                      t.credit_eur >= 10_000 ? 'crit'
                      : t.credit_eur >= 1_000 ? 'warn' : ''
                    }`}>
                      {fmtEUR(t.credit_eur)}
                    </span>
                    <span className="ng-fq-metric-l">exposure</span>
                  </div>
                </div>
                <div className="ng-fq-ticket-r">
                  {t.top_affected.length > 0 && (
                    <div className="ng-fq-top">
                      <div className="ng-fq-top-label">Top affected</div>
                      {t.top_affected.slice(0, 3).map((row, i) => (
                        <div key={i} className="ng-fq-top-row">
                          <span className="ng-fq-top-name">
                            {row.customer_name ?? '—'}
                          </span>
                          {row.would_breach_sla && (
                            <span className="ng-fq-top-tag crit">breach</span>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                  <button
                    type="button"
                    className="ng-fq-run"
                    onClick={() => openMitigation(t)}
                    title="Run the mitigation agent on this fault"
                  >
                    Run mitigation →
                  </button>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
