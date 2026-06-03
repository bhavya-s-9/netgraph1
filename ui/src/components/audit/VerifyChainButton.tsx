// Triggers `POST /agents/audit/verify`. Backend lands Iter 7; until
// then useAudit().verify() resolves with a fixture verdict so the
// surface is exercisable.

import type { ChainVerificationResult } from "../../lib/types";

interface Props {
  onClick: () => void;
  verifying: boolean;
  result: ChainVerificationResult | null;
}

export default function VerifyChainButton({ onClick, verifying, result }: Props) {
  return (
    <div className="flex items-center gap-3 text-xs">
      <button
        type="button"
        onClick={onClick}
        disabled={verifying}
        className="border border-bg-tertiary rounded px-3 py-1 hover:bg-bg-secondary disabled:opacity-40"
      >
        {verifying ? "Verifying…" : "Verify chain"}
      </button>
      {result && (
        <span
          className={
            result.status === "OK"
              ? "text-[var(--confidence-high)]"
              : "text-[var(--severity-critical)]"
          }
        >
          {result.status} · {result.total_rows} rows
          {result.first_break_at_seq !== null &&
            ` · break at #${result.first_break_at_seq}`}
        </span>
      )}
    </div>
  );
}
