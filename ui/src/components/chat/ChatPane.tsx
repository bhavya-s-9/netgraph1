// Persistent right drawer chat pane. Per docs_netgraph/00-iteration_status.md
// § Iter 13 (Decision 3, 2026-06-01): hybrid chat-pane, NOT a chat-first
// rewrite. 9 tabs stay; pane sits beside the route outlet and auto-scopes
// from active tab context. Open/closed state persists across route
// changes; conversation history is sharded per (route, scope) by
// useChatSession so drilling between tabs preserves each tab's chat.
//
// Backend wiring: agentsAPI.chatStream() hits the live /agents/chat/stream
// endpoint (Iter 12 NL-intent router → specialist agent → LLM).

import { useEffect, useRef, useState } from "react";
import { useLocation } from "react-router-dom";

import ScopeChips from "./ScopeChips";
import PromptTiles from "./PromptTiles";
import ChatInput from "./ChatInput";
import AssistantMessage from "./AssistantMessage";
import MarkdownBubble from "./MarkdownBubble";
import TrustPanel, { MOCK_TRUST } from "../trust/TrustPanel";
import { useChatSession } from "../../hooks/useChatSession";

const STORAGE_KEY_OPEN = "ng.chatPane.open";

function loadOpen(): boolean {
  if (typeof window === "undefined") return true;
  try {
    const v = window.localStorage.getItem(STORAGE_KEY_OPEN);
    return v === null ? true : v === "1";
  } catch {
    return true;
  }
}

export default function ChatPane() {
  const [open, setOpen] = useState<boolean>(loadOpen);
  const [trustOpen, setTrustOpen] = useState(false);
  const location = useLocation();
  const listRef = useRef<HTMLDivElement>(null);
  const session = useChatSession();

  useEffect(() => {
    try {
      window.localStorage.setItem(STORAGE_KEY_OPEN, open ? "1" : "0");
    } catch {
      // Private browsing mode — best-effort persistence.
    }
  }, [open]);

  useEffect(() => {
    const el = listRef.current;
    if (!el) return;
    const isNearBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 100;
    if (isNearBottom) el.scrollTop = el.scrollHeight;
  }, [session.messages]);

  if (!open) {
    return (
      <button
        type="button"
        onClick={() => setOpen(true)}
        aria-label="Open chat pane"
        className="fixed right-0 top-1/2 -translate-y-1/2 z-20 bg-bg-secondary border border-bg-tertiary rounded-l-md px-2 py-3 text-xs text-text-muted hover:text-text-primary"
      >
        Chat
      </button>
    );
  }

  return (
    <aside
      className="relative w-[380px] shrink-0 border-l border-bg-tertiary bg-bg-primary flex flex-col"
      aria-label="Chat pane"
    >
      <header className="flex items-center justify-between border-b border-bg-tertiary px-3 py-2">
        <div className="text-sm font-semibold">Ask Netgraph</div>
        <div className="flex items-center gap-2">
          {session.messages.length > 0 && (
            <button
              type="button"
              onClick={session.reset}
              aria-label="New conversation"
              className="text-xs text-text-muted hover:text-text-primary"
            >
              New
            </button>
          )}
          <button
            type="button"
            onClick={() => setTrustOpen(true)}
            aria-label="Open trust panel"
            className="text-xs text-text-muted hover:text-text-primary border border-bg-tertiary rounded px-2 py-0.5"
          >
            Trust
          </button>
          <button
            type="button"
            onClick={() => setOpen(false)}
            aria-label="Collapse chat pane"
            className="text-text-muted hover:text-text-primary text-xs"
          >
            Collapse →
          </button>
        </div>
      </header>
      <ScopeChips />
      <div ref={listRef} className="flex-1 overflow-y-auto px-2 py-2">
        {session.messages.length === 0 ? (
          <PromptTiles
            route={location.pathname}
            onPick={(prompt) => session.send(prompt, "concise")}
          />
        ) : (
          <div className="flex flex-col gap-3">
            {session.messages.map((m) =>
              m.role === "user" ? (
                <MarkdownBubble key={m.id} role="user" content={m.text ?? ""} />
              ) : (
                <AssistantMessage
                  key={m.id}
                  message={m}
                  onFeedback={session.setFeedback}
                />
              ),
            )}
          </div>
        )}
      </div>
      <ChatInput onSend={session.send} disabled={session.streaming} />
      {trustOpen && (
        <TrustPanel metrics={MOCK_TRUST} onClose={() => setTrustOpen(false)} />
      )}
    </aside>
  );
}
