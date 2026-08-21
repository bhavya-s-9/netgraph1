import { useEffect, useState } from 'react';
import { Link, NavLink, useLocation, useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';

import { agentsAPI, dashboardAPI, discussionsAPI, type DiscussionSummary } from '../../lib/api';
import { CommandPalette } from './CommandPalette';

// NOC-oriented shell — dashboard-first, keyboard-first, chat is a
// destination not the whole app.
export function Shell({ children }: { children: React.ReactNode }) {
  const [collapsed, setCollapsed] = useState<boolean>(() => {
    try { return localStorage.getItem('netgraph.sidebar_collapsed') === '1'; }
    catch { return false; }
  });
  const [paletteOpen, setPaletteOpen] = useState(false);

  const toggle = () => {
    setCollapsed((c) => {
      const next = !c;
      try { localStorage.setItem('netgraph.sidebar_collapsed', next ? '1' : '0'); }
      catch { /* ignore */ }
      return next;
    });
  };

  // Global Ctrl/Cmd+K opens palette. Also `/` when nothing else has focus.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const meta = e.ctrlKey || e.metaKey;
      if (meta && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setPaletteOpen(true);
      }
      if (meta && e.key === 'b') {
        e.preventDefault();
        toggle();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
    // toggle is stable enough for a global listener — keep deps empty.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Listen for the "open command palette" event fired by the sidebar search button.
  useEffect(() => {
    const openIt = () => setPaletteOpen(true);
    window.addEventListener('ng:open-palette', openIt);
    return () => window.removeEventListener('ng:open-palette', openIt);
  }, []);

  return (
    <div className="ng-app" data-bs-theme="dark">
      <CommandPalette open={paletteOpen} onClose={() => setPaletteOpen(false)} />
      <div className={`ng-below ${collapsed ? 'sidebar-collapsed' : ''}`}>
        <aside className="ng-sidebar-gpt">
          <SidebarHeader onToggle={toggle} onSearch={() => setPaletteOpen(true)} />
          <PrimaryNav />
          <NewChatButton />
          <AgentsNav />
          <RecentsSection />
          <SidebarFooter />
        </aside>

        <main className="ng-main">{children}</main>
      </div>
    </div>
  );
}

function SidebarHeader({
  onToggle, onSearch,
}: { onToggle: () => void; onSearch: () => void }) {
  return (
    <div className="ng-sidebar-header">
      <Link to="/" className="ng-brand-mini" title="Netgraph">
        <span className="ng-logo-round">N</span>
        <span className="ng-brand-text">Netgraph</span>
      </Link>
      <div className="ng-sidebar-header-tools">
        <button
          type="button"
          className="ng-icon-btn"
          title="Command palette (Ctrl+K)"
          onClick={onSearch}
        >
          <span className="ms">search</span>
        </button>
        <button
          type="button"
          className="ng-icon-btn"
          onClick={onToggle}
          title="Toggle sidebar (Ctrl+B)"
        >
          <span className="ms">left_panel_close</span>
        </button>
      </div>
    </div>
  );
}

function PrimaryNav() {
  // Poll the summary so the Faults badge stays fresh without a manual refetch.
  const q = useQuery({
    queryKey: ['dashboard', 'summary'],
    queryFn: dashboardAPI.summary,
    refetchInterval: 20_000,
    staleTime: 15_000,
  });
  const nCuts = q.data?.active_faults.n_cuts ?? 0;
  const sev = q.data?.severity ?? 'good';
  return (
    <nav className="ng-primary-nav">
      <NavLink to="/" end className="ng-nav-item">
        <span className="ms">dashboard</span>
        <span className="ng-nav-label">Dashboard</span>
        {sev !== 'good' && (
          <span className={`ng-nav-dot ${sev}`} title={`Status: ${sev}`} />
        )}
      </NavLink>
      <NavLink to="/faults" className="ng-nav-item">
        <span className="ms">report</span>
        <span className="ng-nav-label">Fault queue</span>
        {nCuts > 0 && (
          <span className="ng-nav-badge critical" title="Active faults">
            {nCuts}
          </span>
        )}
      </NavLink>
      <NavLink to="/chat" className="ng-nav-item">
        <span className="ms">chat</span>
        <span className="ng-nav-label">Chat</span>
      </NavLink>
      <NavLink to="/topology" className="ng-nav-item">
        <span className="ms">public</span>
        <span className="ng-nav-label">Topology</span>
      </NavLink>
    </nav>
  );
}

function NewChatButton() {
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  const create = async () => {
    if (busy) return;
    setBusy(true);
    try {
      const d = await discussionsAPI.create({});
      window.dispatchEvent(new CustomEvent('ng:discussions-changed'));
      navigate(`/chat/${d.id}`);
    } catch {
      navigate('/chat');
    } finally {
      setBusy(false);
    }
  };
  return (
    <button
      type="button"
      className="ng-nav-item ng-newchat"
      onClick={create}
      disabled={busy}
      title="Start a new persistent chat"
    >
      <span className="ms">edit_square</span>
      <span className="ng-nav-label">New chat</span>
    </button>
  );
}

function AgentsNav() {
  const [agents, setAgents] = useState<Array<{ name: string; description: string }>>([]);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    agentsAPI.list()
      .then((j) => setAgents(j.agents ?? []))
      .catch(() => setAgents([]));
  }, []);
  return (
    <>
      <button
        type="button"
        className={`ng-nav-item${open ? ' expanded' : ''}`}
        onClick={() => setOpen((o) => !o)}
      >
        <span className="ms">smart_toy</span>
        <span className="ng-nav-label">Agents</span>
        <span className="ng-caret">{open ? '▾' : '▸'}</span>
      </button>
      {open && (
        <ul className="ng-agent-list">
          {agents.length === 0 && <li className="ng-agent-empty">Loading…</li>}
          {agents.map((a) => (
            <li key={a.name}>
              <NavLink
                to={`/chat?agent=${encodeURIComponent(a.name)}`}
                className={({ isActive }) => `ng-agent-item${isActive ? ' active' : ''}`}
                title={a.description}
              >
                {formatAgentName(a.name)}
              </NavLink>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

function RecentsSection() {
  const location = useLocation();
  const navigate = useNavigate();
  const [discussions, setDiscussions] = useState<DiscussionSummary[]>([]);
  const [loading, setLoading] = useState(true);

  const refresh = async () => {
    try {
      const j = await discussionsAPI.list();
      setDiscussions(j.discussions);
    } catch {
      setDiscussions([]);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    refresh();
    const onChange = () => refresh();
    window.addEventListener('ng:discussions-changed', onChange);
    return () => window.removeEventListener('ng:discussions-changed', onChange);
  }, []);

  const del = async (id: string, e: React.MouseEvent) => {
    e.preventDefault(); e.stopPropagation();
    if (!confirm('Delete this discussion?')) return;
    await discussionsAPI.delete(id);
    if (location.pathname === `/chat/${id}`) navigate('/chat');
    refresh();
  };

  return (
    <div className="ng-recents">
      <div className="ng-recents-header">Recents</div>
      <ul className="ng-recent-list">
        {loading && <li className="ng-recent-hint">Loading…</li>}
        {!loading && discussions.length === 0 && (
          <li className="ng-recent-hint">No recent chats.</li>
        )}
        {discussions.map((d) => (
          <li key={d.id}>
            <NavLink
              to={`/chat/${d.id}`}
              className={({ isActive }) => `ng-recent-item${isActive ? ' active' : ''}`}
              title={`${d.turn_count} turn(s)`}
            >
              <span className="ng-recent-title">{d.title || 'Untitled'}</span>
              <button
                type="button"
                className="ng-recent-del"
                onClick={(e) => del(d.id, e)}
                title="Delete"
              >
                <span className="ms sm">close</span>
              </button>
            </NavLink>
          </li>
        ))}
      </ul>
    </div>
  );
}

function SidebarFooter() {
  return (
    <div className="ng-sidebar-footer">
      <div className="ng-userblock">
        <span className="ng-avatar-gpt">MO</span>
        <span className="ng-who">
          M. Okafor
          <span className="ng-role">EP Operator</span>
        </span>
      </div>
      <div className="ng-shortcut-hint">
        <kbd>Ctrl</kbd><kbd>K</kbd> palette · <kbd>Ctrl</kbd><kbd>B</kbd> sidebar
      </div>
    </div>
  );
}

function formatAgentName(raw: string): string {
  return raw
    .split('_')
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(' ');
}
