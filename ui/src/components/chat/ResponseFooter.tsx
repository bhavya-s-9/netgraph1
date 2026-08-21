import { useState } from 'react';

interface Props {
  traceId?: string;
  markdown: string;
  onFeedback?: (vote: 'up' | 'down') => void;
}

// Per-turn footer — thumbs up/down + copy + (placeholder) share. Captured
// votes go to a CSAT log (v3); v2 just records locally so the UI flow works.
export function ResponseFooter({ traceId, markdown, onFeedback }: Props) {
  const [vote, setVote] = useState<'up' | 'down' | null>(null);
  const [copied, setCopied] = useState(false);

  const copyMarkdown = async () => {
    try {
      await navigator.clipboard.writeText(markdown);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      // Clipboard API blocked — silent fallback.
    }
  };

  const cast = (v: 'up' | 'down') => {
    setVote(v);
    onFeedback?.(v);
  };

  return (
    <div className="chat-footer">
      <button
        onClick={() => cast('up')}
        style={vote === 'up' ? { borderColor: 'var(--good)' } : undefined}
        title="Helpful"
      >
        👍
      </button>
      <button
        onClick={() => cast('down')}
        style={vote === 'down' ? { borderColor: 'var(--critical)' } : undefined}
        title="Off-base"
      >
        👎
      </button>
      <button onClick={copyMarkdown} title="Copy Markdown to clipboard">
        {copied ? '✓ copied' : 'copy'}
      </button>
      {traceId && (
        <span style={{ marginLeft: 'auto' }}>
          trace <code>{traceId.slice(0, 8)}</code>
        </span>
      )}
    </div>
  );
}
