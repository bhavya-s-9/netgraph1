// Wraps the shared MarkdownResponse renderer so the long-form NetoAI-
// shape Markdown from the Troubleshooting Agent's `final_output.
// markdown_response` field gets a panel header + collapse affordance.
// Schema: prompts/troubleshooting/v1_schema.json.

import { useState } from "react";

import MarkdownResponse from "../shared/MarkdownResponse";

interface Props {
  content: string;
}

export default function MarkdownResponsePanel({ content }: Props) {
  const [open, setOpen] = useState(true);
  return (
    <section>
      <div className="flex items-baseline justify-between mb-2">
        <h2 className="text-sm font-semibold">Agent response</h2>
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          className="text-xs text-text-muted hover:text-text-primary"
        >
          {open ? "Collapse" : "Expand"}
        </button>
      </div>
      {open && (
        <div className="border border-bg-tertiary rounded p-3 bg-bg-secondary">
          <MarkdownResponse content={content} />
        </div>
      )}
    </section>
  );
}
