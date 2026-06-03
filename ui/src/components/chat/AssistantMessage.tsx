// Composite assistant message — Markdown bubble plus the appropriate
// structured-data renderer when the payload carries one (E12/E13/E15),
// plus the per-message footer (E7).

import MarkdownBubble from "./MarkdownBubble";
import MessageFooter from "./MessageFooter";
import WhatIfNarrationCard from "./WhatIfNarrationCard";
import SellableBandwidthCard from "./SellableBandwidthCard";
import CustomerImpactCard from "./CustomerImpactCard";
import type { ChatMessage } from "../../types/chat";

interface Props {
  message: ChatMessage;
  onFeedback: (id: string, value: "up" | "down") => void;
}

export default function AssistantMessage({ message, onFeedback }: Props) {
  const payload = message.payload;
  const content = message.text ?? payload?.markdown_response ?? "";
  const footerText = content;

  return (
    <div className="flex flex-col">
      <MarkdownBubble role="assistant" content={content} streaming={message.streaming} />
      {payload?.intent === "whatif_narration" && payload.whatif && (
        <WhatIfNarrationCard
          report={payload.whatif.report}
          narration={payload.whatif.narration_sections}
        />
      )}
      {payload?.intent === "sellable_bandwidth" && payload.sellable_bandwidth && (
        <SellableBandwidthCard data={payload.sellable_bandwidth} />
      )}
      {payload?.intent === "customer_impact" && payload.customer_impact && (
        <CustomerImpactCard
          impacted={payload.customer_impact.impacted}
          proposals={payload.customer_impact.proposals}
        />
      )}
      {message.error && (
        <div className="text-xs text-[var(--severity-critical)] mt-1 px-1">
          error: {message.error}
        </div>
      )}
      {!message.streaming && !message.error && (
        <MessageFooter
          messageId={message.id}
          text={footerText}
          feedback={message.feedback}
          onFeedback={onFeedback}
        />
      )}
    </div>
  );
}
