import { createContext, useCallback, useContext, useState, type ReactNode } from "react";
import { AlertCircle, CheckCircle2, X } from "lucide-react";
import { cn } from "@/lib/utils";

interface ToastItem {
  id: number;
  title: string;
  variant: "success" | "error" | "info";
}

interface ToastContextValue {
  toast: (title: string, variant?: "success" | "error" | "info") => void;
}

const ToastContext = createContext<ToastContextValue | null>(null);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);

  const toast = useCallback((title: string, variant: "success" | "error" | "info" = "info") => {
    const id = Date.now() + Math.random();
    setItems((prev) => [...prev, { id, title, variant }]);
    setTimeout(() => {
      setItems((prev) => prev.filter((t) => t.id !== id));
    }, 4000);
  }, []);

  return (
    <ToastContext.Provider value={{ toast }}>
      {children}
      <div className="fixed bottom-4 right-4 z-50 flex flex-col gap-2">
        {items.map((item) => (
          <div
            key={item.id}
            className={cn(
              "flex items-center gap-2.5 rounded-lg border border-[var(--border-color)] bg-[var(--bg-card)] px-4 py-3 text-sm shadow-md",
              item.variant === "error" && "border-red-300 dark:border-red-900"
            )}
          >
            {item.variant === "success" && <CheckCircle2 className="h-4 w-4 text-emerald-600" />}
            {item.variant === "error" && <AlertCircle className="h-4 w-4 text-red-600" />}
            <span className="text-[var(--text-primary)]">{item.title}</span>
            <button
              type="button"
              onClick={() => setItems((prev) => prev.filter((t) => t.id !== item.id))}
              className="ml-2 text-[var(--text-muted)] hover:text-[var(--text-primary)]"
              aria-label="Dismiss notification"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast() {
  const ctx = useContext(ToastContext);
  if (!ctx) throw new Error("useToast must be used within ToastProvider");
  return ctx;
}
