import { useMemo, useState } from 'react';
import { useParams, useSearchParams } from 'react-router-dom';

import { ChatPanel } from '../components/chat/ChatPanel';

const SUGGESTIONS = [
  'Can I sell 40G LON→FRA critical_data, cust-001, avoid Telia?',
  'What breaks if PAR-LIS fiber cuts?',
  'Compare PAR→FRA vs PAR→LON for 20G best_effort',
  'What alarms are firing on the LON-FRA corridor right now?',
  'Per RFC 4271 how does BGP path selection work?',
];

export function ChatPage() {
  const { discussionId } = useParams<{ discussionId?: string }>();
  const [searchParams] = useSearchParams();
  const agentParam = searchParams.get('agent') ?? undefined;

  const persistKey = discussionId ? `disc-${discussionId}` : 'ephemeral';
  const hint = useMemo(() => {
    if (agentParam) return `Pinned to the ${agentParam} agent.`;
    return undefined;
  }, [agentParam]);

  return (
    <div className="ng-chatpage">
      <ChatPageInner
        key={persistKey + (agentParam ?? '')}
        persistKey={persistKey}
        pinnedAgent={agentParam}
        hint={hint}
      />
    </div>
  );
}

function ChatPageInner({
  persistKey, pinnedAgent, hint,
}: { persistKey: string; pinnedAgent?: string; hint?: string }) {
  // Show hero ONLY when the chat is genuinely empty AND the operator
  // hasn't started typing. Hides automatically on:
  //   - loading a persistent discussion (turnCount > 0 after hydrate)
  //   - typing anything (hasDraft = true)
  //   - sending (turnCount > 0)
  const [showHero, setShowHero] = useState(true);
  return (
    <>
      {showHero && (
        <div className="ng-hero">
          <h1 className="ng-hero-title">Ready when you are.</h1>
          <div className="ng-hero-suggestions">
            {SUGGESTIONS.map((s) => (
              <SuggestionChip key={s} text={s} />
            ))}
          </div>
        </div>
      )}
      <ChatPanel
        persistKey={persistKey}
        pinnedAgent={pinnedAgent}
        hint={hint}
        onStateChange={({ turnCount, hasDraft }) => {
          setShowHero(turnCount === 0 && !hasDraft);
        }}
      />
    </>
  );
}

function SuggestionChip({ text }: { text: string }) {
  return (
    <button
      type="button"
      className="ng-hero-chip"
      onClick={() => {
        const input = document.querySelector<HTMLTextAreaElement>('.ng-composer-input');
        if (input) {
          const nativeSetter = Object.getOwnPropertyDescriptor(
            window.HTMLTextAreaElement.prototype, 'value',
          )?.set;
          nativeSetter?.call(input, text);
          input.dispatchEvent(new Event('input', { bubbles: true }));
          input.focus();
        }
      }}
    >
      {text}
    </button>
  );
}
