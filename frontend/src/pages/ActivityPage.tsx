import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, RefreshCw, Search } from "lucide-react";
import { routerApi } from "@/services/api";
import { formatCurrency, formatLatency, formatTimestamp, formatTokens } from "@/lib/utils";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/Card";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";

export function ActivityPage() {
  const [limit] = useState(15);
  const [offset, setOffset] = useState(0);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [selectedRequestId, setSelectedRequestId] = useState<string | null>(null);

  const historyQuery = useQuery({
    queryKey: ["analytics", "recent", limit, offset],
    queryFn: () => routerApi.analyticsRecentRequests(limit, offset),
  });

  const detailQuery = useQuery({
    queryKey: ["request", selectedRequestId],
    queryFn: () => routerApi.getRequestDetail(selectedRequestId!),
    enabled: Boolean(selectedRequestId),
  });

  const items = (historyQuery.data?.items || []).filter((item) => {
    if (statusFilter !== "all" && item.status !== statusFilter) return false;
    if (search.trim()) {
      const q = search.toLowerCase();
      return (
        item.model.toLowerCase().includes(q) ||
        item.request_id.toLowerCase().includes(q) ||
        (item.task_category || "").toLowerCase().includes(q)
      );
    }
    return true;
  });

  const total = historyQuery.data?.total || 0;

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Activity</h1>
          <p className="mt-1 text-sm text-[var(--text-secondary)]">
            Searchable request history with routing decisions and fallback attempts.
          </p>
        </div>
        <Button variant="secondary" size="sm" onClick={() => historyQuery.refetch()}>
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh
        </Button>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <div className="relative flex-1 sm:max-w-xs">
          <Search className="absolute left-2.5 top-2.5 h-3.5 w-3.5 text-[var(--text-muted)]" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by model, task, or ID..."
            className="h-8 w-full rounded-md border border-[var(--border-color)] bg-[var(--bg-card)] pl-8 pr-3 text-xs focus:border-[#0070F3] focus:outline-none"
          />
        </div>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          aria-label="Filter by status"
          className="h-8 rounded-md border border-[var(--border-color)] bg-[var(--bg-card)] px-2.5 text-xs"
        >
          <option value="all">All statuses</option>
          <option value="completed">Completed</option>
          <option value="failed">Failed</option>
          <option value="rejected">Rejected</option>
        </select>
      </div>

      {historyQuery.isError && (
        <ErrorState
          message={(historyQuery.error as Error).message}
          onRetry={() => historyQuery.refetch()}
        />
      )}

      <Card>
        <CardContent className="p-0">
          {historyQuery.isLoading ? (
            <div className="space-y-3 p-5">
              <Skeleton className="h-10 w-full" />
              <Skeleton className="h-10 w-full" />
            </div>
          ) : items.length === 0 ? (
            <div className="p-5">
              <EmptyState title="No requests found" description="Try clearing filters or send a request." />
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-[var(--border-color)] text-[var(--text-muted)]">
                    <th className="px-5 py-3 font-medium">Timestamp</th>
                    <th className="px-4 py-3 font-medium">Task</th>
                    <th className="px-4 py-3 font-medium">Model</th>
                    <th className="px-4 py-3 font-medium">Policy</th>
                    <th className="px-4 py-3 font-medium">Status</th>
                    <th className="px-4 py-3 font-medium">Latency</th>
                    <th className="px-4 py-3 font-medium">Cost</th>
                    <th className="px-5 py-3 font-medium">Cache</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border-color)]">
                  {items.map((item) => (
                    <tr
                      key={item.request_id}
                      onClick={() => setSelectedRequestId(item.request_id)}
                      className="cursor-pointer hover:bg-[var(--bg-subtle)]/60"
                    >
                      <td className="px-5 py-3 text-[var(--text-secondary)]">
                        {formatTimestamp(item.created_at)}
                      </td>
                      <td className="px-4 py-3 capitalize">{item.task_category || "general"}</td>
                      <td className="px-4 py-3 font-mono font-medium text-[#0070F3]">
                        {item.model}
                      </td>
                      <td className="px-4 py-3 text-[var(--text-secondary)]">
                        {item.routing_policy || "—"}
                      </td>
                      <td className="px-4 py-3">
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
                      <td className="px-4 py-3 font-mono">{formatLatency(item.latency_ms)}</td>
                      <td className="px-4 py-3 font-mono">{formatCurrency(item.recorded_cost)}</td>
                      <td className="px-5 py-3">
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

          {/* Pagination */}
          <div className="flex items-center justify-between border-t border-[var(--border-color)] px-5 py-3 text-xs text-[var(--text-secondary)]">
            <span>
              Showing {total === 0 ? 0 : offset + 1}–{Math.min(offset + limit, total)} of {total}
            </span>
            <div className="flex items-center gap-2">
              <Button
                variant="secondary"
                size="sm"
                disabled={offset === 0}
                onClick={() => setOffset(Math.max(0, offset - limit))}
              >
                <ChevronLeft className="h-3.5 w-3.5" />
                Prev
              </Button>
              <Button
                variant="secondary"
                size="sm"
                disabled={offset + limit >= total}
                onClick={() => setOffset(offset + limit)}
              >
                Next
                <ChevronRight className="h-3.5 w-3.5" />
              </Button>
            </div>
          </div>
        </CardContent>
      </Card>

      {/* Request Detail Inspector */}
      {selectedRequestId && (
        <Card>
          <CardHeader className="flex flex-row items-center justify-between">
            <div>
              <CardTitle className="font-mono text-xs">{selectedRequestId}</CardTitle>
              <CardDescription>Full routing metadata and provider attempts</CardDescription>
            </div>
            <Button variant="ghost" size="sm" onClick={() => setSelectedRequestId(null)}>
              Close
            </Button>
          </CardHeader>
          <CardContent>
            {detailQuery.isLoading ? (
              <Skeleton className="h-24 w-full" />
            ) : detailQuery.isError ? (
              <ErrorState message={(detailQuery.error as Error).message} />
            ) : detailQuery.data ? (
              <div className="space-y-4 text-xs">
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                  <div>
                    <p className="text-[var(--text-muted)]">Usage Source</p>
                    <p className="font-mono">{detailQuery.data.request.usage_source || "—"}</p>
                  </div>
                  <div>
                    <p className="text-[var(--text-muted)]">Tokens (In / Out)</p>
                    <p className="font-mono">
                      {formatTokens(detailQuery.data.request.input_tokens)} /{" "}
                      {formatTokens(detailQuery.data.request.output_tokens)}
                    </p>
                  </div>
                  <div>
                    <p className="text-[var(--text-muted)]">Estimated / Avoided Cost</p>
                    <p className="font-mono">
                      {formatCurrency(detailQuery.data.request.estimated_cost)} /{" "}
                      {formatCurrency(detailQuery.data.request.avoided_cost)}
                    </p>
                  </div>
                  <div>
                    <p className="text-[var(--text-muted)]">Fallback / Exploration</p>
                    <p className="font-mono">
                      {String(detailQuery.data.request.fallback_used)} /{" "}
                      {String(detailQuery.data.request.exploration_used)}
                    </p>
                  </div>
                </div>

                {detailQuery.data.request.routing_reason && (
                  <p className="rounded-md bg-[var(--bg-subtle)] p-2.5">
                    <span className="font-medium">Routing Reason:</span>{" "}
                    {detailQuery.data.request.routing_reason}
                  </p>
                )}

                <div>
                  <h4 className="mb-1.5 font-medium text-[var(--text-secondary)]">
                    Provider Attempts ({detailQuery.data.attempts.length})
                  </h4>
                  {detailQuery.data.attempts.length === 0 ? (
                    <p className="text-[var(--text-muted)]">
                      No provider calls made (served from cache or rejected by budget).
                    </p>
                  ) : (
                    <div className="space-y-1.5">
                      {detailQuery.data.attempts.map((a) => (
                        <div
                          key={a.id}
                          className="flex items-center justify-between rounded border border-[var(--border-color)] px-3 py-2 font-mono"
                        >
                          <span>
                            {a.model} ({a.provider})
                          </span>
                          <div className="flex items-center gap-3">
                            <span>{formatLatency(a.latency_ms)}</span>
                            <Badge variant={a.status === "completed" ? "success" : "error"}>
                              {a.error_code || a.status}
                            </Badge>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            ) : null}
          </CardContent>
        </Card>
      )}
    </div>
  );
}
