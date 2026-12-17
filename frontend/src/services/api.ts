import type {
  AnalyticsOverview,
  BenchmarkResultItem,
  BudgetResponse,
  BudgetUsageResponse,
  ChatRequestPayload,
  ChatResponse,
  CloudModelDiscovery,
  DailyUsageItem,
  ModelAnalyticsItem,
  ModelBenchmarkResponse,
  ModelItem,
  ModelRegisterPayload,
  OllamaDiscoveredModel,
  PerformanceStatItem,
  ProviderConfig,
  ProviderConnectionTest,
  ProviderPreset,
  ProviderStatusItem,
  RecentRequestsResponse,
  RequestDetailResponse,
  RoutingPolicy,
  RuntimeSettings,
} from "@/types/api";

export const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL?.replace(/\/$/, "") || "http://localhost:8000";

export class ApiError extends Error {
  status?: number;
  code?: string;

  constructor(message: string, status?: number, code?: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const url = `${API_BASE_URL}${path}`;
  let response: Response;
  try {
    response = await fetch(url, {
      ...init,
      headers: {
        "Content-Type": "application/json",
        ...(init?.headers || {}),
      },
    });
  } catch {
    throw new ApiError(
      `Cannot connect to backend at ${API_BASE_URL}. Ensure FastAPI is running.`
    );
  }

  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    body = null;
  }

  if (!response.ok) {
    const errObj =
      body && typeof body === "object" && "error" in body
        ? (body as { error?: { message?: string; code?: string } }).error
        : undefined;
    throw new ApiError(
      errObj?.message || `Backend returned HTTP ${response.status}`,
      response.status,
      errObj?.code
    );
  }

  return body as T;
}

export const routerApi = {
  health: () => request<{ status: string }>("/health"),
  ready: () => request<{ status: string }>("/ready"),
  chat: (payload: ChatRequestPayload) =>
    request<ChatResponse>("/chat", { method: "POST", body: JSON.stringify(payload) }),
  listModels: () => request<ModelItem[]>("/models"),
  registerModel: (payload: ModelRegisterPayload) =>
    request<ModelItem>("/models", { method: "POST", body: JSON.stringify(payload) }),
  setModelEnabled: (modelId: string, enabled: boolean) =>
    request<ModelItem>(`/models/${encodeURIComponent(modelId)}`, {
      method: "PATCH",
      body: JSON.stringify({ enabled }),
    }),
  updateModel: (
    modelId: string,
    payload: Partial<{
      enabled: boolean;
      quality_tier: "low" | "medium" | "high";
      input_price_per_million: number;
      output_price_per_million: number;
      pricing_known: boolean;
      pricing_source: "seed" | "manual" | "provider" | "unknown";
      expected_latency_ms: number;
      max_context_tokens: number;
    }>
  ) =>
    request<ModelItem>(`/models/${encodeURIComponent(modelId)}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  benchmarkModel: (
    modelId: string,
    payload: { update_quality_tier?: boolean; max_tokens?: number } = {}
  ) =>
    request<ModelBenchmarkResponse>(`/models/${encodeURIComponent(modelId)}/benchmark`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listModelBenchmarks: (modelId: string) =>
    request<BenchmarkResultItem[]>(`/models/${encodeURIComponent(modelId)}/benchmarks`),
  listProviders: () => request<{ providers: ProviderStatusItem[] }>("/providers"),
  listProviderPresets: () => request<ProviderPreset[]>("/providers/presets"),
  listProviderConfigs: () => request<ProviderConfig[]>("/providers/configs"),
  createProviderConfig: (payload: {
    provider_type: string;
    provider_id?: string;
    display_name?: string;
    base_url?: string;
    api_key?: string;
    enabled?: boolean;
  }) =>
    request<ProviderConfig>("/providers/configs", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateProviderConfig: (
    providerId: string,
    payload: {
      display_name?: string;
      base_url?: string;
      api_key?: string;
      enabled?: boolean;
    }
  ) =>
    request<ProviderConfig>(`/providers/configs/${encodeURIComponent(providerId)}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteProviderConfig: (providerId: string) =>
    request<void>(`/providers/configs/${encodeURIComponent(providerId)}`, {
      method: "DELETE",
    }),
  testProviderConnection: (providerId: string) =>
    request<ProviderConnectionTest>(
      `/providers/configs/${encodeURIComponent(providerId)}/test`,
      { method: "POST" }
    ),
  discoverCloudModels: (providerId: string) =>
    request<CloudModelDiscovery>(
      `/providers/configs/${encodeURIComponent(providerId)}/models`
    ),
  discoverOllamaModels: () =>
    request<{ available: boolean; models: OllamaDiscoveredModel[] }>("/providers/ollama/models"),
  cleanupCache: () => request<{ deleted_entries: number }>("/cache/cleanup", { method: "POST" }),
  getBudget: () => request<BudgetResponse>("/budgets"),
  getBudgetUsage: () => request<BudgetUsageResponse>("/budgets/usage"),
  upsertBudget: (payload: { limit: number; period: "daily" | "monthly"; enabled: boolean }) =>
    request<BudgetResponse>("/budgets", { method: "PUT", body: JSON.stringify(payload) }),
  analyticsOverview: () => request<AnalyticsOverview>("/analytics/overview"),
  analyticsModels: () => request<ModelAnalyticsItem[]>("/analytics/models"),
  analyticsUsage: () => request<DailyUsageItem[]>("/analytics/usage"),
  analyticsRecentRequests: (limit = 20, offset = 0) =>
    request<RecentRequestsResponse>(`/analytics/recent-requests?limit=${limit}&offset=${offset}`),
  analyticsPerformance: () => request<PerformanceStatItem[]>("/analytics/performance"),
  getRequestDetail: (requestId: string) =>
    request<RequestDetailResponse>(`/requests/${encodeURIComponent(requestId)}`),
  submitFeedback: (payload: {
    request_id: string;
    rating: number;
    thumbs_up?: boolean;
    comment?: string;
  }) => request("/feedback", { method: "POST", body: JSON.stringify(payload) }),
  getSettings: () => request<RuntimeSettings>("/settings"),
  updateSettings: (
    payload: Partial<{
      default_routing_policy: RoutingPolicy;
      default_model: string;
      cache_enabled: boolean;
      semantic_cache_enabled: boolean;
      semantic_cache_similarity_threshold: number;
      task_classification_enabled: boolean;
    }>
  ) => request<RuntimeSettings>("/settings", { method: "PATCH", body: JSON.stringify(payload) }),
};
