import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw, Trash2 } from "lucide-react";
import { API_BASE_URL, routerApi } from "@/services/api";
import type { ModelItem, RoutingPolicy } from "@/types/api";
import { useTheme } from "@/hooks/useTheme";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/Card";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { ErrorState, Skeleton } from "@/components/ui/States";
import { Switch } from "@/components/ui/Switch";
import { useToast } from "@/components/ui/Toast";
import { ProviderManagementSection } from "@/components/ProviderManagementSection";

export function SettingsPage() {
  const { toast } = useToast();
  const { theme, toggleTheme } = useTheme();
  const queryClient = useQueryClient();

  const [pendingDisable, setPendingDisable] = useState<ModelItem | null>(null);

  const healthQuery = useQuery({ queryKey: ["health"], queryFn: routerApi.health, retry: 1 });
  const settingsQuery = useQuery({ queryKey: ["settings"], queryFn: routerApi.getSettings });
  const modelsQuery = useQuery({ queryKey: ["models"], queryFn: routerApi.listModels });
  const providersQuery = useQuery({ queryKey: ["providers"], queryFn: routerApi.listProviders });

  const updateSettingsMutation = useMutation({
    mutationFn: routerApi.updateSettings,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["settings"] });
      toast("Settings updated", "success");
    },
    onError: (err: Error) => toast(err.message, "error"),
  });

  const toggleModelMutation = useMutation({
    mutationFn: ({ id, enabled }: { id: string; enabled: boolean }) =>
      routerApi.setModelEnabled(id, enabled),
    onSuccess: (updated) => {
      queryClient.invalidateQueries({ queryKey: ["models"] });
      toast(
        `${updated.model_identifier} ${updated.enabled ? "enabled" : "disabled"} in backend`,
        "success"
      );
    },
    onError: (err: Error) => toast(err.message, "error"),
  });

  const cleanupMutation = useMutation({
    mutationFn: routerApi.cleanupCache,
    onSuccess: (res) => toast(`Deleted ${res.deleted_entries} expired cache entries`, "success"),
    onError: (err: Error) => toast(err.message, "error"),
  });

  const settings = settingsQuery.data;
  const providerAvailMap = new Map(
    (providersQuery.data?.providers || []).map((p) => [p.name, p.available])
  );

  const handleModelToggle = (model: ModelItem, nextEnabled: boolean) => {
    if (!nextEnabled && settings?.default_model === model.model_identifier) {
      setPendingDisable(model);
      return;
    }
    toggleModelMutation.mutate({ id: model.model_identifier, enabled: nextEnabled });
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">Settings</h1>
        <p className="mt-1 text-sm text-[var(--text-secondary)]">
          Manage model availability, routing defaults, caching, and application preferences.
        </p>
      </div>

      {settingsQuery.isError && (
        <ErrorState
          message={(settingsQuery.error as Error).message}
          onRetry={() => settingsQuery.refetch()}
        />
      )}

      {/* Application & Connection */}
      <Card>
        <CardHeader>
          <CardTitle>Application & Backend Connection</CardTitle>
          <CardDescription>API endpoint and interface theme</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <p className="text-xs text-[var(--text-muted)]">Backend URL</p>
              <p className="font-mono text-sm">{API_BASE_URL}</p>
            </div>
            <div className="flex items-center gap-2">
              <Badge variant={healthQuery.isSuccess ? "success" : "error"}>
                {healthQuery.isSuccess ? "Connected" : "Offline"}
              </Badge>
              <Button variant="secondary" size="sm" onClick={() => healthQuery.refetch()}>
                <RefreshCw className="h-3.5 w-3.5" />
                Test
              </Button>
            </div>
          </div>

          <div className="flex items-center justify-between border-t border-[var(--border-color)] pt-4">
            <div>
              <p className="text-sm font-medium">Dark Theme</p>
              <p className="text-xs text-[var(--text-secondary)]">
                Switch between light (default) and dark mode.
              </p>
            </div>
            <Switch checked={theme === "dark"} onCheckedChange={toggleTheme} label="Toggle theme" />
          </div>
        </CardContent>
      </Card>

      {/* Cloud Providers & API Keys */}
      <ProviderManagementSection />

      {/* Routing Preferences */}
      <Card>
        <CardHeader>
          <CardTitle>Routing Preferences</CardTitle>
          <CardDescription>Runtime defaults applied when not specified in a request</CardDescription>
        </CardHeader>
        <CardContent>
          {settingsQuery.isLoading || !settings ? (
            <Skeleton className="h-20 w-full" />
          ) : (
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div>
                <label className="mb-1.5 block text-xs font-medium text-[var(--text-secondary)]">
                  Default Routing Policy
                </label>
                <select
                  value={settings.default_routing_policy}
                  onChange={(e) =>
                    updateSettingsMutation.mutate({
                      default_routing_policy: e.target.value as RoutingPolicy,
                    })
                  }
                  className="h-9 w-full rounded-md border border-[var(--border-color)] bg-[var(--bg-card)] px-3 text-sm"
                >
                  <option value="balanced">Balanced</option>
                  <option value="cost_first">Cost First</option>
                  <option value="quality_first">Quality First</option>
                  <option value="adaptive">Adaptive (UCB)</option>
                </select>
              </div>
              <div>
                <label className="mb-1.5 block text-xs font-medium text-[var(--text-secondary)]">
                  Default Model
                </label>
                <select
                  value={settings.default_model}
                  onChange={(e) =>
                    updateSettingsMutation.mutate({ default_model: e.target.value })
                  }
                  className="h-9 w-full rounded-md border border-[var(--border-color)] bg-[var(--bg-card)] px-3 text-sm"
                >
                  {(modelsQuery.data || []).map((m) => (
                    <option key={m.model_identifier} value={m.model_identifier}>
                      {m.model_identifier}
                    </option>
                  ))}
                </select>
              </div>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Cache Settings */}
      <Card>
        <CardHeader className="flex flex-row items-center justify-between">
          <div>
            <CardTitle>Cache Settings</CardTitle>
            <CardDescription>Exact-match and semantic caching configuration</CardDescription>
          </div>
          <Button
            variant="secondary"
            size="sm"
            disabled={cleanupMutation.isPending}
            onClick={() => cleanupMutation.mutate()}
          >
            <Trash2 className="h-3.5 w-3.5" />
            Clean Expired
          </Button>
        </CardHeader>
        <CardContent className="space-y-4">
          {settings ? (
            <>
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-sm font-medium">Exact-Match Caching</p>
                  <p className="text-xs text-[var(--text-secondary)]">
                    TTL: {settings.cache_ttl_seconds}s (SHA-256 prompt + parameter match)
                  </p>
                </div>
                <Switch
                  checked={settings.cache_enabled}
                  onCheckedChange={(checked) =>
                    updateSettingsMutation.mutate({ cache_enabled: checked })
                  }
                  label="Toggle exact cache"
                />
              </div>
              <div className="flex items-center justify-between border-t border-[var(--border-color)] pt-4">
                <div>
                  <p className="text-sm font-medium">Semantic Caching (pgvector + Ollama)</p>
                  <p className="text-xs text-[var(--text-secondary)]">
                    Model: <span className="font-mono">{settings.ollama_embedding_model}</span> |
                    Threshold:{" "}
                    <span className="font-mono">{settings.semantic_cache_similarity_threshold}</span>
                  </p>
                </div>
                <Switch
                  checked={settings.semantic_cache_enabled}
                  onCheckedChange={(checked) =>
                    updateSettingsMutation.mutate({ semantic_cache_enabled: checked })
                  }
                  label="Toggle semantic cache"
                />
              </div>
            </>
          ) : (
            <Skeleton className="h-16 w-full" />
          )}
        </CardContent>
      </Card>

      {/* Persistent Model Management */}
      <Card>
        <CardHeader className="flex flex-row items-center justify-between">
          <div>
            <CardTitle>Model Availability & Enablement</CardTitle>
            <CardDescription>Changes persist directly to PostgreSQL</CardDescription>
          </div>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => {
              modelsQuery.refetch();
              providersQuery.refetch();
            }}
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh Availability
          </Button>
        </CardHeader>
        <CardContent className="divide-y divide-[var(--border-color)]">
          {(modelsQuery.data || []).map((m) => {
            const available = providerAvailMap.get(m.provider) ?? true;
            return (
              <div
                key={m.model_identifier}
                className="flex items-center justify-between py-3 first:pt-0 last:pb-0"
              >
                <div className="flex items-center gap-3">
                  <div>
                    <p className="font-mono text-sm font-medium">{m.model_identifier}</p>
                    <p className="text-xs text-[var(--text-secondary)]">
                      Provider: {m.provider} | Tier: {m.quality_tier}
                    </p>
                  </div>
                  {!available && <Badge variant="warning">Provider Unavailable</Badge>}
                  {settings?.default_model === m.model_identifier && (
                    <Badge variant="blue">Default</Badge>
                  )}
                </div>
                <Switch
                  checked={m.enabled}
                  disabled={toggleModelMutation.isPending}
                  onCheckedChange={(checked) => handleModelToggle(m, checked)}
                  label={`Enable ${m.model_identifier}`}
                />
              </div>
            );
          })}
        </CardContent>
      </Card>

      <ConfirmDialog
        open={Boolean(pendingDisable)}
        title="Disable default model?"
        description={`"${pendingDisable?.model_identifier}" is currently configured as the default model. Disabling it may cause requests relying on the default model to fail or fall back.`}
        confirmLabel="Disable Model"
        danger
        onCancel={() => setPendingDisable(null)}
        onConfirm={() => {
          if (pendingDisable) {
            toggleModelMutation.mutate({ id: pendingDisable.model_identifier, enabled: false });
          }
          setPendingDisable(null);
        }}
      />
    </div>
  );
}
