import { useState, type ReactNode } from "react";
import { Check, Code2, Copy } from "lucide-react";

type ResponseSegment =
  | { type: "text"; content: string }
  | { type: "code"; language: string; content: string };

export function parseResponseSegments(raw: string): ResponseSegment[] {
  const segments: ResponseSegment[] = [];
  const fenceRegex = /```([a-zA-Z0-9_+-]*)[ \t]*\r?\n([\s\S]*?)```/g;
  let lastIndex = 0;
  let match: RegExpExecArray | null;

  while ((match = fenceRegex.exec(raw)) !== null) {
    if (match.index > lastIndex) {
      const text = raw.slice(lastIndex, match.index).trim();
      if (text) segments.push({ type: "text", content: text });
    }
    segments.push({
      type: "code",
      language: match[1]?.trim() || "code",
      content: match[2].replace(/\r?\n$/, ""),
    });
    lastIndex = fenceRegex.lastIndex;
  }

  if (lastIndex < raw.length) {
    const tail = raw.slice(lastIndex);
    const unclosed = tail.match(/^([\s\S]*?)```([a-zA-Z0-9_+-]*)[ \t]*\r?\n([\s\S]*)$/);
    if (unclosed) {
      const before = unclosed[1].trim();
      if (before) segments.push({ type: "text", content: before });
      segments.push({
        type: "code",
        language: unclosed[2]?.trim() || "code",
        content: unclosed[3].replace(/\r?\n$/, ""),
      });
    } else {
      const trimmed = tail.trim();
      if (trimmed) segments.push({ type: "text", content: trimmed });
    }
  }

  if (segments.length === 0 && raw.trim()) {
    segments.push({ type: "text", content: raw.trim() });
  }
  return segments;
}

function renderInlineMarkdown(line: string): ReactNode[] {
  const tokens = line.split(/(`[^`]+`|\*\*[^*]+\*\*)/g);
  return tokens.map((tok, i) => {
    if (tok.startsWith("`") && tok.endsWith("`") && tok.length >= 2) {
      return (
        <code
          key={i}
          className="rounded border border-[var(--border-color)] bg-[var(--bg-subtle)] px-1.5 py-0.5 font-mono text-[12px] text-[var(--text-primary)]"
        >
          {tok.slice(1, -1)}
        </code>
      );
    }
    if (tok.startsWith("**") && tok.endsWith("**") && tok.length >= 4) {
      return (
        <strong key={i} className="font-semibold text-[var(--text-primary)]">
          {tok.slice(2, -2)}
        </strong>
      );
    }
    return tok;
  });
}

function ProseBlock({ content }: { content: string }) {
  const lines = content.split(/\r?\n/);
  return (
    <div className="space-y-2 text-sm leading-relaxed text-[var(--text-primary)]">
      {lines.map((line, idx) => {
        const trimmed = line.trim();
        if (!trimmed) return <div key={idx} className="h-1" />;

        if (trimmed.startsWith("### ")) {
          return (
            <h4 key={idx} className="pt-1 text-sm font-semibold text-[var(--text-primary)]">
              {renderInlineMarkdown(trimmed.slice(4))}
            </h4>
          );
        }
        if (trimmed.startsWith("## ")) {
          return (
            <h3 key={idx} className="pt-1 text-base font-semibold text-[var(--text-primary)]">
              {renderInlineMarkdown(trimmed.slice(3))}
            </h3>
          );
        }
        if (trimmed.startsWith("# ")) {
          return (
            <h2 key={idx} className="pt-1 text-base font-bold text-[var(--text-primary)]">
              {renderInlineMarkdown(trimmed.slice(2))}
            </h2>
          );
        }
        if (/^[-*]\s+/.test(trimmed)) {
          return (
            <div key={idx} className="flex gap-2 pl-2">
              <span className="select-none text-[var(--text-muted)]">•</span>
              <span className="flex-1">{renderInlineMarkdown(trimmed.replace(/^[-*]\s+/, ""))}</span>
            </div>
          );
        }
        const numMatch = trimmed.match(/^(\d+\.)\s+(.*)$/);
        if (numMatch) {
          return (
            <div key={idx} className="flex gap-2 pl-2">
              <span className="select-none font-mono text-xs text-[var(--text-muted)]">{numMatch[1]}</span>
              <span className="flex-1">{renderInlineMarkdown(numMatch[2])}</span>
            </div>
          );
        }
        return <p key={idx}>{renderInlineMarkdown(line)}</p>;
      })}
    </div>
  );
}

function CodeBlock({ language, content }: { language: string; content: string }) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    await navigator.clipboard.writeText(content);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };

  return (
    <div
      data-testid="modular-code-block"
      className="overflow-hidden rounded-lg border border-[var(--border-color)] bg-[var(--bg-code)]"
    >
      <div className="flex items-center justify-between border-b border-[var(--border-color)] bg-[var(--bg-subtle)] px-3 py-1.5">
        <span className="inline-flex items-center gap-1.5 font-mono text-[11px] font-medium uppercase tracking-wide text-[var(--text-secondary)]">
          <Code2 className="h-3.5 w-3.5 text-[var(--accent-blue)]" />
          {language}
        </span>
        <button
          type="button"
          onClick={handleCopy}
          className="inline-flex items-center gap-1 rounded px-2 py-0.5 text-[11px] font-medium text-[var(--text-secondary)] transition-colors hover:bg-[var(--bg-card)] hover:text-[var(--text-primary)]"
          aria-label={`Copy ${language} code`}
        >
          {copied ? <Check className="h-3 w-3 text-emerald-500" /> : <Copy className="h-3 w-3" />}
          {copied ? "Copied" : "Copy code"}
        </button>
      </div>
      <pre className="overflow-x-auto p-3.5 font-mono text-xs leading-relaxed text-[var(--text-primary)]">
        <code>{content}</code>
      </pre>
    </div>
  );
}

export function ModularResponse({ content }: { content: string }) {
  const segments = parseResponseSegments(content);
  const codeCount = segments.filter((s) => s.type === "code").length;

  return (
    <div className="space-y-3" data-testid="modular-response">
      {segments.map((seg, idx) =>
        seg.type === "code" ? (
          <CodeBlock key={idx} language={seg.language} content={seg.content} />
        ) : (
          <div
            key={idx}
            data-testid="modular-text-block"
            className="rounded-md border border-[var(--border-color)] bg-[var(--bg-page)] p-4"
          >
            <ProseBlock content={seg.content} />
          </div>
        )
      )}
      {codeCount > 0 && (
        <p className="text-[11px] text-[var(--text-muted)]">
          Rendered {codeCount} code {codeCount === 1 ? "block" : "blocks"} separately from text.
        </p>
      )}
    </div>
  );
}
