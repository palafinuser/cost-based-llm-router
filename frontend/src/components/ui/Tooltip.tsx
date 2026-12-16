import { HelpCircle } from "lucide-react";

export function InfoTooltip({ text }: { text: string }) {
  return (
    <span className="group relative inline-flex items-center">
      <HelpCircle
        className="h-3.5 w-3.5 cursor-help text-[var(--text-muted)] hover:text-[var(--text-primary)]"
        aria-label={text}
      />
      <span className="pointer-events-none absolute bottom-full left-1/2 z-40 mb-1.5 hidden w-56 -translate-x-1/2 rounded-md border border-[var(--border-color)] bg-[var(--bg-card)] px-2.5 py-1.5 text-[11px] font-normal text-[var(--text-secondary)] shadow-md group-hover:block">
        {text}
      </span>
    </span>
  );
}
