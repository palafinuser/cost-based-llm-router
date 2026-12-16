import { useQuery } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { routerApi } from "@/services/api";
import { formatCurrency } from "@/lib/utils";
import { Button } from "@/components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/Card";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";

export function CostsPage() {
  const overviewQuery = useQuery({
    queryKey: ["analytics", "overview"],
    queryFn: routerApi.analyticsOverview,
  });
  const modelsQuery = useQuery({
    queryKey: ["analytics", "models"],
    queryFn: routerApi.analyticsModels,
  });
  const registryQuery = useQuery({
    queryKey: ["models"],
    queryFn: routerApi.listModels,
  });
  const usageQuery = useQuery({
    queryKey: ["analytics", "usage"],
    queryFn: routerApi.analyticsUsage,
  });
  const recentQuery = useQuery({
    queryKey: ["analytics", "recent", 50, 0],
    queryFn: () => routerApi.analyticsRecentRequests(50, 0),
  });

  const refetchAll = () => {
    overviewQuery.refetch();
    modelsQuery.refetch();
    usageQuery.refetch();
    recentQuery.refetch();
  };

  // Aggregate estimated cost from recent requests and cost by provider from models + registry
  const providerByModel = new Map(
    (registryQuery.data || []).map((m) => [m.model_identifier, m.provider])
  );
  const costByProvider = new Map<string, number>();
  for (const m of modelsQuery.data || []) {
    const prov = providerByModel.get(m.model_name) || "unknown";
    costByProvider.set(prov, (costByProvider.get(prov) || 0) + Number(m.total_recorded_cost));
  }

  const recentItems = recentQuery.data?.items || [];
  const hasEstimated = recentItems.some((r) => r.estimated_cost !== null);
  const totalEstimatedRecent = hasEstimated
    ? recentItems.reduce((acc, r) => acc + (r.estimated_cost ? Number(r.estimated_cost) : 0), 0)
    : null;

  const overview = overviewQuery.data;
  const avgCostPerRequest =
    overview && overview.total_requests > 0
      ? Number(overview.total_recorded_cost) / overview.total_requests
      : null;

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Costs</h1>
          <p className="mt-1 text-sm text-[var(--text-secondary)]">
            Breakdown of estimated, recorded, and cache-avoided expenditure.
          </p>
        </div>
        <Button variant="secondary" size="sm" onClick={refetchAll}>
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh
        </Button>
      </div>

      {overviewQuery.isError && (
        <ErrorState message={(overviewQuery.error as Error).message} onRetry={refetchAll} />
      )}

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Card>
          <CardContent>
            <p className="text-xs text-[var(--text-secondary)]">Total Recorded Cost</p>
            <p className="mt-1 font-mono text-2xl font-medium">
              {overviewQuery.isLoading ? (
                <Skeleton className="h-7 w-24" />
              ) : (
                formatCurrency(overview?.total_recorded_cost)
              )}
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardContent>
            <p className="text-xs text-[var(--text-secondary)]">Avoided via Caching</p>
            <p className="mt-1 font-mono text-2xl font-medium text-emerald-600">
              {overviewQuery.isLoading ? (
                <Skeleton className="h-7 w-24" />
              ) : (
                formatCurrency(overview?.estimated_cache_savings)
              )}
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardContent>
            <p className="text-xs text-[var(--text-secondary)]">Avg Cost / Request</p>
            <p className="mt-1 font-mono text-2xl font-medium">
              {formatCurrency(avgCostPerRequest)}
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardContent>
            <p className="text-xs text-[var(--text-secondary)]">Estimated (Last 50 Reqs)</p>
            <p className="mt-1 font-mono text-2xl font-medium">
              {formatCurrency(totalEstimatedRecent)}
            </p>
          </CardContent>
        </Card>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Cost by Model</CardTitle>
            <CardDescription>Total recorded cost grouped by model</CardDescription>
          </CardHeader>
          <CardContent>
            {!modelsQuery.data || modelsQuery.data.length === 0 ? (
              <EmptyState title="No cost data yet" description="Submit requests to view costs." />
            ) : (
              <div className="space-y-3">
                {modelsQuery.data.map((m) => (
                  <div
                    key={m.model_name}
                    className="flex items-center justify-between border-b border-[var(--border-color)] pb-2.5 last:border-0"
                  >
                    <div>
                      <p className="font-mono text-xs font-medium">{m.model_name}</p>
                      <p className="text-[11px] text-[var(--text-muted)]">
                        {m.request_count} requests
                      </p>
                    </div>
                    <span className="font-mono text-xs font-medium">
                      {formatCurrency(m.total_recorded_cost)}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Cost by Provider</CardTitle>
            <CardDescription>
              Mock costs are simulated; Ollama local inference reports $0.00 API spend
            </CardDescription>
          </CardHeader>
          <CardContent>
            {costByProvider.size === 0 ? (
              <EmptyState title="No provider spend" description="No recorded calls yet." />
            ) : (
              <div className="space-y-3">
                {Array.from(costByProvider.entries()).map(([prov, cost]) => (
                  <div
                    key={prov}
                    className="flex items-center justify-between border-b border-[var(--border-color)] pb-2.5 last:border-0"
                  >
                    <span className="font-mono text-xs font-medium capitalize">{prov}</span>
                    <span className="font-mono text-xs">{formatCurrency(cost)}</span>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Historical Daily Cost</CardTitle>
          <CardDescription>Daily recorded expenditure</CardDescription>
        </CardHeader>
        <CardContent>
          {!usageQuery.data || usageQuery.data.length === 0 ? (
            <EmptyState title="No historical cost data" description="Cost history appears here." />
          ) : (
            <div className="h-56 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={usageQuery.data.map((d) => ({
                    date: d.date,
                    cost: Number(d.recorded_cost),
                  }))}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="var(--border-color)" />
                  <XAxis dataKey="date" tick={{ fontSize: 11, fill: "var(--text-muted)" }} />
                  <YAxis tick={{ fontSize: 11, fill: "var(--text-muted)" }} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "var(--bg-card)",
                      borderColor: "var(--border-color)",
                      fontSize: "12px",
                    }}
                  />
                  <Bar dataKey="cost" name="Recorded Cost ($)" fill="#171717" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
