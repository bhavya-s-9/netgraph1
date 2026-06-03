// Chat scope store. Per docs_netgraph/00-iteration_status.md § Iter 13:
// chat pane auto-populates scope from active tab context (Map click,
// Operations situation row, Diagnostics drill-down, etc.). Operator
// can also remove pills manually via the × on each ScopeChip.

import { create } from "zustand";

export type ScopeKind = "device" | "service" | "situation";

export interface ScopeItem {
  kind: ScopeKind;
  id: string;            // hostname | service_id | situation_id
  label?: string;        // optional display override
  source?: string;       // tab name that pushed it (debug + dedup hint)
}

interface ChatScopeState {
  items: ScopeItem[];
  add: (item: ScopeItem) => void;
  remove: (kind: ScopeKind, id: string) => void;
  clear: () => void;
  replace: (items: ScopeItem[]) => void;
  has: (kind: ScopeKind, id: string) => boolean;
}

function sameKey(a: ScopeItem, kind: ScopeKind, id: string) {
  return a.kind === kind && a.id === id;
}

export const useChatScope = create<ChatScopeState>((set, get) => ({
  items: [],
  add: (item) =>
    set((s) =>
      s.items.some((x) => sameKey(x, item.kind, item.id))
        ? s
        : { items: [...s.items, item] },
    ),
  remove: (kind, id) =>
    set((s) => ({ items: s.items.filter((x) => !sameKey(x, kind, id)) })),
  clear: () => set({ items: [] }),
  replace: (items) => set({ items }),
  has: (kind, id) => get().items.some((x) => sameKey(x, kind, id)),
}));

export function selectDevices(s: ChatScopeState): string[] {
  return s.items.filter((x) => x.kind === "device").map((x) => x.id);
}
export function selectServices(s: ChatScopeState): string[] {
  return s.items.filter((x) => x.kind === "service").map((x) => x.id);
}
export function selectSituations(s: ChatScopeState): string[] {
  return s.items.filter((x) => x.kind === "situation").map((x) => x.id);
}
