import { useQuery } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { routerApi } from "@/services/api";
import { formatCurrency, formatLatency, formatTokens } from "@/lib/utils";
import { Button } from "@/components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/Card";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { InfoTooltip } from "@/components/ui/Tooltip";

export function AnalyticsPage() {
  const overviewQuery = useQuery({
    queryKey: ["analytics", "overview"],
    queryFn: routerApi.analyticsOverview,
  });
  const modelsQuery = useQuery({
    queryKey: ["analytics", "models"],
    queryFn: routerApi.analyticsModels,
  });
  const usageQuery = useQuery({
    queryKey: ["analytics", "usage"],
    queryFn: routerApi.analyticsUsage,
  });
  const perfQuery = useQuery({
    queryKey: ["analytics", "performance"],
    queryFn: routerApi.analyticsPerformance,
  });

  const refetchAll = () => {
    overviewQuery.refetch();
    modelsQuery.refetch();
    usageQuery.refetch();
    perfQuery.refetch();
  };

  const overview = overviewQuery.data;

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Analytics</h1>
          <p className="mt-1 text-sm text-[var(--text-secondary)]">
            Detailed routing performance, cache effectiveness, and task-level model metrics.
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

      {/* Cache & Adaptive Summary */}
      {overview && (
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
          <Card>
            <CardContent>
              <p className="flex items-center gap-1.5 text-xs text-[var(--text-secondary)]">
                Exact / Semantic Hits
                <InfoTooltip text="Exact hits match SHA-256 keys; semantic hits match pgvector embeddings above threshold." />
              </p>
              <p className="mt-1 font-mono text-xl font-medium">
                {overview.exact_cache_hits} / {overview.semantic_cache_hits}
              </p>
            </CardContent>
          </Card>
          <Card>
            <CardContent>
              <p className="text-xs text-[var(--text-secondary)]">Tokens Processed</p>
              <p className="mt-1 font-mono text-xl font-medium">
                {formatTokens(overview.total_tokens_processed)}
              </p>
            </CardContent>
          </Card>
          <Card>
            <CardContent>
              <p className="text-xs text-[var(--text-secondary)]">Fallback / Rejections</p>
              <p className="mt-1 font-mono text-xl font-medium">
                {overview.fallback_count} / {overview.rejected_requests}
              </p>
            </CardContent>
          </Card>
          <Card>
            <CardContent>
              <p className="flex items-center gap-1.5 text-xs text-[var(--text-secondary)]">
                Adaptive Explorations
                <InfoTooltip text="Requests where UCB exploration selected an under-tested eligible model." />
              </p>
              <p className="mt-1 font-mono text-xl font-medium">{overview.exploration_count}</p>
            </CardContent>
          </Card>
        </div>
      )}

      {/* Charts */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Model Usage Distribution</CardTitle>
            <CardDescription>Requests handled per model</CardDescription>
          </CardHeader>
          <CardContent>
            {modelsQuery.isLoading ? (
              <Skeleton className="h-56 w-full" />
            ) : !modelsQuery.data || modelsQuery.data.length === 0 ? (
              <EmptyState title="No model data" description="Send requests to view distribution." />
            ) : (
              <div className="h-56 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={modelsQuery.data}>
                    <CartesianGrid strokeDasharray="3 3" stroke="var(--border-color)" />
                    <XAxis dataKey="model_name" tick={{ fontSize: 11, fill: "var(--text-muted)" }} />
                    <YAxis tick={{ fontSize: 11, fill: "var(--text-muted)" }} allowDecimals={false} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "var(--bg-card)",
                        borderColor: "var(--border-color)",
                        fontSize: "12px",
                      }}
                    />
                    <Bar dataKey="request_count" name="Requests" fill="#171717" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Daily Cost & Cache Hits</CardTitle>
            <CardDescription>Recorded spend vs cache reuse per day</CardDescription>
          </CardHeader>
          <CardContent>
            {usageQuery.isLoading ? (
              <Skeleton className="h-56 w-full" />
            ) : !usageQuery.data || usageQuery.data.length === 0 ? (
              <EmptyState title="No daily usage" description="Daily metrics will appear here." />
            ) : (
              <div className="h-56 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart
                    data={usageQuery.data.map((d) => ({
                      ...d,
                      recorded_cost_num: Number(d.recorded_cost),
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
                    <Line
                      type="monotone"
                      dataKey="recorded_cost_num"
                      name="Recorded Cost ($)"
                      stroke="#171717"
                      strokeWidth={2}
                    />
                    <Line
                      type="monotone"
                      dataKey="cache_hits"
                      name="Cache Hits"
                      stroke="#0070F3"
                      strokeWidth={2}
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Model Performance by Task Category */}
      <Card>
        <CardHeader>
          <CardTitle>Adaptive Performance by Model & Task</CardTitle>
          <CardDescription>
            Exponential moving average (EMA) reward, latency, reliability, and user feedback
          </CardDescription>
        </CardHeader>
        <CardContent className="p-0">
          {perfQuery.isLoading ? (
            <div className="p-5">
              <Skeleton className="h-24 w-full" />
            </div>
          ) : !perfQuery.data || perfQuery.data.length === 0 ? (
            <div className="p-5">
              <EmptyState
                title="No adaptive performance stats yet"
                description="Run requests using any policy to record per-task model performance."
              />
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-[var(--border-color)] text-[var(--text-muted)]">
                    <th className="px-5 py-3 font-medium">Model</th>
                    <th className="px-4 py-3 font-medium">Task</th>
                    <th className="px-4 py-3 font-medium">Requests</th>
                    <th className="px-4 py-3 font-medium">Success Rate</th>
                    <th className="px-4 py-3 font-medium">Avg Latency</th>
                    <th className="px-4 py-3 font-medium">Avg Cost</th>
                    <th className="px-4 py-3 font-medium">EMA Reward</th>
                    <th className="px-5 py-3 font-medium">Feedback</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border-color)]">
                  {perfQuery.data.map((row) => (
                    <tr key={`${row.model_identifier}-${row.task_category}`}>
                      <td className="px-5 py-2.5 font-mono font-medium">{row.model_identifier}</td>
                      <td className="px-4 py-2.5 capitalize">{row.task_category}</td>
                      <td className="px-4 py-2.5 font-mono">{row.total_requests}</td>
                      <td className="px-4 py-2.5 font-mono">
                        {(row.success_rate * 100).toFixed(1)}%
                      </td>
                      <td className="px-4 py-2.5 font-mono">{formatLatency(row.avg_latency_ms)}</td>
                      <td className="px-4 py-2.5 font-mono">{formatCurrency(row.avg_cost)}</td>
                      <td className="px-4 py-2.5 font-mono">{row.avg_reward.toFixed(3)}</td>
                      <td className="px-5 py-2.5 font-mono">
                        {row.feedback_count > 0
                          ? `${(row.avg_feedback_score * 100).toFixed(0)}% (${row.feedback_count})`
                          : "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
