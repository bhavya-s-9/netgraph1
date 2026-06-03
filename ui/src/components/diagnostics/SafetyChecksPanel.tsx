import type { SafetyResult } from "../../lib/types";

interface Props {
  safety: SafetyResult;
}

const STATUS_VAR: Record<SafetyResult["status"], string> = {
  OK: "var(--confidence-high)",
  BLOCKED: "var(--severity-critical)",
  OVERRIDE_REQUIRED: "var(--severity-high)",
};

export default function SafetyChecksPanel({ safety }: Props) {
  return (
    <section>
      <h2 className="text-sm font-semibold mb-2">Safety checks</h2>
      <div className="border border-bg-tertiary rounded p-3 text-xs space-y-2">
        <div className="flex items-center gap-2">
          <span
            className="inline-block w-2 h-2 rounded-full"
            style={{ backgroundColor: STATUS_VAR[safety.status] }}
          />
          <span className="font-semibold">{safety.status}</span>
          <span className="text-text-muted">
            constraint v{safety.constraint_version}
          </span>
        </div>
        <ul className="space-y-1">
          {safety.preconditions_checked.map((c, i) => (
            <li
              key={i}
              className={c.passed ? "text-text-primary" : "text-[var(--severity-critical)]"}
            >
              {c.passed ? "✓" : "✗"}{" "}
              <code className="text-[0.78rem]">{c.expression}</code>
            </li>
          ))}
        </ul>
        {safety.blocked_by.some((b) => b.triggered) && (
          <div className="text-[var(--severity-critical)]">
            <div className="font-semibold">Blocked by:</div>
            <ul className="pl-3 list-disc">
              {safety.blocked_by
                .filter((b) => b.triggered)
                .map((b, i) => (
                  <li key={i}>
                    <code>{b.expression}</code>
                  </li>
                ))}
            </ul>
          </div>
        )}
        {safety.warnings.length > 0 && (
          <div className="text-[var(--severity-medium)]">
            <div className="font-semibold">Warnings:</div>
            <ul className="pl-3 list-disc">
              {safety.warnings.map((w, i) => (
                <li key={i}>{w}</li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </section>
  );
}
