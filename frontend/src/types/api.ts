export type RoutingPolicy = "cost_first" | "balanced" | "quality_first" | "adaptive";
export type QualityRequirement = "basic" | "standard" | "high";

export interface TaskClassification {
  task: string;
  complexity: string;
  reasoning_required: boolean;
  capabilities_required: string[];
  minimum_quality: string;
  confidence: number;
  fallback_used: boolean;
}

export interface AdaptiveScoreInfo {
  model_identifier: string;
  base_score: number;
  exploration_bonus: number;
  ucb_score: number;
  task_quality: number;
  sample_count: number;
}

export interface ChatRequestPayload {
  prompt: string;
  model?: string;
  policy?: RoutingPolicy;
  quality_requirement?: QualityRequirement;
  max_cost?: number;
  max_latency_ms?: number;
  required_capabilities?: string[];
  temperature?: number;
  max_tokens?: number;
}

export interface ChatResponse {
  request_id: string;
  response: string;
  routing: {
    policy: RoutingPolicy;
    requested_model: string;
    selected_model: string;
    provider: string;
    reason: string;
    fallback_used: boolean;
    expected_latency_ms: number | null;
    candidates: string[];
    excluded: Record<string, string>;
    task_classification?: TaskClassification | null;
    exploration_used?: boolean;
    adaptive_scores?: AdaptiveScoreInfo[];
  };
  usage: {
    input_tokens: number;
    output_tokens: number;
    total_tokens: number;
  };
  estimated_cost: string;
  actual_cost: string | null;
  recorded_cost: string | null;
  avoided_cost: string | null;
  usage_source: string;
  latency_ms: number;
  cache_hit: boolean;
  cache_type: "exact" | "semantic" | null;
  similarity_score: number | null;
  finish_reason: string;
  status: string;
}

export interface ModelItem {
  model_identifier: string;
  provider: string;
  model_name: string;
  display_name?: string;
  quality_tier: "low" | "medium" | "high";
  input_price_per_million: string;
  output_price_per_million: string;
  pricing_known?: boolean;
  pricing_source?: string;
  expected_latency_ms: number;
  max_context_tokens: number;
  capabilities: string[];
  task_scores: Record<string, number>;
  profile_source: string;
  last_evaluated_at: string | null;
  enabled: boolean;
}

export interface ModelRegisterPayload {
  model_identifier: string;
  provider_name: string;
  model_name: string;
  display_name?: string;
  quality_tier: "low" | "medium" | "high";
  input_price_per_million: number;
  output_price_per_million: number;
  pricing_known?: boolean;
  pricing_source?: "seed" | "manual" | "provider" | "unknown";
  expected_latency_ms: number;
  max_context_tokens: number;
  capabilities: string[];
  enabled: boolean;
}

export interface ModelBenchmarkResponse {
  model_identifier: string;
  quality_tier: string;
  profile_source: string;
  task_scores: Record<string, number>;
  last_evaluated_at: string | null;
  completed_cases: number;
  failed_cases: number;
  errors: string[];
}

export interface BenchmarkResultItem {
  task_category: string;
  score: number;
  sample_count: number;
  avg_latency_ms: number;
  evaluated_at: string;
}

export interface ProviderStatusItem {
  name: string;
  available: boolean;
  models_available: number | null;
}

export interface OllamaDiscoveredModel {
  model_name: string;
  registered: boolean;
  enabled: boolean;
  model_identifiers: string[];
}

export interface AnalyticsOverview {
  total_requests: number;
  successful_requests: number;
  failed_requests: number;
  rejected_requests: number;
  cache_hits: number;
  exact_cache_hits: number;
  semantic_cache_hits: number;
  cache_hit_rate: number;
  total_tokens_processed: number;
  total_recorded_cost: string;
  estimated_cache_savings: string;
  average_latency_ms: number;
  fallback_count: number;
  exploration_count: number;
}

export interface ModelAnalyticsItem {
  model_name: string;
  request_count: number;
  token_usage: number;
  total_recorded_cost: string;
  average_latency_ms: number;
  failure_count: number;
}

export interface DailyUsageItem {
  date: string;
  request_count: number;
  token_usage: number;
  recorded_cost: string;
  cache_hits: number;
}

export interface RecentRequestItem {
  request_id: string;
  model: string;
  provider: string;
  routing_policy: string | null;
  routing_reason: string | null;
  status: string;
  estimated_cost: string | null;
  recorded_cost: string | null;
  avoided_cost: string | null;
  usage_source: string | null;
  input_tokens: number | null;
  output_tokens: number | null;
  total_tokens: number | null;
  latency_ms: number | null;
  cache_hit: boolean;
  cache_type: string | null;
  fallback_used: boolean;
  task_category: string | null;
  task_complexity: string | null;
  exploration_used: boolean;
  error_code: string | null;
  created_at: string;
}

export interface RecentRequestsResponse {
  items: RecentRequestItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface RequestAttemptItem {
  id: number;
  model: string;
  provider: string;
  status: string;
  latency_ms: number | null;
  error_code: string | null;
  created_at: string;
}

export interface RequestDetailResponse {
  request: RecentRequestItem;
  attempts: RequestAttemptItem[];
}

export interface PerformanceStatItem {
  model_identifier: string;
  task_category: string;
  total_requests: number;
  successful_requests: number;
  failed_requests: number;
  success_rate: number;
  avg_latency_ms: number;
  avg_cost: string;
  avg_reward: number;
  feedback_count: number;
  avg_feedback_score: number;
  last_updated_at: string;
}

export interface BudgetResponse {
  id: number;
  limit: string;
  period: "daily" | "monthly";
  period_start: string;
  period_end: string;
  enabled: boolean;
  current_spending: string;
  reserved_amount: string;
  remaining_budget: string;
  created_at: string;
  updated_at: string;
}

export interface BudgetUsageResponse {
  configured_budget: string;
  current_spending: string;
  reserved_amount: string;
  remaining_budget: string;
  percentage_consumed: number;
  period: "daily" | "monthly";
  period_start: string;
  period_end: string;
  enabled: boolean;
  requests_processed: number;
  rejected_requests: number;
}

export interface RuntimeSettings {
  default_routing_policy: RoutingPolicy;
  default_model: string;
  cache_enabled: boolean;
  cache_ttl_seconds: number;
  semantic_cache_enabled: boolean;
  semantic_cache_similarity_threshold: number;
  semantic_cache_ttl_seconds: number;
  ollama_embedding_model: string;
  task_classification_enabled: boolean;
  model_cache_ttl_seconds: number;
}

export interface ProviderPreset {
  provider_type: string;
  display_name: string;
  default_base_url: string | null;
  requires_api_key: boolean;
  supports_discovery: boolean;
  description: string;
}

export interface ProviderConfig {
  provider_id: string;
  provider_type: string;
  display_name: string;
  base_url: string | null;
  has_api_key: boolean;
  api_key_hint: string | null;
  enabled: boolean;
  connection_status: string;
  last_error: string | null;
  last_connected_at: string | null;
  registered_model_count: number;
  created_at: string;
  updated_at: string;
}

export interface ProviderConnectionTest {
  provider_id: string;
  status: string;
  message: string;
  http_status: number | null;
  latency_ms: number | null;
}

export interface DiscoveredCloudModel {
  model_name: string;
  display_name: string;
  context_window: number | null;
  input_price_per_million: string | null;
  output_price_per_million: string | null;
  pricing_known: boolean;
  capabilities: string[];
  registered: boolean;
  enabled: boolean;
  model_identifiers: string[];
}

export interface CloudModelDiscovery {
  provider_id: string;
  models: DiscoveredCloudModel[];
}
