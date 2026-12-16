import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, RefreshCw, Terminal } from "lucide-react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { routerApi } from "@/services/api";
import { formatCurrency, formatLatency, formatTimestamp } from "@/lib/utils";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/Card";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";

export function OverviewPage() {
  const overviewQuery = useQuery({
    queryKey: ["analytics", "overview"],
    queryFn: routerApi.analyticsOverview,
  });
  const usageQuery = useQuery({
    queryKey: ["analytics", "usage"],
    queryFn: routerApi.analyticsUsage,
  });
  const modelsQuery = useQuery({
    queryKey: ["analytics", "models"],
    queryFn: routerApi.analyticsModels,
  });
  const recentQuery = useQuery({
    queryKey: ["analytics", "recent", 5, 0],
    queryFn: () => routerApi.analyticsRecentRequests(5, 0),
  });

  const refetchAll = () => {
    overviewQuery.refetch();
    usageQuery.refetch();
    modelsQuery.refetch();
    recentQuery.refetch();
  };

  const overview = overviewQuery.data;
  const successRate =
    overview && overview.total_requests > 0
      ? ((overview.successful_requests / overview.total_requests) * 100).toFixed(1)
      : "0.0";

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Overview</h1>
          <p className="mt-1 text-sm text-[var(--text-secondary)]">
            System health, routing activity, and cost efficiency at a glance.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button variant="secondary" size="sm" onClick={refetchAll}>
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </Button>
          <Link to="/playground">
            <Button size="sm">
              <Terminal className="h-3.5 w-3.5" />
              Open Playground
              <ArrowRight className="h-3.5 w-3.5" />
            </Button>
          </Link>
        </div>
      </div>

      {overviewQuery.isError && (
        <ErrorState
          title="Backend connection failed"
          message={(overviewQuery.error as Error).message}
          onRetry={refetchAll}
        />
      )}

      {/* Key metrics */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-5">
        {overviewQuery.isLoading ? (
          Array.from({ length: 5 }).map((_, idx) => (
            <Card key={idx}>
              <CardContent className="space-y-2">
                <Skeleton className="h-3 w-20" />
                <Skeleton className="h-7 w-24" />
              </CardContent>
            </Card>
          ))
        ) : overview ? (
          <>
            <Card>
              <CardContent>
                <p className="text-xs text-[var(--text-secondary)]">Total Requests</p>
                <p className="mt-1 font-mono text-2xl font-medium">
                  {overview.total_requests.toLocaleString()}
                </p>
              </CardContent>
            </Card>
            <Card>
              <CardContent>
                <p className="text-xs text-[var(--text-secondary)]">Success Rate</p>
                <p className="mt-1 font-mono text-2xl font-medium">{successRate}%</p>
              </CardContent>
            </Card>
            <Card>
              <CardContent>
                <p className="text-xs text-[var(--text-secondary)]">Recorded Cost</p>
                <p className="mt-1 font-mono text-2xl font-medium">
                  {formatCurrency(overview.total_recorded_cost)}
                </p>
              </CardContent>
            </Card>
            <Card>
              <CardContent>
                <p className="text-xs text-[var(--text-secondary)]">Avg Latency</p>
                <p className="mt-1 font-mono text-2xl font-medium">
                  {formatLatency(overview.average_latency_ms)}
                </p>
              </CardContent>
            </Card>
            <Card>
              <CardContent>
                <p className="text-xs text-[var(--text-secondary)]">Cache Hit Rate</p>
                <p className="mt-1 font-mono text-2xl font-medium">{overview.cache_hit_rate}%</p>
              </CardContent>
            </Card>
          </>
        ) : null}
      </div>

      {/* Compact trend chart + Top models */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>Request Trend</CardTitle>
            <CardDescription>Daily request volume over time</CardDescription>
          </CardHeader>
          <CardContent>
            {usageQuery.isLoading ? (
              <Skeleton className="h-52 w-full" />
            ) : !usageQuery.data || usageQuery.data.length === 0 ? (
              <EmptyState
                title="No usage data yet"
                description="Send a request in the Playground to see daily traffic trends."
              />
            ) : (
              <div className="h-52 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={usageQuery.data}>
                    <CartesianGrid strokeDasharray="3 3" stroke="var(--border-color)" />
                    <XAxis dataKey="date" tick={{ fontSize: 11, fill: "var(--text-muted)" }} />
                    <YAxis tick={{ fontSize: 11, fill: "var(--text-muted)" }} allowDecimals={false} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "var(--bg-card)",
                        borderColor: "var(--border-color)",
                        fontSize: "12px",
                      }}
                    />
                    <Area
                      type="monotone"
                      dataKey="request_count"
                      name="Requests"
                      stroke="#171717"
                      fill="#171717"
                      fillOpacity={0.08}
                    />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Top Models</CardTitle>
            <CardDescription>Most frequently selected models</CardDescription>
          </CardHeader>
          <CardContent>
            {modelsQuery.isLoading ? (
              <div className="space-y-3">
                <Skeleton className="h-8 w-full" />
                <Skeleton className="h-8 w-full" />
              </div>
            ) : !modelsQuery.data || modelsQuery.data.length === 0 ? (
              <EmptyState title="No model calls yet" description="Run prompts to populate stats." />
            ) : (
              <div className="space-y-3">
                {[...modelsQuery.data]
                  .sort((a, b) => b.request_count - a.request_count)
                  .slice(0, 5)
                  .map((m) => (
                    <div
                      key={m.model_name}
                      className="flex items-center justify-between border-b border-[var(--border-color)] pb-2.5 last:border-0 last:pb-0"
                    >
                      <div>
                        <p className="font-mono text-xs font-medium">{m.model_name}</p>
                        <p className="text-[11px] text-[var(--text-muted)]">
                          Avg {formatLatency(m.average_latency_ms)}
                        </p>
                      </div>
                      <Badge>{m.request_count} reqs</Badge>
                    </div>
                  ))}
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Recent requests */}
      <Card>
        <CardHeader className="flex flex-row items-center justify-between">
          <div>
            <CardTitle>Recent Requests</CardTitle>
            <CardDescription>Latest 5 routed requests</CardDescription>
          </div>
          <Link
            to="/activity"
            className="text-xs font-medium text-[#0070F3] hover:underline"
          >
            View all activity
          </Link>
        </CardHeader>
        <CardContent>
          {recentQuery.isLoading ? (
            <div className="space-y-2">
              <Skeleton className="h-10 w-full" />
              <Skeleton className="h-10 w-full" />
            </div>
          ) : !recentQuery.data || recentQuery.data.items.length === 0 ? (
            <EmptyState
              title="No requests yet"
              description="Submit your first prompt in the Playground."
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-[var(--border-color)] text-[var(--text-muted)]">
                    <th className="pb-2 font-medium">Time</th>
                    <th className="pb-2 font-medium">Model</th>
                    <th className="pb-2 font-medium">Policy</th>
                    <th className="pb-2 font-medium">Status</th>
                    <th className="pb-2 font-medium">Latency</th>
                    <th className="pb-2 font-medium">Cost</th>
                    <th className="pb-2 font-medium">Cache</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border-color)]">
                  {recentQuery.data.items.map((item) => (
                    <tr key={item.request_id}>
                      <td className="py-2.5 text-[var(--text-secondary)]">
                        {formatTimestamp(item.created_at)}
                      </td>
                      <td className="py-2.5 font-mono font-medium">{item.model}</td>
                      <td className="py-2.5 text-[var(--text-secondary)]">
                        {item.routing_policy || "—"}
                      </td>
                      <td className="py-2.5">
                        <Badge
                          variant={
                            item.status === "completed"
                              ? "success"
                              : item.status === "rejected"
                                ? "warning"
                                : "error"
                          }
                        >
                          {item.status}
                        </Badge>
                      </td>
                      <td className="py-2.5 font-mono">{formatLatency(item.latency_ms)}</td>
                      <td className="py-2.5 font-mono">{formatCurrency(item.recorded_cost)}</td>
                      <td className="py-2.5">
                        {item.cache_hit ? (
                          <Badge variant="blue">{item.cache_type || "hit"}</Badge>
                        ) : (
                          <span className="text-[var(--text-muted)]">miss</span>
                        )}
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
