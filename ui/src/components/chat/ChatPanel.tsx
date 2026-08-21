import { useEffect, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useSearchParams } from 'react-router-dom';

import { MarkdownBubble } from './MarkdownBubble';
import { ResponseFooter } from './ResponseFooter';
import { useChatHistory } from './useChatHistory';
import { agentsAPI } from '../../lib/api';
import { AnswerDiagram } from '../topology/AnswerDiagram';
import { resolvePathOptions } from './extractMentions';

const MODEL_LS_KEY = 'netgraph.selected_model';

interface Props {
  defaultScope?: Record<string, unknown>;
  // If set, all turns go to this agent. Otherwise use /agents/orchestrate
  // so the NL router picks.
  pinnedAgent?: string;
  hint?: string;
  // Storage key for cross-navigation + cross-reload chat persistence. If
  // omitted, the panel is ephemeral (cleared on unmount).
  persistKey?: string;
  // Pre-fill the input box (e.g. from a suggested-prompt tile). The
  // parent should clear it via onSeedConsumed once we accept it.
  seedInput?: string;
  onSeedConsumed?: () => void;
  // Fires the first time the operator submits a message in this chat's
  // lifetime — used by ChatPage to dismiss its hero screen.
  onFirstMessage?: () => void;
  // Fires whenever the chat's shape changes: turn count or whether the
  // composer has draft text. ChatPage uses this to decide whether to
  // show the hero — hides on load-with-history OR on first keystroke.
  onStateChange?: (state: { turnCount: number; hasDraft: boolean }) => void;
}

export function ChatPanel({
  defaultScope, pinnedAgent, hint, persistKey, seedInput, onSeedConsumed,
  onFirstMessage, onStateChange,
}: Props) {
  const { turns, appendUser, appendAgent, clear } = useChatHistory(persistKey);
  const firedFirstRef = useRef(false);
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [searchParams, setSearchParams] = useSearchParams();
  const turnsRef = useRef<HTMLDivElement | null>(null);
  // Emit state whenever the chat's shape changes so the parent can decide
  // whether to show the hero. Fires on: initial mount, discussion hydrate
  // (turns > 0), user typing (hasDraft toggles), send (turns > 0).
  useEffect(() => {
    onStateChange?.({
      turnCount: turns.length,
      hasDraft: input.trim().length > 0,
    });
    // onStateChange is stable-enough for this listener — parents pass an
    // inline setter; excluding it here avoids an infinite re-render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [turns.length, input]);
  // Autoscroll to bottom on turn-count change (new message OR discussion load)
  // AND on `busy` transitions so the "thinking..." bubble is visible.
  useEffect(() => {
    const el = turnsRef.current;
    if (!el) return;
    // Small microtask so DOM has painted the new turn before we measure.
    requestAnimationFrame(() => {
      el.scrollTop = el.scrollHeight;
    });
  }, [turns.length, busy]);
  // Track which deep-link prompts we've already auto-sent so a route
  // revisit doesn't keep firing the same prompt.
  const seenPromptRef = useRef<string | null>(null);

  // Model catalogue — cached across route mounts; picker persists per-browser.
  const modelsQ = useQuery({
    queryKey: ['agents', 'models'],
    queryFn: agentsAPI.models,
    staleTime: 5 * 60_000,
  });
  const [selectedModel, setSelectedModel] = useState<string | null>(() => {
    try { return localStorage.getItem(MODEL_LS_KEY); } catch { return null; }
  });
  // If the server default arrived and the operator has no persisted pick, use it.
  useEffect(() => {
    if (!selectedModel && modelsQ.data?.default) {
      setSelectedModel(modelsQ.data.default);
    }
  }, [modelsQ.data, selectedModel]);
  const changeModel = (name: string) => {
    setSelectedModel(name);
    try { localStorage.setItem(MODEL_LS_KEY, name); } catch { /* ignore */ }
  };

  const submit = async (prompt: string) => {
    const trimmed = prompt.trim();
    if (!trimmed) return;
    setErr(null);
    if (!firedFirstRef.current) {
      firedFirstRef.current = true;
      onFirstMessage?.();
    }
    // Pull the last 2 assistant turns (excluding the user turn we're about to
    // append) so follow-ups like "how do I fix these?" have context. Sending
    // more is wasteful — the model sees the whole chat via markdown anyway.
    const priorTurns = turns
      .filter((t) => t.role === 'agent' && t.markdown)
      .slice(-2)
      .map((t) => ({ agent: t.agent ?? 'agent', markdown: t.markdown }));
    appendUser(trimmed);
    setBusy(true);
    try {
      const context: Record<string, unknown> = {};
      if (defaultScope) context.scope = defaultScope;
      if (priorTurns.length > 0) context.prior_turns = priorTurns;
      const modelForCall = selectedModel ?? undefined;
      const ctxForCall = Object.keys(context).length > 0 ? context : undefined;
      if (pinnedAgent) {
        const res = await agentsAPI.run(pinnedAgent, { prompt: trimmed, context: ctxForCall, model: modelForCall });
        appendAgent({
          markdown: res.markdown || agentSummary(res),
          traceId: res.trace_id ?? undefined,
          agent: res.agent_name,
          mentions: res.mentions,
          path_options: res.path_options,
          model: res.model,
        });
      } else {
        const res = await agentsAPI.orchestrate({ prompt: trimmed, context: ctxForCall, model: modelForCall });
        if (res.needs_clarification && res.question) {
          appendAgent({
            markdown: `**Clarification needed**\n\n${res.question}`,
          });
        }
        for (const run of res.responses) {
          appendAgent({
            markdown: run.markdown || agentSummary(run),
            traceId: run.trace_id ?? undefined,
            agent: run.agent_name,
            mentions: run.mentions,
            path_options: run.path_options,
            model: run.model,
          });
        }
        if (res.responses.length === 0 && !res.needs_clarification) {
          appendAgent({
            markdown: `_No agent matched. ${res.explanation ?? ''}_`,
          });
        }
      }
    } catch (e: any) {
      setErr(e?.message ?? 'failed');
    } finally {
      setBusy(false);
    }
  };

  const send = async () => {
    const prompt = input.trim();
    if (!prompt) return;
    setInput('');
    await submit(prompt);
  };

  // Deep-link support: a tile (or any other source) navigates to
  // /<page>/chat?prompt=URL-encoded-question and we auto-send it. We
  // strip the param from the URL after consuming so it doesn't re-fire
  // on hot reload or back-button.
  useEffect(() => {
    const incoming = searchParams.get('prompt');
    if (!incoming) return;
    if (seenPromptRef.current === incoming) return;
    seenPromptRef.current = incoming;
    submit(incoming).then(() => {
      const next = new URLSearchParams(searchParams);
      next.delete('prompt');
      setSearchParams(next, { replace: true });
    });
    // submit doesn't go in deps -- it changes every render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchParams]);

  // Suggested-prompt seed -- parent passes a string, we drop it into the
  // input field (operator can edit before sending) and tell the parent
  // to clear so we don't re-apply on every render.
  useEffect(() => {
    if (seedInput) {
      setInput(seedInput);
      onSeedConsumed?.();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [seedInput]);

  const onKey = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey && !busy) {
      e.preventDefault();
      send();
    }
  };

  return (
    <div className="ng-chat">
      <div className="ng-turns" ref={turnsRef}>
        {turns.map((turn, i) => {
          // Resolve path options per turn — prefer server-side, fall back
          // to client-side Markdown parse so the diagram still renders when
          // the orchestrator hasn't been restarted with the new envelope.
          const resolvedPaths = turn.role === 'agent'
            ? resolvePathOptions(turn.path_options, turn.markdown)
            : [];
          // Diagram only for path-shaped answers. What-if answers show a
          // money table in the Markdown itself — no diagram needed.
          const looksLikeWhatIf = turn.role === 'agent' && /what breaks|what if|would break|breach|credit exposure/i.test(turn.markdown);
          const showDiagram = turn.role === 'agent'
            && resolvedPaths.length > 0
            && resolvedPaths.some((p) => (p.pops?.length ?? 0) >= 2)
            && !looksLikeWhatIf;
          return (
            <div key={i} className={`ng-turn-row ${turn.role}`}>
              <div className="ng-turn-inner">
                {turn.role === 'agent' && (
                  <div className="ng-agent-badge">
                    <span className="ms sm">smart_toy</span>
                    {turn.agent ?? 'agent'}
                    {turn.model && (
                      <span className="ng-model-chip" title={`Answered by ${turn.model}`}>
                        {turn.model}
                      </span>
                    )}
                  </div>
                )}
                <MarkdownBubble markdown={turn.markdown} role={turn.role} />
                {showDiagram && <AnswerDiagram paths={resolvedPaths} />}
                {turn.role === 'agent' && (
                  <ResponseFooter
                    markdown={turn.markdown}
                    traceId={turn.traceId}
                  />
                )}
              </div>
            </div>
          );
        })}
        {busy && (
          <div className="ng-turn-row agent">
            <div className="ng-turn-inner">
              <div className="ng-agent-badge">
                <span className="ms sm">smart_toy</span>
                {pinnedAgent ?? 'orchestrator'}
              </div>
              <div className="ng-thinking">
                <span className="ng-dot" /><span className="ng-dot" /><span className="ng-dot" />
                <span className="ng-thinking-text">thinking…</span>
              </div>
            </div>
          </div>
        )}
        {err && (
          <div className="ng-turn-row agent">
            <div className="ng-turn-inner">
              <div className="ng-error-bubble">
                <span className="ms sm">error</span> {err}
              </div>
            </div>
          </div>
        )}
      </div>

      <div className="ng-composer-wrap">
        {hint && turns.length === 0 && <p className="ng-composer-hint">{hint}</p>}
        <div className="ng-composer">
          <button
            type="button"
            className="ng-composer-icon"
            title="Attach a file (coming soon)"
            disabled
          >
            <span className="ms">add</span>
          </button>
          <textarea
            className="ng-composer-input"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={onKey}
            placeholder="Ask anything"
            rows={1}
          />
          {(modelsQ.data?.models?.length ?? 0) > 1 && (
            <select
              className="ng-composer-model"
              value={selectedModel ?? ''}
              onChange={(e) => changeModel(e.target.value)}
              disabled={busy}
              title="LLM used for the next message"
            >
              {modelsQ.data!.models.map((m) => (
                <option key={m.name} value={m.name}>{m.name}</option>
              ))}
            </select>
          )}
          {turns.length > 0 && (
            <button
              type="button"
              className="ng-composer-icon"
              onClick={clear}
              disabled={busy}
              title="Clear this chat"
            >
              <span className="ms">delete</span>
            </button>
          )}
          <button
            type="button"
            className="ng-composer-send"
            onClick={send}
            disabled={busy || !input.trim()}
            title="Send"
          >
            <span className="ms">arrow_upward</span>
          </button>
        </div>
        <p className="ng-composer-disclaimer">
          Netgraph uses {selectedModel ?? 'the default LLM'} via Orange internal
          LLM lab. Every number in an answer traces to a tool result — but check
          the sources before quoting to a customer.
        </p>
      </div>
    </div>
  );
}

// Defensive -- agents sometimes return abstain or no Markdown.
function agentSummary(run: {
  tool_calls?: Array<{ tool: string }>;
  abstain?: boolean;
  abstain_reason?: string | null;
}): string {
  if (run.abstain) {
    return `_Agent abstained: ${run.abstain_reason ?? 'no reason given'}_`;
  }
  const tools = run.tool_calls?.map((t) => t.tool).join(', ') ?? 'no tools';
  return `_Agent did not return Markdown. Tools called: ${tools}_`;
}
