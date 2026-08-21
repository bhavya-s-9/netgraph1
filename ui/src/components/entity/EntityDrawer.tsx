// Right-side drawer. Slides in when an EntityLink is clicked; fetches
// /entity/{kind}/{id} and renders a per-kind panel. Doesn't take chat away.

import { useEffect } from 'react';
import { useQuery } from '@tanstack/react-query';

import { entityAPI } from '../../lib/api';
import { useOpenEntity, type EntityKind } from './EntityContext';

function fmtEUR(n: number | null | undefined): string {
  if (n == null) return '—';
  if (n >= 1_000_000) return `€${(n / 1_000_000).toFixed(1)}M`;
  if (n >= 1_000) return `€${(n / 1_000).toFixed(1)}k`;
  return `€${n.toFixed(0)}`;
}

function fmtN(n: number | null | undefined): string {
  if (n == null) return '—';
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}k`;
  return String(n);
}

const KIND_ICONS: Record<EntityKind, string> = {
  customer: 'business', service: 'lan', pop: 'location_city',
  device: 'router', link: 'cable', incident: 'report', change: 'fact_check',
};

const KIND_TITLES: Record<EntityKind, string> = {
  customer: 'Customer', service: 'Service', pop: 'POP',
  device: 'Device', link: 'Link', incident: 'Incident', change: 'Change ticket',
};

export function EntityDrawer() {
  const { active, close, open } = useOpenEntity();
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && active) close();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [active, close]);

  const q = useQuery({
    queryKey: ['entity', active?.kind, active?.id],
    queryFn: () => entityAPI.get(active!.kind, active!.id),
    enabled: !!active,
    staleTime: 30_000,
  });

  if (!active) return null;
  const data = q.data ?? {};

  return (
    <>
      <div className="ng-ed-backdrop" onClick={close} />
      <aside className="ng-ed" role="dialog" aria-modal="true">
        <header className="ng-ed-head">
          <span className="ms ng-ed-icon">{KIND_ICONS[active.kind]}</span>
          <div className="ng-ed-titleblock">
            <div className="ng-ed-kind">{KIND_TITLES[active.kind]}</div>
            <div className="ng-ed-id">{active.id}</div>
          </div>
          <button
            type="button" className="ng-ed-close"
            onClick={close} aria-label="Close (Esc)"
            title="Close (Esc)"
          >
            <span className="ms">close</span>
          </button>
        </header>
        <div className="ng-ed-body">
          {q.isLoading && <p className="ng-ed-loading">Loading…</p>}
          {q.error && (
            <p className="ng-ed-err">
              {(q.error as Error).message.includes('404')
                ? `No ${active.kind} found with id "${active.id}".`
                : `Failed to load: ${(q.error as Error).message}`}
            </p>
          )}
          {!q.isLoading && !q.error && data && (
            <Body kind={active.kind} data={data} open={open} />
          )}
        </div>
      </aside>
    </>
  );
}

function Body({
  kind, data, open,
}: {
  kind: EntityKind;
  data: Record<string, any>;
  open: (kind: EntityKind, id: string) => void;
}) {
  if (kind === 'customer') return <CustomerBody data={data} open={open} />;
  if (kind === 'service')  return <ServiceBody data={data} open={open} />;
  if (kind === 'pop')      return <PopBody data={data} open={open} />;
  if (kind === 'device')   return <DeviceBody data={data} open={open} />;
  if (kind === 'link')     return <LinkBody data={data} open={open} />;
  if (kind === 'incident') return <IncidentBody data={data} open={open} />;
  if (kind === 'change')   return <ChangeBody data={data} open={open} />;
  return <pre>{JSON.stringify(data, null, 2)}</pre>;
}

// ─── Customer ───
function CustomerBody({ data, open }: any) {
  return (
    <>
      <h2 className="ng-ed-name">{data.name ?? data.id}</h2>
      <div className="ng-ed-tags">
        {data.tier && <Tag>{data.tier}</Tag>}
        {data.industry && <Tag>{data.industry}</Tag>}
        {data.is_anchor && <Tag hot>anchor</Tag>}
        {data.churn_risk && <Tag warn={data.churn_risk === 'High'}>churn: {data.churn_risk}</Tag>}
      </div>
      <Section label="Footprint">
        <Row k="HQ" v={
          data.headquarters_pop
            ? <EntityLinkInline kind="pop" id={data.headquarters_pop} open={open} />
            : '—'
        } />
        <Row k="Region" v={data.region ?? '—'} />
        <Row k="Secondary POPs" v={
          (data.secondary_pops ?? []).length
            ? <>{(data.secondary_pops as string[]).map((p, i) => (
                <span key={p}>
                  {i > 0 && ', '}
                  <EntityLinkInline kind="pop" id={p} open={open} />
                </span>
              ))}</>
            : '—'
        } />
      </Section>
      <Section label="Commercial">
        <Row k="Services" v={fmtN(data.n_services)} />
        <Row k="Total MRC" v={fmtEUR(data.total_mrc_eur)} />
        <Row k="Total bandwidth" v={data.total_bandwidth_gbps != null ? `${data.total_bandwidth_gbps} Gbps` : '—'} />
        <Row k="Contract years" v={data.contract_years ?? '—'} />
        <Row k="NPS" v={data.nps_score ?? '—'} />
        <Row k="Payment status" v={data.payment_status ?? '—'} />
        <Row k="Tickets last quarter" v={data.tickets_last_quarter ?? '—'} />
      </Section>
      {data.services_by_class && Object.keys(data.services_by_class).length > 0 && (
        <Section label="Services by class">
          {Object.entries(data.services_by_class).map(([c, n]) => (
            <Row key={c} k={c} v={fmtN(n as number)} />
          ))}
        </Section>
      )}
      {data.services && data.services.length > 0 && (
        <Section label={`Services (top ${Math.min(20, data.services.length)})`}>
          <ul className="ng-ed-list">
            {data.services.map((s: any) => (
              <li key={s.id}>
                <EntityLinkInline kind="service" id={s.id} open={open} />
                <span className="ng-ed-meta">
                  {' '}· {s.class} · {s.bandwidth_gbps}G ·{' '}
                  <EntityLinkInline kind="pop" id={s.endpoint_a_pop} open={open} />
                  {' → '}
                  <EntityLinkInline kind="pop" id={s.endpoint_b_pop} open={open} />
                  {' · '}{fmtEUR(s.mrc_eur)}/mo
                </span>
              </li>
            ))}
          </ul>
        </Section>
      )}
    </>
  );
}

// ─── Service ───
function ServiceBody({ data, open }: any) {
  return (
    <>
      <div className="ng-ed-tags">
        <Tag>{data.service_class}</Tag>
        <Tag>{data.commercial_tier}</Tag>
        <Tag>{data.bandwidth_gbps} Gbps</Tag>
      </div>
      <Section label="Endpoints + customer">
        <Row k="Customer" v={<EntityLinkInline kind="customer" id={data.customer_id} open={open} />} />
        <Row k="From" v={<EntityLinkInline kind="pop" id={data.endpoint_a_pop} open={open} />} />
        <Row k="To" v={<EntityLinkInline kind="pop" id={data.endpoint_b_pop} open={open} />} />
        <Row k="Hops" v={data.n_hops} />
        <Row k="MRC" v={`${fmtEUR(data.monthly_recurring_charge_eur)}/mo`} />
      </Section>
      <Section label="SLA">
        <Row k="Availability" v={data.sla_availability_pct != null ? `${data.sla_availability_pct}%` : '—'} />
        <Row k="MTTR" v={data.sla_mttr_hours != null ? `${data.sla_mttr_hours}h` : '—'} />
        <Row k="Latency p95 (intra)" v={data.sla_latency_intracontinental != null ? `${data.sla_latency_intracontinental}ms` : '—'} />
        <Row k="Credit per breach" v={data.sla_delivery_credit_pct_per_breach != null ? `${data.sla_delivery_credit_pct_per_breach}%` : '—'} />
        <Row k="Monthly cap" v={data.sla_monthly_cap_pct != null ? `${data.sla_monthly_cap_pct}%` : '—'} />
      </Section>
      {data.current_path && data.current_path.length > 0 && (
        <Section label="Current path">
          <div className="ng-ed-path">
            {(data.current_path as string[]).map((host, i, arr) => (
              <span key={i}>
                <EntityLinkInline kind="device" id={host} open={open} />
                {i < arr.length - 1 && <span className="ng-ed-path-arrow">→</span>}
              </span>
            ))}
          </div>
        </Section>
      )}
    </>
  );
}

// ─── POP ───
function PopBody({ data, open }: any) {
  return (
    <>
      <div className="ng-ed-tags">
        <Tag>{data.n_devices} devices</Tag>
        <Tag>{fmtN(data.n_services)} services</Tag>
        <Tag>{data.n_customers} customers</Tag>
        {data.n_anchor_customers > 0 && <Tag hot>{data.n_anchor_customers} anchor</Tag>}
        {data.active_cuts?.length > 0 && <Tag crit>{data.active_cuts.length} active cut(s)</Tag>}
      </div>
      {data.role_breakdown && Object.keys(data.role_breakdown).length > 0 && (
        <Section label="Devices by role">
          {Object.entries(data.role_breakdown).map(([r, n]) => (
            <Row key={r} k={r} v={n as number} />
          ))}
        </Section>
      )}
      {data.top_anchor_customers?.length > 0 && (
        <Section label="Top anchor customers">
          <ul className="ng-ed-list">
            {data.top_anchor_customers.map((c: any) => (
              <li key={c.customer_id}>
                <EntityLinkInline kind="customer" id={c.customer_id} open={open}>
                  {c.name}
                </EntityLinkInline>
                <span className="ng-ed-meta"> — {c.n_services} services</span>
              </li>
            ))}
          </ul>
        </Section>
      )}
      {data.active_cuts?.length > 0 && (
        <Section label="Active cuts touching this POP">
          <ul className="ng-ed-list">
            {data.active_cuts.map((l: string) => (
              <li key={l}><EntityLinkInline kind="link" id={l} open={open} /></li>
            ))}
          </ul>
        </Section>
      )}
    </>
  );
}

// ─── Device ───
function DeviceBody({ data, open }: any) {
  return (
    <>
      <div className="ng-ed-tags">
        {data.role && <Tag>{data.role}</Tag>}
        {data.vendor && <Tag>{data.vendor}</Tag>}
        {data.pop && <Tag>POP: {data.pop}</Tag>}
        {data.open_incidents?.length > 0 && <Tag crit>{data.open_incidents.length} open INC</Tag>}
      </div>
      <Section label="Details">
        <Row k="POP" v={data.pop ? <EntityLinkInline kind="pop" id={data.pop} open={open} /> : '—'} />
        <Row k="Site" v={data.site_id ?? '—'} />
        <Row k="Services traversing" v={fmtN(data.n_services_traversing)} />
      </Section>
      {data.open_incidents?.length > 0 && (
        <Section label="Open incidents">
          <ul className="ng-ed-list">
            {data.open_incidents.map((i: any) => (
              <li key={i.inc_id}>
                <EntityLinkInline kind="incident" id={i.inc_id} open={open} />
                <span className="ng-ed-meta"> — {i.state} — {i.short_description}</span>
              </li>
            ))}
          </ul>
        </Section>
      )}
      {data.top_services?.length > 0 && (
        <Section label="Top services on this device">
          <ul className="ng-ed-list">
            {data.top_services.map((s: any) => (
              <li key={s.id}>
                <EntityLinkInline kind="service" id={s.id} open={open} />
                <span className="ng-ed-meta">
                  {' '}· {s.class} · {s.bandwidth_gbps}G · cust <EntityLinkInline kind="customer" id={s.customer_id} open={open} />
                </span>
              </li>
            ))}
          </ul>
        </Section>
      )}
    </>
  );
}

// ─── Link ───
function LinkBody({ data, open }: any) {
  const util = data.utilisation_pct;
  const utilClass = util == null ? '' : util >= 85 ? 'crit' : util >= 65 ? 'warn' : 'ok';
  return (
    <>
      <div className="ng-ed-tags">
        {data.link_type && <Tag>{data.link_type}</Tag>}
        {data.capacity_gbps > 0 && <Tag>{data.capacity_gbps}G</Tag>}
        {util != null && <Tag warn={util >= 65} crit={util >= 85}>{util}% util</Tag>}
        {data.carrier_id && <Tag>{data.carrier_id}</Tag>}
      </div>
      <Section label="Endpoints">
        <Row k="A" v={<EntityLinkInline kind="device" id={data.endpoint_a} open={open} />} />
        <Row k="B" v={<EntityLinkInline kind="device" id={data.endpoint_b} open={open} />} />
        <Row k="POPs" v={data.pop_pair} />
        <Row k="Type" v={data.link_type ?? '—'} />
        <Row k="Latency" v={data.latency_ms != null ? `${data.latency_ms.toFixed(2)}ms` : '—'} />
        <Row k="ISIS metric" v={data.isis_metric ?? '—'} />
      </Section>
      <Section label="Capacity">
        <Row k="Total" v={`${data.capacity_gbps}G`} />
        <Row k="Committed" v={`${data.committed_gbps_all_tenants}G`} />
        <Row k={<span className={utilClass}>Utilisation</span>} v={util != null ? `${util}%` : '—'} />
        {data.per_class_committed_gbps && (
          <>
            {Object.entries(data.per_class_committed_gbps).map(([c, g]) => (
              <Row key={c} k={`  ${c}`} v={`${g}G`} />
            ))}
          </>
        )}
      </Section>
      {data.reliability_90d_pct != null && (
        <Section label="Reliability">
          <Row k="Projected 90d" v={`${data.reliability_90d_pct}%`} />
        </Section>
      )}
      {data.top_services?.length > 0 && (
        <Section label="Top services traversing">
          <ul className="ng-ed-list">
            {data.top_services.map((s: any) => (
              <li key={s.id}>
                <EntityLinkInline kind="service" id={s.id} open={open} />
                <span className="ng-ed-meta">
                  {' '}· {s.class} · {s.bandwidth_gbps}G · cust <EntityLinkInline kind="customer" id={s.customer_id} open={open} />
                </span>
              </li>
            ))}
          </ul>
        </Section>
      )}
    </>
  );
}

// ─── Incident ───
function IncidentBody({ data, open }: any) {
  return (
    <>
      <div className="ng-ed-tags">
        <Tag warn={data.state === 'in_progress'} crit={data.state === 'new'}>{data.state}</Tag>
        {data.field_engineer_dispatched && <Tag hot>engineer on-site</Tag>}
        <Tag>{data.age_minutes}m old</Tag>
      </div>
      <p className="ng-ed-desc">{data.short_description}</p>
      {data.affected_link_ids?.length > 0 && (
        <Section label="Affected links">
          <ul className="ng-ed-list">
            {data.affected_link_ids.map((l: string) => (
              <li key={l}><EntityLinkInline kind="link" id={l} open={open} /></li>
            ))}
          </ul>
        </Section>
      )}
      {data.affected_device_hostnames?.length > 0 && (
        <Section label="Affected devices">
          <ul className="ng-ed-list">
            {data.affected_device_hostnames.map((d: string) => (
              <li key={d}><EntityLinkInline kind="device" id={d} open={open} /></li>
            ))}
          </ul>
        </Section>
      )}
    </>
  );
}

// ─── Change ticket ───
function ChangeBody({ data, open }: any) {
  return (
    <>
      <div className="ng-ed-tags">
        <Tag>{data.state}</Tag>
        {data.requires_two_person_approval && (
          <Tag warn={(data.approvers?.length ?? 0) < 2}>
            2-person · {(data.approvers?.length ?? 0)}/2
          </Tag>
        )}
      </div>
      <p className="ng-ed-desc">{data.summary}</p>
      <Section label="Details">
        <Row k="Customer" v={<EntityLinkInline kind="customer" id={data.customer_id} open={open} />} />
        <Row k="Service" v={<EntityLinkInline kind="service" id={data.service_id} open={open} />} />
        <Row k="Operator" v={data.operator ?? '—'} />
        <Row k="Window start" v={fmtLocal(data.requested_window_start)} />
        <Row k="Window end" v={fmtLocal(data.requested_window_end)} />
        <Row k="Created" v={fmtLocal(data.created_at)} />
      </Section>
    </>
  );
}

// ─── shared little bits ───
function Section({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <section className="ng-ed-section">
      <h3>{label}</h3>
      <div>{children}</div>
    </section>
  );
}

function Row({ k, v }: { k: React.ReactNode; v: React.ReactNode }) {
  return (
    <div className="ng-ed-row">
      <span className="ng-ed-row-k">{k}</span>
      <span className="ng-ed-row-v">{v}</span>
    </div>
  );
}

function Tag({
  children, hot, warn, crit,
}: { children: React.ReactNode; hot?: boolean; warn?: boolean; crit?: boolean }) {
  const cls = crit ? 'ng-ed-tag crit' : warn ? 'ng-ed-tag warn' : hot ? 'ng-ed-tag hot' : 'ng-ed-tag';
  return <span className={cls}>{children}</span>;
}

function EntityLinkInline({
  kind, id, open, children,
}: {
  kind: EntityKind; id: string; open: (kind: EntityKind, id: string) => void;
  children?: React.ReactNode;
}) {
  return (
    <a
      href="#" className="ng-entlink"
      onClick={(e) => { e.preventDefault(); open(kind, id); }}
    >
      {children ?? id}
    </a>
  );
}

function fmtLocal(iso: string | null | undefined): string {
  if (!iso) return '—';
  try {
    const d = new Date(iso);
    return d.toLocaleString(undefined, {
      month: 'short', day: 'numeric',
      hour: '2-digit', minute: '2-digit',
    });
  } catch { return '—'; }
}
