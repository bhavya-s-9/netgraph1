// Composer. Textarea + send + reasoning-mode picker (E8).
// Routes the typed prompt + chosen model into ChatPane.

import { useState, KeyboardEvent } from "react";

import ModelPicker, { MODEL_OPTIONS } from "./ModelPicker";
import type { ChatModel } from "../../types/chat";

interface ChatInputProps {
  onSend: (text: string, model: ChatModel) => void;
  disabled?: boolean;
}

export default function ChatInput({ onSend, disabled }: ChatInputProps) {
  const [text, setText] = useState("");
  const [model, setModel] = useState<ChatModel>(MODEL_OPTIONS[0].id);

  function submit() {
    const trimmed = text.trim();
    if (!trimmed || disabled) return;
    onSend(trimmed, model);
    setText("");
  }

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      submit();
    }
  }

  return (
    <div className="border-t border-bg-tertiary p-2 flex flex-col gap-2">
      <textarea
        value={text}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={onKeyDown}
        rows={3}
        placeholder="Ask about scoped devices, services, or situations. Enter to send."
        disabled={disabled}
        aria-label="Chat prompt"
        className="w-full resize-none rounded-md bg-bg-secondary border border-bg-tertiary p-2 text-sm focus:outline-none focus:border-[var(--accent)]"
      />
      <div className="flex items-center justify-between gap-2">
        <ModelPicker value={model} onChange={setModel} disabled={disabled} />
        <button
          type="button"
          onClick={submit}
          disabled={disabled || text.trim().length === 0}
          className="text-xs rounded-md bg-[var(--accent)] hover:opacity-90 disabled:opacity-40 px-3 py-1 text-white"
        >
          Send
        </button>
      </div>
    </div>
  );
}
