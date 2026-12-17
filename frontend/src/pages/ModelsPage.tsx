import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Play, Plus, RefreshCw } from "lucide-react";
import { routerApi } from "@/services/api";
import type { ModelItem } from "@/types/api";
import { formatCurrency, formatLatency, formatTimestamp } from "@/lib/utils";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/Card";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/States";
import { Switch } from "@/components/ui/Switch";
import { useToast } from "@/components/ui/Toast";

export function ModelsPage() {
  const { toast } = useToast();
  const queryClient = useQueryClient();

  const [providerFilter, setProviderFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState("all");
  const [selectedModel, setSelectedModel] = useState<ModelItem | null>(null);
  const [showRegister, setShowRegister] = useState(false);

  const [regId, setRegId] = useState("");
  const [regName, setRegName] = useState("");
  const [regTier, setRegTier] = useState<"low" | "medium" | "high">("medium");
  const [regLatency, setRegLatency] = useState("800");
  const regContext = 8192;

  const modelsQuery = useQuery({
    queryKey: ["models"],
    queryFn: routerApi.listModels,
  });

  const providersQuery = useQuery({
    queryKey: ["providers"],
    queryFn: routerApi.listProviders,
  });

  const benchmarksQuery = useQuery({
    queryKey: ["models", selectedModel?.model_identifier, "benchmarks"],
    queryFn: () => routerApi.listModelBenchmarks(selectedModel!.model_identifier),
    enabled: Boolean(selectedModel),
  });

  const toggleMutation = useMutation({
    mutationFn: ({ id, enabled }: { id: string; enabled: boolean }) =>
      routerApi.setModelEnabled(id, enabled),
    onSuccess: (updated) => {
      queryClient.invalidateQueries({ queryKey: ["models"] });
      toast(
        `${updated.model_identifier} ${updated.enabled ? "enabled" : "disabled"}`,
        "success"
      );
      if (selectedModel?.model_identifier === updated.model_identifier) {
        setSelectedModel(updated);
      }
    },
    onError: (err: Error) => toast(err.message, "error"),
  });

  const benchmarkMutation = useMutation({
    mutationFn: (id: string) => routerApi.benchmarkModel(id, { update_quality_tier: false }),
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ["models"] });
      queryClient.invalidateQueries({
        queryKey: ["models", res.model_identifier, "benchmarks"],
      });
      toast(
        `Benchmark completed for ${res.model_identifier} (${res.completed_cases} passed, ${res.failed_cases} failed)`,
        res.failed_cases > 0 ? "info" : "success"
      );
    },
    onError: (err: Error) => toast(err.message, "error"),
  });

  const registerMutation = useMutation({
    mutationFn: routerApi.registerModel,
    onSuccess: (saved) => {
      queryClient.invalidateQueries({ queryKey: ["models"] });
      setShowRegister(false);
      setRegId("");
      setRegName("");
      toast(`Registered ${saved.model_identifier}`, "success");
    },
    onError: (err: Error) => toast(err.message, "error"),
  });

  const [editInPrice, setEditInPrice] = useState("");
  const [editOutPrice, setEditOutPrice] = useState("");
  const [editLatency, setEditLatency] = useState("");
  const [editTier, setEditTier] = useState<"low" | "medium" | "high">("medium");

  const openModelDetail = (m: ModelItem) => {
    setSelectedModel(m);
    setEditInPrice(m.input_price_per_million);
    setEditOutPrice(m.output_price_per_million);
    setEditLatency(String(m.expected_latency_ms));
    setEditTier(m.quality_tier);
  };

  const updateModelMutation = useMutation({
    mutationFn: ({ id, payload }: { id: string; payload: Parameters<typeof routerApi.updateModel>[1] }) =>
      routerApi.updateModel(id, payload),
    onSuccess: (updated) => {
      queryClient.invalidateQueries({ queryKey: ["models"] });
      setSelectedModel(updated);
      toast(`Updated ${updated.model_identifier}`, "success");
    },
    onError: (err: Error) => toast(err.message, "error"),
  });

  const providerAvailMap = new Map(
    (providersQuery.data?.providers || []).map((p) => [p.name, p.available])
  );
  const allProviders = Array.from(new Set((modelsQuery.data || []).map((m) => m.provider))).sort();

  const models = (modelsQuery.data || []).filter((m) => {
    if (providerFilter !== "all" && m.provider !== providerFilter) return false;
    if (statusFilter === "enabled" && !m.enabled) return false;
    if (statusFilter === "disabled" && m.enabled) return false;
    return true;
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Models</h1>
          <p className="mt-1 text-sm text-[var(--text-secondary)]">
            Manage registered models, availability, pricing, and benchmark profiles.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button
            variant="secondary"
            size="sm"
            onClick={() => {
              modelsQuery.refetch();
              providersQuery.refetch();
            }}
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </Button>
          <Button size="sm" onClick={() => setShowRegister((v) => !v)}>
            <Plus className="h-3.5 w-3.5" />
            Register Ollama Model
          </Button>
        </div>
      </div>

      {showRegister && (
        <Card>
          <CardHeader>
            <CardTitle>Register Local Ollama Model</CardTitle>
            <CardDescription>Add a locally pulled Ollama model to the router registry.</CardDescription>
          </CardHeader>
          <CardContent>
            <form
              className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-5"
              onSubmit={(e) => {
                e.preventDefault();
                if (!regId.trim() || !regName.trim()) {
                  toast("Model identifier and Ollama name are required.", "error");
                  return;
                }
                registerMutation.mutate({
                  model_identifier: regId.trim(),
                  provider_name: "ollama",
                  model_name: regName.trim(),
                  quality_tier: regTier,
                  input_price_per_million: 0,
                  output_price_per_million: 0,
                  expected_latency_ms: Number(regLatency) || 800,
                  max_context_tokens: Number(regContext) || 8192,
                  capabilities: ["chat"],
                  enabled: true,
                });
              }}
            >
              <input
                type="text"
                placeholder="Identifier (e.g. ollama-llama3.2)"
                value={regId}
                onChange={(e) => setRegId(e.target.value)}
                className="h-9 rounded-md border border-[var(--border-color)] bg-[var(--bg-page)] px-3 text-xs"
              />
              <input
                type="text"
                placeholder="Ollama name (e.g. llama3.2:1b)"
                value={regName}
                onChange={(e) => setRegName(e.target.value)}
                className="h-9 rounded-md border border-[var(--border-color)] bg-[var(--bg-page)] px-3 text-xs"
              />
              <select
                value={regTier}
                onChange={(e) => setRegTier(e.target.value as "low" | "medium" | "high")}
                className="h-9 rounded-md border border-[var(--border-color)] bg-[var(--bg-card)] px-3 text-xs"
              >
                <option value="low">Low tier</option>
                <option value="medium">Medium tier</option>
                <option value="high">High tier</option>
              </select>
              <input
                type="number"
                placeholder="Expected latency (ms)"
                value={regLatency}
                onChange={(e) => setRegLatency(e.target.value)}
                className="h-9 rounded-md border border-[var(--border-color)] bg-[var(--bg-page)] px-3 text-xs"
              />
              <Button type="submit" size="sm" disabled={registerMutation.isPending}>
                {registerMutation.isPending ? "Saving..." : "Save Model"}
              </Button>
            </form>
          </CardContent>
        </Card>
      )}

      {/* Filters */}
      <div className="flex flex-wrap items-center gap-3">
        <select
          value={providerFilter}
          onChange={(e) => setProviderFilter(e.target.value)}
          aria-label="Filter by provider"
          className="h-8 rounded-md border border-[var(--border-color)] bg-[var(--bg-card)] px-2.5 text-xs"
        >
          <option value="all">All providers</option>
          {allProviders.map((prov) => (
            <option key={prov} value={prov}>
              {prov}
            </option>
          ))}
        </select>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          aria-label="Filter by status"
          className="h-8 rounded-md border border-[var(--border-color)] bg-[var(--bg-card)] px-2.5 text-xs"
        >
          <option value="all">All states</option>
          <option value="enabled">Enabled</option>
          <option value="disabled">Disabled</option>
        </select>
      </div>

      {modelsQuery.isError && (
        <ErrorState message={(modelsQuery.error as Error).message} onRetry={() => modelsQuery.refetch()} />
      )}

      <Card>
        <CardContent className="p-0">
          {modelsQuery.isLoading ? (
            <div className="space-y-3 p-5">
              <Skeleton className="h-10 w-full" />
              <Skeleton className="h-10 w-full" />
            </div>
          ) : models.length === 0 ? (
            <div className="p-5">
              <EmptyState title="No matching models" description="Adjust filters or register a model." />
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-[var(--border-color)] text-[var(--text-muted)]">
                    <th className="px-5 py-3 font-medium">Model</th>
                    <th className="px-4 py-3 font-medium">Provider</th>
                    <th className="px-4 py-3 font-medium">Availability</th>
                    <th className="px-4 py-3 font-medium">Quality</th>
                    <th className="px-4 py-3 font-medium">Pricing / 1M (In / Out)</th>
                    <th className="px-4 py-3 font-medium">Expected Latency</th>
                    <th className="px-4 py-3 font-medium">Enabled</th>
                    <th className="px-5 py-3 font-medium text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border-color)]">
                  {models.map((m) => {
                    const available = providerAvailMap.get(m.provider) ?? true;
                    return (
                      <tr
                        key={m.model_identifier}
                        className="hover:bg-[var(--bg-subtle)]/50"
                      >
                        <td className="px-5 py-3">
                          <button
                            type="button"
                            onClick={() => openModelDetail(m)}
                            className="font-mono font-medium text-[#0070F3] hover:underline"
                          >
                            {m.model_identifier}
                          </button>
                          <div className="mt-0.5 flex items-center gap-1.5">
                            <Badge variant={m.provider === "mock" || m.provider === "ollama" ? "neutral" : "blue"}>
                              {m.provider === "mock" || m.provider === "ollama" ? "Local" : "Cloud"}
                            </Badge>
                            {m.pricing_known === false && <Badge variant="warning">Pricing Unknown</Badge>}
                          </div>
                        </td>
                        <td className="px-4 py-3 font-mono">{m.provider}</td>
                        <td className="px-4 py-3">
                          <Badge variant={available ? "success" : "warning"}>
                            {available ? "Available" : "Unavailable"}
                          </Badge>
                        </td>
                        <td className="px-4 py-3 capitalize">{m.quality_tier}</td>
                        <td className="px-4 py-3 font-mono">
                          {m.pricing_known === false ? (
                            <span className="text-amber-600">Unknown</span>
                          ) : (
                            <>
                              {formatCurrency(m.input_price_per_million)} /{" "}
                              {formatCurrency(m.output_price_per_million)}
                            </>
                          )}
                        </td>
                        <td className="px-4 py-3 font-mono">{formatLatency(m.expected_latency_ms)}</td>
                        <td className="px-4 py-3">
                          <Switch
                            checked={m.enabled}
                            disabled={toggleMutation.isPending}
                            label={`Toggle ${m.model_identifier}`}
                            onCheckedChange={(checked) =>
                              toggleMutation.mutate({ id: m.model_identifier, enabled: checked })
                            }
                          />
                        </td>
                        <td className="px-5 py-3 text-right">
                          <Button
                            variant="secondary"
                            size="sm"
                            disabled={benchmarkMutation.isPending}
                            onClick={() => benchmarkMutation.mutate(m.model_identifier)}
                          >
                            <Play className="h-3 w-3" />
                            {benchmarkMutation.isPending ? "Running..." : "Benchmark"}
                          </Button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Expandable Model Detail View */}
      {selectedModel && (
        <Card>
          <CardHeader className="flex flex-row items-center justify-between">
            <div>
              <CardTitle className="font-mono">{selectedModel.model_identifier}</CardTitle>
              <CardDescription>
                Profile source: {selectedModel.profile_source} | Last evaluated:{" "}
                {formatTimestamp(selectedModel.last_evaluated_at)}
              </CardDescription>
            </div>
            <Button variant="ghost" size="sm" onClick={() => setSelectedModel(null)}>
              Close
            </Button>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="flex flex-wrap gap-2">
              <span className="text-xs text-[var(--text-secondary)]">Capabilities:</span>
              {selectedModel.capabilities.map((cap) => (
                <Badge key={cap}>{cap}</Badge>
              ))}
              <span className="ml-4 text-xs text-[var(--text-secondary)]">
                Context Window:{" "}
                <span className="font-mono">{selectedModel.max_context_tokens.toLocaleString()}</span>
              </span>
              <span className="ml-4 text-xs text-[var(--text-secondary)]">
                Pricing Source: <span className="font-mono">{selectedModel.pricing_source || "manual"}</span>
              </span>
            </div>

            <form
              className="grid grid-cols-2 gap-3 rounded-md border border-[var(--border-color)] bg-[var(--bg-page)] p-3 sm:grid-cols-5"
              onSubmit={(e) => {
                e.preventDefault();
                updateModelMutation.mutate({
                  id: selectedModel.model_identifier,
                  payload: {
                    quality_tier: editTier,
                    input_price_per_million: Number(editInPrice) || 0,
                    output_price_per_million: Number(editOutPrice) || 0,
                    pricing_known: true,
                    pricing_source: "manual",
                    expected_latency_ms: Number(editLatency) || 0,
                  },
                });
              }}
            >
              <div>
                <label className="mb-1 block text-[11px] text-[var(--text-muted)]">Input / 1M ($)</label>
                <input
                  type="number"
                  step="0.000001"
                  min="0"
                  value={editInPrice}
                  onChange={(e) => setEditInPrice(e.target.value)}
                  className="h-8 w-full rounded border border-[var(--border-color)] bg-[var(--bg-card)] px-2 font-mono text-xs"
                />
              </div>
              <div>
                <label className="mb-1 block text-[11px] text-[var(--text-muted)]">Output / 1M ($)</label>
                <input
                  type="number"
                  step="0.000001"
                  min="0"
                  value={editOutPrice}
                  onChange={(e) => setEditOutPrice(e.target.value)}
                  className="h-8 w-full rounded border border-[var(--border-color)] bg-[var(--bg-card)] px-2 font-mono text-xs"
                />
              </div>
              <div>
                <label className="mb-1 block text-[11px] text-[var(--text-muted)]">Latency (ms)</label>
                <input
                  type="number"
                  min="0"
                  value={editLatency}
                  onChange={(e) => setEditLatency(e.target.value)}
                  className="h-8 w-full rounded border border-[var(--border-color)] bg-[var(--bg-card)] px-2 font-mono text-xs"
                />
              </div>
              <div>
                <label className="mb-1 block text-[11px] text-[var(--text-muted)]">Quality Tier</label>
                <select
                  value={editTier}
                  onChange={(e) => setEditTier(e.target.value as "low" | "medium" | "high")}
                  className="h-8 w-full rounded border border-[var(--border-color)] bg-[var(--bg-card)] px-2 text-xs"
                >
                  <option value="low">low</option>
                  <option value="medium">medium</option>
                  <option value="high">high</option>
                </select>
              </div>
              <div className="flex items-end">
                <Button type="submit" size="sm" disabled={updateModelMutation.isPending}>
                  Save Metadata
                </Button>
              </div>
            </form>

            <div>
              <h4 className="mb-2 text-xs font-medium text-[var(--text-secondary)]">
                Task-Specific Quality Scores
              </h4>
              {Object.keys(selectedModel.task_scores || {}).length === 0 ? (
                <p className="text-xs text-[var(--text-muted)]">No task scores recorded yet.</p>
              ) : (
                <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-7">
                  {Object.entries(selectedModel.task_scores).map(([task, score]) => (
                    <div
                      key={task}
                      className="rounded-md border border-[var(--border-color)] bg-[var(--bg-page)] p-2.5"
                    >
                      <p className="text-[11px] capitalize text-[var(--text-muted)]">{task}</p>
                      <p className="mt-0.5 font-mono text-sm font-medium">
                        {(score * 100).toFixed(0)}%
                      </p>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {benchmarksQuery.data && benchmarksQuery.data.length > 0 && (
              <div>
                <h4 className="mb-2 text-xs font-medium text-[var(--text-secondary)]">
                  Recent Benchmark History
                </h4>
                <div className="overflow-x-auto">
                  <table className="w-full text-left font-mono text-xs">
                    <thead>
                      <tr className="border-b border-[var(--border-color)] text-[var(--text-muted)]">
                        <th className="pb-1.5">Task</th>
                        <th className="pb-1.5">Score</th>
                        <th className="pb-1.5">Samples</th>
                        <th className="pb-1.5">Avg Latency</th>
                        <th className="pb-1.5">Evaluated</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[var(--border-color)]">
                      {benchmarksQuery.data.slice(0, 7).map((b, i) => (
                        <tr key={`${b.task_category}-${i}`}>
                          <td className="py-1.5">{b.task_category}</td>
                          <td className="py-1.5">{(b.score * 100).toFixed(1)}%</td>
                          <td className="py-1.5">{b.sample_count}</td>
                          <td className="py-1.5">{formatLatency(b.avg_latency_ms)}</td>
                          <td className="py-1.5">{formatTimestamp(b.evaluated_at)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  );
}
