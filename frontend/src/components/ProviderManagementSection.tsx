import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Cloud, KeyRound, Plus, RefreshCw, Search, Trash2, Wifi } from "lucide-react";
import { routerApi } from "@/services/api";
import type { DiscoveredCloudModel, ProviderConfig } from "@/types/api";
import { formatCurrency, formatTimestamp } from "@/lib/utils";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/Card";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { EmptyState, Skeleton } from "@/components/ui/States";
import { Switch } from "@/components/ui/Switch";
import { useToast } from "@/components/ui/Toast";

export function ProviderManagementSection() {
  const { toast } = useToast();
  const queryClient = useQueryClient();

  const [showAddModal, setShowAddModal] = useState(false);
  const [providerType, setProviderType] = useState("openai");
  const [customId, setCustomId] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [baseUrl, setBaseUrl] = useState("https://api.openai.com/v1");
  const [apiKey, setApiKey] = useState("");

  const [editingKeyFor, setEditingKeyFor] = useState<ProviderConfig | null>(null);
  const [newApiKey, setNewApiKey] = useState("");

  const [discoveringFor, setDiscoveringFor] = useState<string | null>(null);
  const [modelSearch, setModelSearch] = useState("");
  const [deletingProvider, setDeletingProvider] = useState<ProviderConfig | null>(null);

  const presetsQuery = useQuery({
    queryKey: ["providers", "presets"],
    queryFn: routerApi.listProviderPresets,
  });

  const configsQuery = useQuery({
    queryKey: ["providers", "configs"],
    queryFn: routerApi.listProviderConfigs,
  });

  const discoveryQuery = useQuery({
    queryKey: ["providers", "discover", discoveringFor],
    queryFn: () => routerApi.discoverCloudModels(discoveringFor!),
    enabled: Boolean(discoveringFor),
    retry: false,
  });

  const createMutation = useMutation({
    mutationFn: routerApi.createProviderConfig,
    onSuccess: (created) => {
      queryClient.invalidateQueries({ queryKey: ["providers"] });
      setShowAddModal(false);
      setApiKey("");
      setCustomId("");
      setDisplayName("");
      toast(`Added ${created.display_name}`, "success");
    },
    onError: (err: Error) => toast(err.message, "error"),
  });

  const updateMutation = useMutation({
    mutationFn: ({
      id,
      payload,
    }: {
      id: string;
      payload: Parameters<typeof routerApi.updateProviderConfig>[1];
    }) => routerApi.updateProviderConfig(id, payload),
    onSuccess: (updated) => {
      queryClient.invalidateQueries({ queryKey: ["providers"] });
      queryClient.invalidateQueries({ queryKey: ["models"] });
      setEditingKeyFor(null);
      setNewApiKey("");
      toast(`Updated ${updated.display_name}`, "success");
    },
    onError: (err: Error) => toast(err.message, "error"),
  });

  const testMutation = useMutation({
    mutationFn: routerApi.testProviderConnection,
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ["providers"] });
      toast(res.message, res.status === "connected" ? "success" : "error");
    },
    onError: (err: Error) => toast(err.message, "error"),
  });

  const deleteMutation = useMutation({
    mutationFn: routerApi.deleteProviderConfig,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["providers"] });
      queryClient.invalidateQueries({ queryKey: ["models"] });
      setDeletingProvider(null);
      toast("Provider removed", "success");
    },
    onError: (err: Error) => toast(err.message, "error"),
  });

  const registerModelMutation = useMutation({
    mutationFn: routerApi.registerModel,
    onSuccess: (saved) => {
      queryClient.invalidateQueries({ queryKey: ["models"] });
      queryClient.invalidateQueries({ queryKey: ["providers"] });
      toast(`Registered ${saved.model_identifier}`, "success");
    },
    onError: (err: Error) => toast(err.message, "error"),
  });

  const presets = presetsQuery.data || [];
  const selectedPreset = presets.find((p) => p.provider_type === providerType);

  const handlePresetChange = (nextType: string) => {
    setProviderType(nextType);
    const found = presets.find((p) => p.provider_type === nextType);
    setBaseUrl(found?.default_base_url || "");
    setDisplayName(found?.display_name || "");
    setCustomId(nextType === "custom" ? "custom-endpoint" : "");
  };

  const handleCreateSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (createMutation.isPending) return;
    createMutation.mutate({
      provider_type: providerType,
      provider_id: providerType === "custom" ? customId.trim() || undefined : undefined,
      display_name: displayName.trim() || selectedPreset?.display_name,
      base_url: baseUrl.trim() || undefined,
      api_key: apiKey.trim() || undefined,
      enabled: true,
    });
  };

  const handleRegisterDiscovered = (providerId: string, model: DiscoveredCloudModel) => {
    const cleanSuffix = model.model_name.replace(/[^a-zA-Z0-9._-]+/g, "-");
    registerModelMutation.mutate({
      model_identifier: `${providerId}/${cleanSuffix}`.slice(0, 128),
      provider_name: providerId,
      model_name: model.model_name,
      display_name: model.display_name,
      quality_tier: "medium",
      input_price_per_million: model.input_price_per_million
        ? Number(model.input_price_per_million)
        : 0,
      output_price_per_million: model.output_price_per_million
        ? Number(model.output_price_per_million)
        : 0,
      pricing_known: model.pricing_known,
      pricing_source: model.pricing_known ? "provider" : "unknown",
      expected_latency_ms: 800,
      max_context_tokens: model.context_window || 8192,
      capabilities: model.capabilities.length ? model.capabilities : ["chat"],
      enabled: true,
    });
  };

  const discoveredList = (discoveryQuery.data?.models || []).filter(
    (m) =>
      !modelSearch.trim() ||
      m.model_name.toLowerCase().includes(modelSearch.toLowerCase()) ||
      m.display_name.toLowerCase().includes(modelSearch.toLowerCase())
  );

  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between">
        <div>
          <CardTitle className="flex items-center gap-2">
            <Cloud className="h-4 w-4" />
            Cloud Providers & API Keys
          </CardTitle>
          <CardDescription>
            API keys are encrypted at rest with Fernet and never returned in responses or browser
            storage.
          </CardDescription>
        </div>
        <div className="flex items-center gap-2">
          <Button variant="secondary" size="sm" onClick={() => configsQuery.refetch()}>
            <RefreshCw className="h-3.5 w-3.5" />
          </Button>
          <Button size="sm" onClick={() => setShowAddModal(true)}>
            <Plus className="h-3.5 w-3.5" />
            Add Provider
          </Button>
        </div>
      </CardHeader>

      <CardContent className="space-y-3">
        {configsQuery.isLoading ? (
          <Skeleton className="h-20 w-full" />
        ) : !configsQuery.data || configsQuery.data.length === 0 ? (
          <EmptyState
            title="No cloud providers configured"
            description="Local Mock and Ollama providers remain active. Click 'Add Provider' to connect OpenAI, Anthropic, Gemini, Groq, or an OpenAI-compatible endpoint."
          />
        ) : (
          <div className="divide-y divide-[var(--border-color)]">
            {configsQuery.data.map((cfg) => (
              <div
                key={cfg.provider_id}
                className="flex flex-col justify-between gap-3 py-3.5 first:pt-0 last:pb-0 sm:flex-row sm:items-center"
              >
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-medium">{cfg.display_name}</span>
                    <span className="font-mono text-xs text-[var(--text-muted)]">
                      ({cfg.provider_id})
                    </span>
                    <Badge
                      variant={
                        cfg.connection_status === "connected"
                          ? "success"
                          : cfg.connection_status === "failed"
                            ? "error"
                            : "neutral"
                      }
                    >
                      {cfg.connection_status}
                    </Badge>
                    {cfg.has_api_key ? (
                      <Badge variant="blue">{cfg.api_key_hint || "Key saved"}</Badge>
                    ) : (
                      <Badge variant="neutral">Keyless</Badge>
                    )}
                    <Badge>{cfg.registered_model_count} models</Badge>
                  </div>
                  <p className="text-xs text-[var(--text-secondary)]">
                    {cfg.base_url || "Default endpoint"}
                    {cfg.last_connected_at && ` · Last verified ${formatTimestamp(cfg.last_connected_at)}`}
                  </p>
                  {cfg.last_error && (
                    <p className="text-xs text-red-600">{cfg.last_error}</p>
                  )}
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <Button
                    variant="secondary"
                    size="sm"
                    disabled={testMutation.isPending}
                    onClick={() => testMutation.mutate(cfg.provider_id)}
                  >
                    <Wifi className="h-3 w-3" />
                    Test
                  </Button>
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => {
                      setDiscoveringFor(cfg.provider_id);
                      setModelSearch("");
                    }}
                  >
                    <Search className="h-3 w-3" />
                    Discover Models
                  </Button>
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => {
                      setEditingKeyFor(cfg);
                      setNewApiKey("");
                    }}
                  >
                    <KeyRound className="h-3 w-3" />
                    Update Key
                  </Button>
                  <Switch
                    checked={cfg.enabled}
                    disabled={updateMutation.isPending}
                    onCheckedChange={(checked) =>
                      updateMutation.mutate({
                        id: cfg.provider_id,
                        payload: { enabled: checked },
                      })
                    }
                    label={`Enable ${cfg.provider_id}`}
                  />
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => setDeletingProvider(cfg)}
                    aria-label={`Remove ${cfg.provider_id}`}
                  >
                    <Trash2 className="h-3.5 w-3.5 text-red-600" />
                  </Button>
                </div>
              </div>
            ))}
          </div>
        )}
      </CardContent>

      {/* Add Provider Modal */}
      {showAddModal && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"
          role="dialog"
          aria-modal="true"
        >
          <div className="w-full max-w-lg rounded-lg border border-[var(--border-color)] bg-[var(--bg-card)] p-5 shadow-lg">
            <h3 className="text-base font-medium">Add Cloud Provider</h3>
            <p className="mt-1 text-xs text-[var(--text-secondary)]">
              Select a preset or configure a custom OpenAI-compatible endpoint.
            </p>
            <form onSubmit={handleCreateSubmit} className="mt-4 space-y-3.5">
              <div>
                <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
                  Provider
                </label>
                <select
                  value={providerType}
                  onChange={(e) => handlePresetChange(e.target.value)}
                  aria-label="Provider type"
                  className="h-9 w-full rounded-md border border-[var(--border-color)] bg-[var(--bg-card)] px-3 text-sm"
                >
                  {presets.map((p) => (
                    <option key={p.provider_type} value={p.provider_type}>
                      {p.display_name}
                    </option>
                  ))}
                </select>
              </div>

              {providerType === "custom" && (
                <div>
                  <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
                    Provider ID
                  </label>
                  <input
                    type="text"
                    value={customId}
                    onChange={(e) => setCustomId(e.target.value)}
                    placeholder="custom-vllm"
                    className="h-9 w-full rounded-md border border-[var(--border-color)] bg-[var(--bg-page)] px-3 font-mono text-xs"
                  />
                </div>
              )}

              <div>
                <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
                  Display Name
                </label>
                <input
                  type="text"
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                  placeholder={selectedPreset?.display_name || "Provider name"}
                  className="h-9 w-full rounded-md border border-[var(--border-color)] bg-[var(--bg-page)] px-3 text-sm"
                />
              </div>

              <div>
                <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
                  Base URL
                </label>
                <input
                  type="url"
                  value={baseUrl}
                  onChange={(e) => setBaseUrl(e.target.value)}
                  placeholder="https://api.example.com/v1"
                  className="h-9 w-full rounded-md border border-[var(--border-color)] bg-[var(--bg-page)] px-3 font-mono text-xs"
                />
              </div>

              <div>
                <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
                  API Key {selectedPreset?.requires_api_key ? "(Required)" : "(Optional)"}
                </label>
                <input
                  type="password"
                  value={apiKey}
                  onChange={(e) => setApiKey(e.target.value)}
                  placeholder="sk-..."
                  autoComplete="off"
                  className="h-9 w-full rounded-md border border-[var(--border-color)] bg-[var(--bg-page)] px-3 font-mono text-xs"
                />
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <Button type="button" variant="secondary" size="sm" onClick={() => setShowAddModal(false)}>
                  Cancel
                </Button>
                <Button type="submit" size="sm" disabled={createMutation.isPending}>
                  {createMutation.isPending ? "Saving..." : "Save Provider"}
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Update Key Modal */}
      {editingKeyFor && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"
          role="dialog"
          aria-modal="true"
        >
          <div className="w-full max-w-md rounded-lg border border-[var(--border-color)] bg-[var(--bg-card)] p-5 shadow-lg">
            <h3 className="text-base font-medium">Update API Key — {editingKeyFor.display_name}</h3>
            <p className="mt-1 text-xs text-[var(--text-secondary)]">
              Enter a new API key to replace the stored credential. Leave blank to cancel.
            </p>
            <form
              className="mt-4 space-y-4"
              onSubmit={(e) => {
                e.preventDefault();
                if (!newApiKey.trim()) {
                  toast("API key cannot be empty.", "error");
                  return;
                }
                updateMutation.mutate({
                  id: editingKeyFor.provider_id,
                  payload: { api_key: newApiKey.trim() },
                });
              }}
            >
              <input
                type="password"
                value={newApiKey}
                onChange={(e) => setNewApiKey(e.target.value)}
                placeholder="Enter new API key"
                autoComplete="off"
                className="h-9 w-full rounded-md border border-[var(--border-color)] bg-[var(--bg-page)] px-3 font-mono text-xs"
              />
              <div className="flex justify-end gap-2">
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  onClick={() => setEditingKeyFor(null)}
                >
                  Cancel
                </Button>
                <Button type="submit" size="sm" disabled={updateMutation.isPending}>
                  {updateMutation.isPending ? "Updating..." : "Save Key"}
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Discover Models Modal */}
      {discoveringFor && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"
          role="dialog"
          aria-modal="true"
        >
          <div className="flex max-h-[80vh] w-full max-w-2xl flex-col rounded-lg border border-[var(--border-color)] bg-[var(--bg-card)] shadow-lg">
            <div className="flex items-center justify-between border-b border-[var(--border-color)] px-5 py-4">
              <div>
                <h3 className="text-base font-medium">Discover Models — {discoveringFor}</h3>
                <p className="text-xs text-[var(--text-secondary)]">
                  Register discovered models into the router registry.
                </p>
              </div>
              <Button variant="ghost" size="sm" onClick={() => setDiscoveringFor(null)}>
                Close
              </Button>
            </div>
            <div className="border-b border-[var(--border-color)] px-5 py-2.5">
              <input
                type="text"
                value={modelSearch}
                onChange={(e) => setModelSearch(e.target.value)}
                placeholder="Search discovered models..."
                className="h-8 w-full rounded-md border border-[var(--border-color)] bg-[var(--bg-page)] px-3 text-xs"
              />
            </div>
            <div className="flex-1 overflow-y-auto p-5">
              {discoveryQuery.isLoading ? (
                <Skeleton className="h-32 w-full" />
              ) : discoveryQuery.isError ? (
                <p className="text-xs text-red-600">{(discoveryQuery.error as Error).message}</p>
              ) : discoveredList.length === 0 ? (
                <EmptyState title="No models found" description="Try adjusting your search." />
              ) : (
                <div className="divide-y divide-[var(--border-color)]">
                  {discoveredList.slice(0, 50).map((m) => (
                    <div
                      key={m.model_name}
                      className="flex items-center justify-between gap-3 py-2.5"
                    >
                      <div>
                        <p className="font-mono text-xs font-medium">{m.model_name}</p>
                        <p className="text-[11px] text-[var(--text-muted)]">
                          {m.context_window ? `${m.context_window.toLocaleString()} ctx · ` : ""}
                          {m.pricing_known
                            ? `${formatCurrency(m.input_price_per_million)} / ${formatCurrency(m.output_price_per_million)} per 1M`
                            : "Pricing unknown (set manually after registering)"}
                        </p>
                      </div>
                      {m.registered ? (
                        <Badge variant="success">
                          <CheckCircle2 className="mr-1 h-3 w-3" />
                          Registered
                        </Badge>
                      ) : (
                        <Button
                          size="sm"
                          variant="secondary"
                          disabled={registerModelMutation.isPending}
                          onClick={() => handleRegisterDiscovered(discoveringFor, m)}
                        >
                          Register
                        </Button>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      <ConfirmDialog
        open={Boolean(deletingProvider)}
        title="Remove provider?"
        description={`Remove "${deletingProvider?.display_name}" and its encrypted API key?`}
        confirmLabel="Remove Provider"
        danger
        onCancel={() => setDeletingProvider(null)}
        onConfirm={() => {
          if (deletingProvider) {
            deleteMutation.mutate(deletingProvider.provider_id);
          }
        }}
      />
    </Card>
  );
}
