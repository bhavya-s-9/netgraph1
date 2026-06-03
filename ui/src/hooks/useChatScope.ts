// Tab-aware scope auto-population. Per Iter 13 mapping in
// docs_netgraph/00-iteration_status.md:
//   Map           → clicked / box-selected devices
//   Operations    → clicked Situation (device + customer + site)
//   Diagnostics   → drill-down situation + evidence-chain devices
//   What-If       → scenario subjects
//   Customer Ops  → customer + services + carrying devices
//   Upgrade Roadmap → clicked link
//
// Tabs already push items into chat_scope_store on click; this hook is
// the read side: it exposes the current scope + a stable string key
// (route + sorted-ids) so useChatSession can shard conversations per
// (route, scope) pair.

import { useLocation } from "react-router-dom";

import {
  useChatScope as useChatScopeStore,
  type ScopeItem,
} from "../lib/chat_scope_store";
import type { ChatScopeRef } from "../types/chat";

export interface ResolvedChatScope {
  route: string;
  items: ScopeItem[];
  ref: ChatScopeRef;
  key: string;
}

function buildRef(items: ScopeItem[]): ChatScopeRef {
  const ref: ChatScopeRef = {};
  for (const item of items) {
    if (item.kind === "device") {
      (ref.devices ??= []).push(item.id);
    } else if (item.kind === "service") {
      (ref.services ??= []).push(item.id);
    } else if (item.kind === "situation") {
      (ref.situations ??= []).push(item.id);
    }
  }
  return ref;
}

function scopeKey(route: string, items: ScopeItem[]): string {
  if (items.length === 0) return `${route}::empty`;
  const sorted = [...items]
    .map((i) => `${i.kind}:${i.id}`)
    .sort()
    .join(",");
  return `${route}::${sorted}`;
}

export function useResolvedChatScope(): ResolvedChatScope {
  const items = useChatScopeStore((s) => s.items);
  const location = useLocation();
  return {
    route: location.pathname,
    items,
    ref: buildRef(items),
    key: scopeKey(location.pathname, items),
  };
}
