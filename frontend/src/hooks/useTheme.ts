import { useEffect, useState } from "react";

export type Theme = "light" | "indigo" | "dark" | "slate" | "nord";

export interface ThemeOption {
  id: Theme;
  label: string;
  isDark: boolean;
}

export const THEME_OPTIONS: ThemeOption[] = [
  { id: "light", label: "Vercel Light", isDark: false },
  { id: "indigo", label: "Stripe Indigo", isDark: false },
  { id: "dark", label: "Vercel Dark", isDark: true },
  { id: "slate", label: "Linear Slate", isDark: true },
  { id: "nord", label: "Nord Frost", isDark: true },
];

const DARK_THEMES = new Set<Theme>(["dark", "slate", "nord"]);
const VALID_THEMES = new Set<string>(THEME_OPTIONS.map((t) => t.id));

export function useTheme() {
  const [theme, setTheme] = useState<Theme>(() => {
    if (typeof window === "undefined") return "light";
    const saved = localStorage.getItem("router_theme");
    return saved && VALID_THEMES.has(saved) ? (saved as Theme) : "light";
  });

  useEffect(() => {
    const root = document.documentElement;
    root.setAttribute("data-theme", theme);
    if (DARK_THEMES.has(theme)) {
      root.classList.add("dark");
    } else {
      root.classList.remove("dark");
    }
    localStorage.setItem("router_theme", theme);
  }, [theme]);

  return {
    theme,
    setTheme,
    toggleTheme: () => setTheme((prev) => (DARK_THEMES.has(prev) ? "light" : "dark")),
  };
}
