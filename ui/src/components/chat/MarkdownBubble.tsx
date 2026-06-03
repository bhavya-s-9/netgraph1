// Chat-bubble markdown renderer. Per netoai_parity_gaps.md E6:
// tables, collapsible sections, Final Verdict highlight. Reuses the
// MarkdownResponse renderer used by Diagnostics so the surface stays
// visually consistent across tabs.
//
// Final Verdict: any `## Final Verdict` (case-insensitive) heading
// splits off the closing section, which we pin to the bottom of the
// bubble with an accent border. The rest of the content stays as
// rendered Markdown; H2/H3 sections become collapsible <details>
// blocks (default-open) without needing rehype-raw.

import { useMemo, useState } from "react";

import MarkdownResponse from "../shared/MarkdownResponse";

export interface MarkdownBubbleProps {
  role: "user" | "assistant";
  content: string;
  streaming?: boolean;
}

interface SplitContent {
  body: string;
  verdict: string | null;
}

function splitFinalVerdict(content: string): SplitContent {
  // Tolerate any heading level + case + optional trailing punctuation.
  const re = /^(#{1,6})\s*Final\s+Verdict\s*:?\s*$/im;
  const match = re.exec(content);
  if (!match) return { body: content, verdict: null };
  const idx = match.index;
  const after = content.slice(idx + match[0].length).trim();
  return { body: content.slice(0, idx).trimEnd(), verdict: after };
}

interface Section {
  heading: string;        // includes leading `## ` or `### `
  body: string;
  collapsible: boolean;
}

// Split body into a leading preface plus H2/H3 sections so each can
// become a <details>. H2 collapsibles only — H3s stay inline because
// they typically nest under an H2 (per D7 template).
function splitH2Sections(body: string): { preface: string; sections: Section[] } {
  const lines = body.split("\n");
  const sections: Section[] = [];
  let preface: string[] = [];
  let current: Section | null = null;

  for (const line of lines) {
    const h2 = /^##\s+(.*)$/.exec(line);
    if (h2) {
      if (current) sections.push(current);
      current = { heading: h2[1].trim(), body: "", collapsible: true };
      continue;
    }
    if (current) {
      current.body += (current.body ? "\n" : "") + line;
    } else {
      preface.push(line);
    }
  }
  if (current) sections.push(current);
  return { preface: preface.join("\n").trim(), sections };
}

function CollapsibleSection({ section }: { section: Section }) {
  const [open, setOpen] = useState(true);
  return (
    <div className="mt-1">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        className="w-full flex items-center justify-between text-left text-sm font-semibold border-b border-bg-tertiary pb-1 hover:text-[var(--accent)]"
        aria-expanded={open}
      >
        <span>{section.heading}</span>
        <span className="text-xs text-text-muted">{open ? "−" : "+"}</span>
      </button>
      {open && (
        <div className="mt-1">
          <MarkdownResponse content={section.body} />
        </div>
      )}
    </div>
  );
}

export default function MarkdownBubble({
  role,
  content,
  streaming,
}: MarkdownBubbleProps) {
  const own = role === "user";
  const { body, verdict } = useMemo(() => splitFinalVerdict(content), [content]);
  const { preface, sections } = useMemo(() => splitH2Sections(body), [body]);

  if (own) {
    return (
      <div className="max-w-full rounded-lg px-3 py-2 text-sm whitespace-pre-wrap bg-[var(--accent)]/20 border border-[var(--accent)]/40 self-end">
        {content}
      </div>
    );
  }

  return (
    <div className="max-w-full rounded-lg px-3 py-2 text-sm bg-bg-secondary border border-bg-tertiary self-start">
      {preface && <MarkdownResponse content={preface} />}
      {sections.map((s, i) => (
        <CollapsibleSection key={`${i}-${s.heading}`} section={s} />
      ))}
      {verdict && (
        <div
          className="mt-3 border-l-2 border-[var(--accent)] pl-3 py-1 bg-[var(--accent)]/5 rounded-r"
          data-testid="final-verdict"
        >
          <div className="text-xs uppercase tracking-wide text-[var(--accent)] font-semibold mb-1">
            Final Verdict
          </div>
          <MarkdownResponse content={verdict} />
        </div>
      )}
      {streaming && (
        <span className="inline-block w-1 h-3 ml-1 bg-text-muted animate-pulse align-middle" />
      )}
    </div>
  );
}
