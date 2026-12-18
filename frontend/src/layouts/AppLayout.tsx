import { useState, type ReactNode } from "react";
import { NavLink } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  BarChart3,
  Cpu,
  DollarSign,
  LayoutDashboard,
  Menu,
  Palette,
  Settings,
  ShieldAlert,
  Terminal,
  X,
} from "lucide-react";
import { routerApi } from "@/services/api";
import { cn } from "@/lib/utils";
import { THEME_OPTIONS, useTheme, type Theme } from "@/hooks/useTheme";

const NAV_ITEMS = [
  { to: "/", label: "Overview", icon: LayoutDashboard, end: true },
  { to: "/playground", label: "Playground", icon: Terminal },
  { to: "/models", label: "Models", icon: Cpu },
  { to: "/activity", label: "Activity", icon: Activity },
  { to: "/analytics", label: "Analytics", icon: BarChart3 },
  { to: "/budgets", label: "Budgets", icon: ShieldAlert },
  { to: "/costs", label: "Costs", icon: DollarSign },
  { to: "/settings", label: "Settings", icon: Settings },
];

export function AppLayout({ children }: { children: ReactNode }) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const { theme, setTheme } = useTheme();

  const healthQuery = useQuery({
    queryKey: ["health"],
    queryFn: routerApi.health,
    refetchInterval: 30_000,
    retry: 1,
  });

  const isConnected = healthQuery.isSuccess && healthQuery.data?.status === "ok";

  const sidebarContent = (
    <div className="flex h-full flex-col justify-between">
      <div>
        <div className="flex h-14 items-center justify-between border-b border-[var(--border-color)] px-4">
          <div className="flex items-center gap-2">
            <div className="flex h-6 w-6 items-center justify-center rounded-md bg-[#171717] text-xs font-semibold text-white dark:bg-[#ededed] dark:text-[#111111]">
              R
            </div>
            <span className="text-sm font-semibold tracking-tight text-[var(--text-primary)]">
              LLM Router
            </span>
          </div>
          <button
            type="button"
            onClick={() => setMobileOpen(false)}
            className="rounded p-1 text-[var(--text-secondary)] lg:hidden"
            aria-label="Close navigation"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <nav className="space-y-0.5 p-2.5" aria-label="Main Navigation">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                onClick={() => setMobileOpen(false)}
                className={({ isActive }) =>
                  cn(
                    "flex items-center gap-2.5 rounded-md px-3 py-2 text-sm transition-colors",
                    isActive
                      ? "bg-[var(--bg-subtle)] font-medium text-[var(--text-primary)]"
                      : "text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]"
                  )
                }
              >
                <Icon className="h-4 w-4 shrink-0" />
                <span>{item.label}</span>
              </NavLink>
            );
          })}
        </nav>
      </div>

      <div className="space-y-2 border-t border-[var(--border-color)] p-3">
        <div className="flex items-center justify-between gap-2 rounded-md px-2 py-1">
          <span className="inline-flex items-center gap-1.5 text-xs text-[var(--text-secondary)]">
            <Palette className="h-3.5 w-3.5 text-[var(--accent-blue)]" />
            Theme
          </span>
          <select
            aria-label="Color theme"
            value={theme}
            onChange={(e) => setTheme(e.target.value as Theme)}
            className="h-7 rounded border border-[var(--border-color)] bg-[var(--bg-page)] px-2 text-xs text-[var(--text-primary)] focus:border-[var(--accent-blue)] focus:outline-none"
          >
            {THEME_OPTIONS.map((opt) => (
              <option key={opt.id} value={opt.id}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>

        <div className="flex items-center justify-between rounded-md px-2 py-1 text-xs">
          <div className="flex items-center gap-2">
            <span
              className={cn(
                "h-2 w-2 rounded-full",
                healthQuery.isLoading
                  ? "bg-amber-500"
                  : isConnected
                    ? "bg-emerald-500"
                    : "bg-red-500"
              )}
            />
            <span className="text-[var(--text-secondary)]">
              {healthQuery.isLoading
                ? "Checking..."
                : isConnected
                  ? "API Connected"
                  : "API Offline"}
            </span>
          </div>
        </div>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen bg-[var(--bg-page)] text-[var(--text-primary)]">
      {/* Desktop sidebar */}
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-60 border-r border-[var(--border-color)] bg-[var(--bg-card)] lg:block">
        {sidebarContent}
      </aside>

      {/* Mobile header & drawer */}
      <header className="sticky top-0 z-30 flex h-14 items-center justify-between border-b border-[var(--border-color)] bg-[var(--bg-card)] px-4 lg:hidden">
        <div className="flex items-center gap-2.5">
          <button
            type="button"
            onClick={() => setMobileOpen(true)}
            className="rounded-md p-1.5 text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)]"
            aria-label="Open navigation"
          >
            <Menu className="h-5 w-5" />
          </button>
          <span className="text-sm font-semibold">LLM Router</span>
        </div>
        <span
          className={cn(
            "h-2 w-2 rounded-full",
            isConnected ? "bg-emerald-500" : "bg-red-500"
          )}
          title={isConnected ? "API Connected" : "API Offline"}
        />
      </header>

      {mobileOpen && (
        <div className="fixed inset-0 z-40 flex lg:hidden">
          <div
            className="fixed inset-0 bg-black/40"
            onClick={() => setMobileOpen(false)}
            aria-hidden="true"
          />
          <aside className="relative z-50 w-64 border-r border-[var(--border-color)] bg-[var(--bg-card)]">
            {sidebarContent}
          </aside>
        </div>
      )}

      {/* Main content */}
      <main className="lg:pl-60">
        <div className="mx-auto max-w-6xl px-4 py-6 sm:px-6 lg:px-8">{children}</div>
      </main>
    </div>
  );
}
