// E13 — sellable-bandwidth verdict surface. Renders the SellableBandwidth
// Agent's structured headline + per-class breakdown + bottleneck. The
// Final Verdict bubble below is rendered by MarkdownBubble's Final-Verdict
// splitter, so this card stays focused on the numbers.

import type { ChatAssistantPayload } from "../../types/chat";

interface Props {
  data: NonNullable<ChatAssistantPayload["sellable_bandwidth"]>;
}

export default function SellableBandwidthCard({ data }: Props) {
  const classes = Object.entries(data.per_class_gbps).sort(
    (a, b) => b[1] - a[1],
  );
  return (
    <div
      className="mt-2 border border-bg-tertiary rounded p-2 bg-bg-primary"
      data-testid="sellable-bandwidth"
    >
      <div className="flex items-baseline justify-between">
        <div className="text-xs uppercase tracking-wide text-text-muted">
          Sellable · {data.source} → {data.destination}
        </div>
        <div className="text-xs text-text-muted">routing: {data.routing_mode}</div>
      </div>
      <div className="text-2xl font-mono mt-1 text-[var(--accent)]">
        {data.headline_gbps} Gbps
      </div>
      <table className="w-full text-xs mt-2">
        <tbody>
          {classes.map(([cls, gbps]) => (
            <tr key={cls} className="border-t border-bg-tertiary">
              <td className="py-1 text-text-muted">{cls}</td>
              <td className="py-1 text-right font-mono">{gbps} Gbps</td>
            </tr>
          ))}
        </tbody>
      </table>
      {data.bottleneck_link && (
        <div className="mt-2 text-xs">
          <span className="text-text-muted">Bottleneck: </span>
          <span className="font-mono">
            {data.bottleneck_link.device_a} ↔ {data.bottleneck_link.device_b}
          </span>
        </div>
      )}
    </div>
  );
}
