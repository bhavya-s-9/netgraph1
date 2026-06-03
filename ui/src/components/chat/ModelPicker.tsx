// Reasoning-mode picker. Per netoai_parity_gaps.md E8. Depends on D8
// (LiteLLM reasoning_mode alias map) for the live routing — until then
// the IDs are passed through to the chat request unchanged.

import type { ChatModel } from "../../types/chat";

export const MODEL_OPTIONS: { id: ChatModel; label: string; hint: string }[] = [
  { id: "concise", label: "Concise", hint: "fast, short answers" },
  { id: "explainable", label: "Explainable", hint: "deep, multi-section" },
];

interface Props {
  value: ChatModel;
  onChange: (m: ChatModel) => void;
  disabled?: boolean;
}

export default function ModelPicker({ value, onChange, disabled }: Props) {
  return (
    <select
      value={value}
      onChange={(e) => onChange(e.target.value as ChatModel)}
      disabled={disabled}
      aria-label="Reasoning mode"
      className="text-xs bg-bg-secondary border border-bg-tertiary rounded px-2 py-1 text-text-muted"
    >
      {MODEL_OPTIONS.map((m) => (
        <option key={m.id} value={m.id} title={m.hint}>
          {m.label}
        </option>
      ))}
    </select>
  );
}
