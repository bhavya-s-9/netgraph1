// Pill row showing currently-scoped devices, services, situations. Each
// pill carries an × to remove. Reads from chat_scope_store. Per Iter 13
// auto-population rules in docs_netgraph/00-iteration_status.md.

import { useChatScope, type ScopeKind } from "../../lib/chat_scope_store";

const KIND_STYLE: Record<ScopeKind, string> = {
  device: "border-[var(--accent)] text-[var(--accent)]",
  service: "border-[var(--severity-medium)] text-[var(--severity-medium)]",
  situation: "border-[var(--severity-high)] text-[var(--severity-high)]",
};

const KIND_PREFIX: Record<ScopeKind, string> = {
  device: "dev",
  service: "svc",
  situation: "sit",
};

export default function ScopeChips() {
  const items = useChatScope((s) => s.items);
  const remove = useChatScope((s) => s.remove);
  const clear = useChatScope((s) => s.clear);

  if (items.length === 0) {
    return (
      <div className="text-xs text-text-muted px-2 py-1">
        Scope empty. Click a device on Map, a situation on Operations, or open
        a customer to auto-scope this chat.
      </div>
    );
  }

  return (
    <div className="flex flex-wrap gap-1 px-2 py-1 border-b border-bg-tertiary">
      {items.map((item) => (
        <span
          key={`${item.kind}:${item.id}`}
          className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs bg-bg-secondary ${KIND_STYLE[item.kind]}`}
        >
          <span className="opacity-60 uppercase">{KIND_PREFIX[item.kind]}</span>
          <span className="font-mono">{item.label ?? item.id}</span>
          <button
            type="button"
            aria-label={`Remove ${item.kind} ${item.id} from chat scope`}
            onClick={() => remove(item.kind, item.id)}
            className="hover:text-text-primary"
          >
            ×
          </button>
        </span>
      ))}
      {items.length > 1 && (
        <button
          type="button"
          onClick={clear}
          className="text-xs text-text-muted hover:text-text-primary px-2"
        >
          Clear all
        </button>
      )}
    </div>
  );
}
