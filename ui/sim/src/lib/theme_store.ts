// Light/dark theme toggle. Defaults to dark (NOC default). Persisted to
// localStorage so it survives reloads. Applies `data-theme="light"` to
// <html>; the CSS variables in styles/theme.css pick up the rest.

import { useEffect } from "react";
import { create } from "zustand";

type Theme = "dark" | "light";
const STORAGE_KEY = "netgraph-sim:theme";

interface ThemeState {
  theme: Theme;
  toggle: () => void;
  set: (t: Theme) => void;
}

function initial(): Theme {
  if (typeof window === "undefined") return "dark";
  const stored = window.localStorage.getItem(STORAGE_KEY);
  if (stored === "light" || stored === "dark") return stored;
  return "dark";
}

export const useThemeStore = create<ThemeState>((set) => ({
  theme: initial(),
  toggle: () =>
    set((prev) => {
      const next: Theme = prev.theme === "dark" ? "light" : "dark";
      window.localStorage.setItem(STORAGE_KEY, next);
      return { theme: next };
    }),
  set: (t) => {
    window.localStorage.setItem(STORAGE_KEY, t);
    set({ theme: t });
  },
}));

export function useApplyTheme() {
  const theme = useThemeStore((s) => s.theme);
  useEffect(() => {
    if (theme === "light") {
      document.documentElement.setAttribute("data-theme", "light");
    } else {
      document.documentElement.removeAttribute("data-theme");
    }
  }, [theme]);
}
