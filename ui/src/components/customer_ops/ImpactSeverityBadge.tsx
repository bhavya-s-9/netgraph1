import type { ImpactSeverity } from "../../lib/types";

interface Props {
  severity: ImpactSeverity;
}

const VAR: Record<ImpactSeverity, string> = {
  high: "var(--severity-critical)",
  medium: "var(--severity-high)",
  low: "var(--severity-low)",
};

export default function ImpactSeverityBadge({ severity }: Props) {
  return (
    <span
      className="text-[0.7rem] uppercase tracking-wide border rounded px-2 py-0.5"
      style={{ color: VAR[severity], borderColor: VAR[severity] }}
    >
      {severity}
    </span>
  );
}
