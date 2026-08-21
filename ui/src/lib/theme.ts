// Theme management -- light (default) + dark (deep navy). Persisted to
// localStorage and applied via `data-theme` on <html>.

import { useEffect, useState } from 'react';

export type Theme = 'light' | 'dark';

const KEY = 'netgraph.theme';

export function readTheme(): Theme {
  try {
    const stored = localStorage.getItem(KEY);
    if (stored === 'dark' || stored === 'light') return stored;
  } catch { /* ignore */ }
  // Default = follow OS preference once on first visit
  if (typeof window !== 'undefined' && window.matchMedia?.('(prefers-color-scheme: dark)').matches) {
    return 'dark';
  }
  return 'light';
}

export function applyTheme(theme: Theme): void {
  document.documentElement.setAttribute('data-theme', theme);
}

export function useTheme(): [Theme, (next: Theme) => void] {
  const [theme, setThemeState] = useState<Theme>(() => readTheme());
  useEffect(() => { applyTheme(theme); }, [theme]);
  const setTheme = (next: Theme) => {
    setThemeState(next);
    try { localStorage.setItem(KEY, next); } catch { /* ignore */ }
  };
  return [theme, setTheme];
}
