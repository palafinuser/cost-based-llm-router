import { useEffect, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw, ShieldAlert } from "lucide-react";
import { ApiError, routerApi } from "@/services/api";
import { formatCurrency, formatTimestamp } from "@/lib/utils";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/Card";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { Switch } from "@/components/ui/Switch";
import { useToast } from "@/components/ui/Toast";

export function BudgetsPage() {
  const { toast } = useToast();
  const queryClient = useQueryClient();

  const [limit, setLimit] = useState("10.0");
  const [period, setPeriod] = useState<"daily" | "monthly">("monthly");
  const [enabled, setEnabled] = useState(true);
  const [confirmOpen, setConfirmOpen] = useState(false);

  const usageQuery = useQuery({
    queryKey: ["budgets", "usage"],
    queryFn: routerApi.getBudgetUsage,
    retry: false,
  });

  useEffect(() => {
    if (usageQuery.data) {
      setLimit(String(usageQuery.data.configured_budget));
      setPeriod(usageQuery.data.period);
      setEnabled(usageQuery.data.enabled);
    }
  }, [usageQuery.data]);

  const saveMutation = useMutation({
    mutationFn: routerApi.upsertBudget,
    onSuccess: (saved) => {
      queryClient.invalidateQueries({ queryKey: ["budgets"] });
      toast(`Budget updated: ${formatCurrency(saved.limit)} (${saved.period})`, "success");
    },
    onError: (err: Error) => toast(err.message, "error"),
  });

  const isNotConfigured =
    usageQuery.isError &&
    usageQuery.error instanceof ApiError &&
    usageQuery.error.status === 404;

  const handleSave = (e: FormEvent) => {
    e.preventDefault();
    const numLimit = Number(limit);
    if (Number.isNaN(numLimit) || numLimit < 0) {
      toast("Budget limit must be 0 or greater.", "error");
      return;
    }
    if (!enabled || numLimit === 0) {
      setConfirmOpen(true);
      return;
    }
    saveMutation.mutate({ limit: numLimit, period, enabled });
  };

  const usage = usageQuery.data;
  const pct = usage ? Math.min(100, usage.percentage_consumed) : 0;

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Budgets</h1>
          <p className="mt-1 text-sm text-[var(--text-secondary)]">
            Configure global spending limits and monitor real-time budget consumption.
          </p>
        </div>
        <Button variant="secondary" size="sm" onClick={() => usageQuery.refetch()}>
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh
        </Button>
      </div>

      {usageQuery.isError && !isNotConfigured && (
        <ErrorState
          message={(usageQuery.error as Error).message}
          onRetry={() => usageQuery.refetch()}
        />
      )}

      {usageQuery.isLoading ? (
        <Skeleton className="h-36 w-full" />
      ) : isNotConfigured ? (
        <EmptyState
          title="No global budget configured"
          description="Set a daily or monthly spending cap below to enable budget enforcement."
        />
      ) : usage ? (
        <Card>
          <CardHeader className="flex flex-row items-center justify-between">
            <div>
              <CardTitle>Current {usage.period} Budget</CardTitle>
              <CardDescription>
                Window: {formatTimestamp(usage.period_start)} → {formatTimestamp(usage.period_end)}
              </CardDescription>
            </div>
            <Badge variant={usage.enabled ? "success" : "warning"}>
              {usage.enabled ? "Enforced" : "Disabled"}
            </Badge>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
              <div>
                <p className="text-xs text-[var(--text-muted)]">Configured Limit</p>
                <p className="mt-1 font-mono text-lg font-medium">
                  {formatCurrency(usage.configured_budget)}
                </p>
              </div>
              <div>
                <p className="text-xs text-[var(--text-muted)]">Recorded Spending</p>
                <p className="mt-1 font-mono text-lg font-medium">
                  {formatCurrency(usage.current_spending)}
                </p>
              </div>
              <div>
                <p className="text-xs text-[var(--text-muted)]">Active Reservations</p>
                <p className="mt-1 font-mono text-lg font-medium">
                  {formatCurrency(usage.reserved_amount)}
                </p>
              </div>
              <div>
                <p className="text-xs text-[var(--text-muted)]">Remaining</p>
                <p className="mt-1 font-mono text-lg font-medium">
                  {formatCurrency(usage.remaining_budget)}
                </p>
              </div>
            </div>

            <div>
              <div className="mb-1 flex justify-between text-xs text-[var(--text-secondary)]">
                <span>Utilization</span>
                <span className="font-mono">{usage.percentage_consumed}%</span>
              </div>
              <div className="h-2 w-full overflow-hidden rounded-full bg-[var(--bg-subtle)]">
                <div
                  className={`h-full transition-all ${
                    pct >= 90 ? "bg-red-600" : pct >= 70 ? "bg-amber-500" : "bg-[#171717] dark:bg-[#ededed]"
                  }`}
                  style={{ width: `${pct}%` }}
                />
              </div>
            </div>

            <div className="flex gap-6 text-xs text-[var(--text-secondary)]">
              <span>
                Processed: <strong className="font-mono">{usage.requests_processed}</strong>
              </span>
              <span>
                Rejected (Over-budget):{" "}
                <strong className="font-mono">{usage.rejected_requests}</strong>
              </span>
            </div>
          </CardContent>
        </Card>
      ) : null}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>Configure Budget</CardTitle>
            <CardDescription>
              Updates apply immediately to all incoming non-cached requests.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSave} className="space-y-4">
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <div>
                  <label className="mb-1.5 block text-xs font-medium text-[var(--text-secondary)]">
                    Spending Limit ($)
                  </label>
                  <input
                    type="number"
                    step="0.0001"
                    min="0"
                    value={limit}
                    onChange={(e) => setLimit(e.target.value)}
                    className="h-9 w-full rounded-md border border-[var(--border-color)] bg-[var(--bg-page)] px-3 font-mono text-sm"
                  />
                </div>
                <div>
                  <label className="mb-1.5 block text-xs font-medium text-[var(--text-secondary)]">
                    Reset Period
                  </label>
                  <select
                    value={period}
                    onChange={(e) => setPeriod(e.target.value as "daily" | "monthly")}
                    className="h-9 w-full rounded-md border border-[var(--border-color)] bg-[var(--bg-card)] px-3 text-sm"
                  >
                    <option value="daily">Daily</option>
                    <option value="monthly">Monthly</option>
                  </select>
                </div>
              </div>

              <div className="flex items-center justify-between rounded-md border border-[var(--border-color)] px-3 py-2.5">
                <div>
                  <p className="text-sm font-medium">Enable Budget Enforcement</p>
                  <p className="text-xs text-[var(--text-secondary)]">
                    Reject requests when estimated cost exceeds remaining balance.
                  </p>
                </div>
                <Switch
                  checked={enabled}
                  onCheckedChange={setEnabled}
                  label="Enable budget enforcement"
                />
              </div>

              <Button type="submit" disabled={saveMutation.isPending}>
                {saveMutation.isPending ? "Saving..." : "Save Budget Configuration"}
              </Button>
            </form>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <ShieldAlert className="h-4 w-4 text-amber-600" />
              Enforcement Behavior
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-2.5 text-xs text-[var(--text-secondary)]">
            <p>
              <strong>1. Cache hits bypass budget:</strong> Exact and semantic cache hits cost $0 and
              do not reserve budget.
            </p>
            <p>
              <strong>2. Pre-call reservation:</strong> On a cache miss, the router reserves the
              pre-call <span className="font-mono">estimated_cost</span> before calling any
              provider.
            </p>
            <p>
              <strong>3. Over-budget rejection:</strong> Requests exceeding remaining balance fail
              fast with HTTP <span className="font-mono">429 BUDGET_EXCEEDED</span> and never
              invoke the provider.
            </p>
          </CardContent>
        </Card>
      </div>

      <ConfirmDialog
        open={confirmOpen}
        title="Confirm budget change"
        description={
          !enabled
            ? "Disabling budget enforcement allows requests to run without spending caps."
            : "Setting a $0.00 budget limit will reject all non-cached requests."
        }
        confirmLabel="Apply Change"
        danger={!enabled}
        onCancel={() => setConfirmOpen(false)}
        onConfirm={() => {
          setConfirmOpen(false);
          saveMutation.mutate({ limit: Number(limit), period, enabled });
        }}
      />
    </div>
  );
}
