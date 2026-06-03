// Markdown renderer used by the Diagnostics MarkdownResponse panel +
// (eventually, per Iter 13 E6) the chat-pane bubble. Renders GFM
// tables, headings, code fences with telecom-theme styling.

import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

interface Props {
  content: string;
}

export default function MarkdownResponse({ content }: Props) {
  return (
    <div className="markdown-response text-sm leading-relaxed">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          h1: ({ children }) => (
            <h1 className="text-lg font-semibold mt-3 mb-2">{children}</h1>
          ),
          h2: ({ children }) => (
            <h2 className="text-base font-semibold mt-3 mb-1 border-b border-bg-tertiary pb-1">
              {children}
            </h2>
          ),
          h3: ({ children }) => (
            <h3 className="text-sm font-semibold text-[var(--accent)] mt-3 mb-1">
              {children}
            </h3>
          ),
          p: ({ children }) => <p className="my-2">{children}</p>,
          ul: ({ children }) => (
            <ul className="list-disc pl-5 my-2 space-y-0.5">{children}</ul>
          ),
          ol: ({ children }) => (
            <ol className="list-decimal pl-5 my-2 space-y-0.5">{children}</ol>
          ),
          code: ({ children, className }) => {
            const inline = !className;
            if (inline) {
              return (
                <code className="px-1 py-0.5 bg-bg-tertiary rounded text-[0.78rem] text-[var(--severity-medium)]">
                  {children}
                </code>
              );
            }
            return (
              <code className="block bg-bg-tertiary rounded p-2 text-[0.78rem] overflow-x-auto">
                {children}
              </code>
            );
          },
          pre: ({ children }) => <pre className="my-2">{children}</pre>,
          table: ({ children }) => (
            <table className="my-2 text-xs border-collapse w-full">
              {children}
            </table>
          ),
          th: ({ children }) => (
            <th className="border border-bg-tertiary px-2 py-1 text-left bg-bg-secondary">
              {children}
            </th>
          ),
          td: ({ children }) => (
            <td className="border border-bg-tertiary px-2 py-1">{children}</td>
          ),
          strong: ({ children }) => (
            <strong className="font-semibold text-text-primary">
              {children}
            </strong>
          ),
        }}
      >
        {content}
      </ReactMarkdown>
    </div>
  );
}
