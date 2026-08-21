import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { useNavigate } from 'react-router-dom';

import { classifyToken, categoryPrompt } from '../entity/linkify';
import { useOpenEntity } from '../entity/EntityContext';

interface Props {
  markdown: string;
  role?: 'user' | 'agent';
  streaming?: boolean;
}

// Small OSS models occasionally emit LaTeX math where they want a symbol
// (e.g. `$\rightarrow$` instead of `→`). ReactMarkdown doesn't parse LaTeX
// so we see the raw macro. Strip a curated list of common ones before
// render. Cheap defensive layer; no downside to running always.
const LATEX_REPLACEMENTS: Array<[RegExp, string]> = [
  [/\$\s*\\rightarrow\s*\$/g, '→'],
  [/\$\s*\\leftarrow\s*\$/g, '←'],
  [/\$\s*\\Rightarrow\s*\$/g, '⇒'],
  [/\$\s*\\Leftarrow\s*\$/g, '⇐'],
  [/\$\s*\\leftrightarrow\s*\$/g, '↔'],
  [/\$\s*\\to\s*\$/g, '→'],
  [/\$\s*\\uparrow\s*\$/g, '↑'],
  [/\$\s*\\downarrow\s*\$/g, '↓'],
  [/\$\s*\\pm\s*\$/g, '±'],
  [/\$\s*\\approx\s*\$/g, '≈'],
  [/\$\s*\\geq\s*\$/g, '≥'],
  [/\$\s*\\leq\s*\$/g, '≤'],
  [/\$\s*\\neq\s*\$/g, '≠'],
  [/\$\s*\\times\s*\$/g, '×'],
  // Bare backslash forms (without the $ delimiters) show up too.
  [/\\rightarrow\b/g, '→'],
  [/\\leftarrow\b/g, '←'],
  [/\\leftrightarrow\b/g, '↔'],
  [/\\Rightarrow\b/g, '⇒'],
  [/\\to\b/g, '→'],
];

function stripLatexMath(md: string): string {
  if (!md) return md;
  let out = md;
  for (const [re, repl] of LATEX_REPLACEMENTS) out = out.replace(re, repl);
  return out;
}

// Render an agent's structured Markdown response. Backticked strings that
// look like known entity IDs (cust-*, svc-*, POP codes, device hostnames,
// link IDs, INC-*, CHG-*) become clickable — click opens the right-side
// EntityDrawer. Regular `code` and code fences render unchanged.
export function MarkdownBubble({ markdown, role = 'agent', streaming = false }: Props) {
  const { open } = useOpenEntity();
  const navigate = useNavigate();
  return (
    <div className={`chat-bubble ${role}`}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          code({ inline, className, children, ...props }: any) {
            // Block code (```lang) — always plain.
            if (!inline) {
              return <code className={className} {...props}>{children}</code>;
            }
            // Inline code — try to classify. If it's a known entity or
            // category, render as a clickable chip. Otherwise fall through.
            const text = String(children ?? '').trim();
            const ref = classifyToken(text);
            if (!ref) {
              return <code className={className} {...props}>{children}</code>;
            }
            if (ref.kind === 'category') {
              // Category drill-down: fire a filtered follow-up prompt into chat.
              return (
                <a
                  href="#"
                  className="ng-entlink category"
                  onClick={(e) => {
                    e.preventDefault();
                    navigate(`/chat?prompt=${encodeURIComponent(categoryPrompt(ref.category))}`);
                  }}
                  title={`Drill into ${ref.category} events`}
                >
                  {text}
                </a>
              );
            }
            return (
              <a
                href="#"
                className="ng-entlink code"
                onClick={(e) => { e.preventDefault(); open(ref.kind, ref.id); }}
                title={`Open ${ref.kind}: ${ref.id}`}
              >
                {text}
              </a>
            );
          },
        }}
      >
        {stripLatexMath(markdown)}
      </ReactMarkdown>
      {streaming && (
        <div style={{ marginTop: 6 }}>
          <span className="streaming-dot" />{' '}
          <span style={{ fontSize: 12, color: 'var(--ink-soft)' }}>streaming…</span>
        </div>
      )}
    </div>
  );
}
