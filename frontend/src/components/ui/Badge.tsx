import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

interface BadgeProps {
  children: ReactNode;
  variant?: "neutral" | "success" | "warning" | "error" | "blue";
  className?: string;
}

export function Badge({ children, variant = "neutral", className }: BadgeProps) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium",
        variant === "neutral" &&
          "border-[var(--border-color)] bg-[var(--bg-subtle)] text-[var(--text-secondary)]",
        variant === "success" &&
          "border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-900 dark:bg-emerald-950/60 dark:text-emerald-300",
        variant === "warning" &&
          "border-amber-200 bg-amber-50 text-amber-700 dark:border-amber-900 dark:bg-amber-950/60 dark:text-amber-300",
        variant === "error" &&
          "border-red-200 bg-red-50 text-red-700 dark:border-red-900 dark:bg-red-950/60 dark:text-red-300",
        variant === "blue" &&
          "border-blue-200 bg-blue-50 text-[#0070F3] dark:border-blue-900 dark:bg-blue-950/60 dark:text-[#3291ff]",
        className
      )}
    >
      {children}
    </span>
  );
}
