// Multi-conversation chat sessions per (route, scope). Per Iter 13 E5
// — operator drilling between Map → Operations → Diagnostics should
// not lose what they asked in each tab. We shard messages by the
// useResolvedChatScope `key` and persist to sessionStorage so a tab
// refresh keeps the active session but a new browser window starts
// fresh (avoids cross-window scope confusion).

import { useCallback, useEffect, useMemo, useState } from "react";

import { agentsAPI } from "../lib/api";
import type {
  ChatAssistantPayload,
  ChatMessage,
  ChatModel,
  ChatRequest,
} from "../types/chat";

import { useResolvedChatScope } from "./useChatScope";

const STORAGE_PREFIX = "ng.chat.session.";
const SESSION_ID_PREFIX = "ng.chat.session_id.";

function load(key: string): ChatMessage[] {
  if (typeof window === "undefined") return [];
  try {
    const raw = window.sessionStorage.getItem(STORAGE_PREFIX + key);
    return raw ? (JSON.parse(raw) as ChatMessage[]) : [];
  } catch {
    return [];
  }
}

function save(key: string, msgs: ChatMessage[]) {
  if (typeof window === "undefined") return;
  try {
    window.sessionStorage.setItem(STORAGE_PREFIX + key, JSON.stringify(msgs));
  } catch {
    // Quota exceeded — best-effort persistence only.
  }
}

// One UUID per (route, scope) tuple so the backend can stitch turns
// together via its session_id. We can't reuse `scope.key` directly
// because the backend's `session_id` field is typed as UUID — feeding
// it our composite "route|hash" string used to 422 every chat call.
function loadOrMintSessionId(key: string): string {
  if (typeof window === "undefined") return crypto.randomUUID();
  const storageKey = SESSION_ID_PREFIX + key;
  try {
    const existing = window.sessionStorage.getItem(storageKey);
    if (existing) return existing;
    const fresh = crypto.randomUUID();
    window.sessionStorage.setItem(storageKey, fresh);
    return fresh;
  } catch {
    return crypto.randomUUID();
  }
}

function newId(prefix: string): string {
  return `${prefix}-${crypto.randomUUID()}`;
}

interface UseChatSessionResult {
  sessionId: string;
  route: string;
  messages: ChatMessage[];
  send: (prompt: string, model: ChatModel) => Promise<void>;
  setFeedback: (id: string, value: "up" | "down") => void;
  reset: () => void;
  streaming: boolean;
}

export function useChatSession(): UseChatSessionResult {
  const scope = useResolvedChatScope();
  const [messages, setMessages] = useState<ChatMessage[]>(() => load(scope.key));
  const [streaming, setStreaming] = useState(false);

  // Swap visible messages when the scope-key changes (tab nav / scope
  // pill add / clear). We don't clear the underlying store — switching
  // back restores the prior conversation.
  useEffect(() => {
    setMessages(load(scope.key));
  }, [scope.key]);

  useEffect(() => {
    save(scope.key, messages);
  }, [scope.key, messages]);

  const send = useCallback(
    async (prompt: string, model: ChatModel) => {
      const text = prompt.trim();
      if (!text || streaming) return;
      const userMsg: ChatMessage = {
        id: newId("u"),
        role: "user",
        ts: Date.now(),
        text,
      };
      const placeholderId = newId("a");
      const placeholder: ChatMessage = {
        id: placeholderId,
        role: "assistant",
        ts: Date.now() + 1,
        text: "",
        streaming: true,
      };
      setMessages((prev) => [...prev, userMsg, placeholder]);
      setStreaming(true);

      const req: ChatRequest = {
        prompt: text,
        scope_devices: scope.ref.devices ?? [],
        session_id: loadOrMintSessionId(scope.key),
        reasoning_mode: model,
        tab: scope.route,
      };

      try {
        let buffered = "";
        let finalPayload: ChatAssistantPayload | null = null;
        for await (const ev of agentsAPI.chatStream(req)) {
          if (ev.type === "token" && ev.delta) {
            buffered += ev.delta;
            setMessages((prev) =>
              prev.map((m) =>
                m.id === placeholderId ? { ...m, text: buffered } : m,
              ),
            );
          } else if (ev.type === "payload" && ev.payload) {
            finalPayload = ev.payload;
          } else if (ev.type === "error" && ev.error) {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === placeholderId
                  ? { ...m, streaming: false, error: ev.error }
                  : m,
              ),
            );
            break;
          }
        }
        setMessages((prev) =>
          prev.map((m) =>
            m.id === placeholderId
              ? {
                  ...m,
                  streaming: false,
                  text: finalPayload?.markdown_response ?? buffered,
                  payload: finalPayload ?? undefined,
                }
              : m,
          ),
        );
      } catch (e) {
        const msg = e instanceof Error ? e.message : "stream error";
        setMessages((prev) =>
          prev.map((m) =>
            m.id === placeholderId
              ? { ...m, streaming: false, error: msg }
              : m,
          ),
        );
      } finally {
        setStreaming(false);
      }
    },
    [scope.key, scope.ref, scope.route, streaming],
  );

  const setFeedback = useCallback((id: string, value: "up" | "down") => {
    setMessages((prev) =>
      prev.map((m) =>
        m.id === id ? { ...m, feedback: m.feedback === value ? null : value } : m,
      ),
    );
  }, []);

  const reset = useCallback(() => setMessages([]), []);

  return useMemo(
    () => ({
      sessionId: scope.key,
      route: scope.route,
      messages,
      send,
      setFeedback,
      reset,
      streaming,
    }),
    [scope.key, scope.route, messages, send, setFeedback, reset, streaming],
  );
}
