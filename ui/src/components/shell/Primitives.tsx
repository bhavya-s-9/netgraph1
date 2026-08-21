import { useEffect, useState } from 'react';

// ─────────────────────────── Severity badge ───────────────────────────

type Sev = 'ok' | 'good' | 'warn' | 'critical' | 'crit' | 'info' | 'neutral';

export function SevBadge({
  sev = 'neutral', label, nodot,
}: { sev?: Sev; label: string; nodot?: boolean }) {
  const cls = `badge ${sev !== 'neutral' ? `sev-${sev}` : ''} ${nodot ? 'nodot' : ''}`.trim();
  return <span className={cls}>{label}</span>;
}

// ─────────────────────────── KPI tile ───────────────────────────

export function KpiTile({
  label, icon, value, sub, sev = 'neutral', onClick,
}: {
  label: string; icon?: string;
  value: React.ReactNode;
  sub?: React.ReactNode;
  sev?: Sev;
  onClick?: () => void;
}) {
  const cls = `kpi ${sev !== 'neutral' ? `sev-${sev}` : ''}`.trim();
  return (
    <div className={cls} onClick={onClick} role={onClick ? 'button' : undefined}>
      <div className="label">
        {icon && <span className="ms">{icon}</span>}
        {label}
      </div>
      <div className="num">{value}</div>
      {sub && <div className="sub">{sub}</div>}
    </div>
  );
}

// ─────────────────────────── Status dot ───────────────────────────

export function StatusDot({ sev }: { sev: 'ok' | 'critical' | 'warn' | 'neutral' }) {
  return <span className={`status-dot ${sev}`} />;
}

// ─────────────────────────── Push state badge ───────────────────────────

export type PushState =
  | 'succeeded' | 'rolled_back' | 'failed' | 'rejected' | 'in_progress';

const PUSH_ICONS: Record<PushState, string> = {
  succeeded:   'check_circle',
  rolled_back: 'undo',
  failed:      'error',
  rejected:    'block',
  in_progress: 'sync',
};
const PUSH_LABELS: Record<PushState, string> = {
  succeeded:   'Succeeded',
  rolled_back: 'Rolled back',
  failed:      'Failed',
  rejected:    'Rejected',
  in_progress: 'In progress',
};

export function PushStateBadge({ state }: { state: PushState }) {
  return (
    <span className={`state-badge ${state}`}>
      <span className="ms">{PUSH_ICONS[state]}</span>
      {PUSH_LABELS[state]}
    </span>
  );
}

// ─────────────────────────── Breach countdown ───────────────────────────

export function CountdownToBreach({ breachAt }: { breachAt: string | null }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, []);
  if (!breachAt) return <span className="countdown muted">—</span>;
  const t = new Date(breachAt).getTime() - now;
  if (t <= 0) {
    return <span className="countdown urgent">BREACHED</span>;
  }
  const totalSec = Math.floor(t / 1000);
  const h = Math.floor(totalSec / 3600);
  const m = Math.floor((totalSec % 3600) / 60);
  const s = totalSec % 60;
  const cls = t < 15 * 60_000 ? 'urgent' : t < 60 * 60_000 ? 'soon' : '';
  const pad = (n: number) => n.toString().padStart(2, '0');
  return (
    <span className={`countdown ${cls}`}>
      {pad(h)}:{pad(m)}:{pad(s)}
    </span>
  );
}

// ─────────────────────────── Drawer ───────────────────────────

interface DrawerProps {
  open: boolean;
  onClose: () => void;
  id: string;
  badge?: React.ReactNode;
  children: React.ReactNode;
  footer?: React.ReactNode;
}

export function Drawer({ open, onClose, id, badge, children, footer }: DrawerProps) {
  useEffect(() => {
    if (!open) return;
    const handler = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <>
      <div className="ep-scrim" onClick={onClose} />
      <aside className="ep-drawer" role="dialog" aria-modal="true">
        <header>
          <h2>{id}</h2>
          {badge}
          <button className="closer btn ghost small" onClick={onClose}>
            <span className="ms sm">close</span>
          </button>
        </header>
        <div className="body">{children}</div>
        {footer && <footer>{footer}</footer>}
      </aside>
    </>
  );
}

// ─────────────────────────── Toast host ───────────────────────────

export interface Toast {
  id: string;
  text: string;
  sev?: 'ok' | 'crit' | 'neutral';
  icon?: string;
}

interface ToastHostProps { toasts: Toast[]; }

export function ToastHost({ toasts }: ToastHostProps) {
  return (
    <div className="ep-toast-host">
      {toasts.map((t) => (
        <div key={t.id} className={`ep-toast ${t.sev ? `sev-${t.sev}` : ''}`}>
          {t.icon && <span className="ms">{t.icon}</span>}
          <span>{t.text}</span>
        </div>
      ))}
    </div>
  );
}

// ─────────────────────────── Abs UTC formatter ───────────────────────────

export function formatAbsUtc(iso: string | Date): string {
  const d = iso instanceof Date ? iso : new Date(iso);
  if (Number.isNaN(d.getTime())) return '—';
  const p = (n: number) => n.toString().padStart(2, '0');
  return (
    `${d.getUTCFullYear()}-${p(d.getUTCMonth() + 1)}-${p(d.getUTCDate())} ` +
    `${p(d.getUTCHours())}:${p(d.getUTCMinutes())} UTC`
  );
}
