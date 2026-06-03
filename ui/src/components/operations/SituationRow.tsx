// Single situation row. Status pulses on AWAITING_APPROVAL per
// docs_netgraph/10-ui_component_contracts.md.

import type { Severity, Situation } from "../../lib/types";

const SEV_BG: Record<Severity, string> = {
  critical: "bg-[var(--severity-critical)]",
  high: "bg-[var(--severity-high)]",
  medium: "bg-[var(--severity-medium)]",
  low: "bg-[var(--severity-low)]",
};

function ageSec(detectedAt: string): number {
  return Math.max(0, Math.round((Date.now() - new Date(detectedAt).getTime()) / 1000));
}

function fmtAge(sec: number): string {
  if (sec < 60) return `${sec}s`;
  if (sec < 3600) return `${Math.floor(sec / 60)}m`;
  if (sec < 86400) return `${Math.floor(sec / 3600)}h`;
  return `${Math.floor(sec / 86400)}d`;
}

interface Props {
  situation: Situation;
  onClick: () => void;
  selected?: boolean;
}

export default function SituationRow({ situation, onClick, selected }: Props) {
  const awaiting = situation.status === "AWAITING_APPROVAL";
  return (
    <tr
      role="button"
      aria-pressed={selected}
      onClick={onClick}
      tabIndex={0}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          onClick();
        }
      }}
      className={`cursor-pointer border-b border-bg-tertiary hover:bg-bg-secondary ${
        selected ? "bg-bg-secondary" : ""
      }`}
    >
      <td className="px-2 py-1">
        <span
          aria-label={`severity ${situation.severity}`}
          className={`inline-block w-2.5 h-2.5 rounded-full ${SEV_BG[situation.severity]}`}
        />
      </td>
      <td className="px-2 py-1 text-xs font-mono text-text-muted">
        {awaiting ? (
          <span className="pill pill-warn animate-pulse">{situation.status}</span>
        ) : (
          situation.status
        )}
      </td>
      <td className="px-2 py-1 text-xs text-text-muted">
        {fmtAge(ageSec(situation.detectedAt))}
      </td>
      <td className="px-2 py-1 text-sm">{situation.headlineAlarm}</td>
      <td className="px-2 py-1 text-xs font-mono">{situation.primaryDevice}</td>
      <td className="px-2 py-1 text-xs font-mono text-text-muted">
        {situation.primaryInterface ?? "—"}
      </td>
      <td className="px-2 py-1 text-xs text-text-muted text-right">
        {situation.alarmCount}
      </td>
      <td className="px-2 py-1 text-xs">
        {situation.confidence ?? "—"}
      </td>
    </tr>
  );
}
