// Per-assistant-message footer. Per netoai_parity_gaps.md E7: thumbs,
// copy, share. Feedback persists locally only; /agents/feedback POST
// lands during Iter 14 trust-narrative wiring (G3).

import { useState } from "react";

interface Props {
  messageId: string;
  text: string;
  feedback: "up" | "down" | null | undefined;
  onFeedback: (id: string, value: "up" | "down") => void;
}

export default function MessageFooter({
  messageId,
  text,
  feedback,
  onFeedback,
}: Props) {
  const [copied, setCopied] = useState<"idle" | "copy" | "share">("idle");

  async function copy(kind: "copy" | "share") {
    try {
      if (kind === "share" && typeof navigator.share === "function") {
        await navigator.share({ text });
      } else {
        await navigator.clipboard.writeText(text);
      }
      setCopied(kind);
      window.setTimeout(() => setCopied("idle"), 1500);
    } catch {
      // Permission denied or no clipboard — silently no-op.
    }
  }

  const upClass =
    feedback === "up"
      ? "text-[var(--confidence-high)]"
      : "text-text-muted hover:text-text-primary";
  const downClass =
    feedback === "down"
      ? "text-[var(--confidence-low)]"
      : "text-text-muted hover:text-text-primary";

  return (
    <div className="flex items-center gap-3 px-1 pt-1 text-[11px]">
      <button
        type="button"
        aria-label="Helpful"
        onClick={() => onFeedback(messageId, "up")}
        className={upClass}
      >
        ▲
      </button>
      <button
        type="button"
        aria-label="Not helpful"
        onClick={() => onFeedback(messageId, "down")}
        className={downClass}
      >
        ▼
      </button>
      <button
        type="button"
        aria-label="Copy"
        onClick={() => copy("copy")}
        className="text-text-muted hover:text-text-primary"
      >
        {copied === "copy" ? "copied" : "copy"}
      </button>
      <button
        type="button"
        aria-label="Share"
        onClick={() => copy("share")}
        className="text-text-muted hover:text-text-primary"
      >
        {copied === "share" ? "shared" : "share"}
      </button>
    </div>
  );
}
