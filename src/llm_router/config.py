from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Cost-Aware Model Router"
    app_env: str = "development"
    database_url: str = "postgresql+psycopg://router_user:change_me@localhost:5434/cost_router"
    log_level: str = "INFO"
    default_provider: str = "mock"
    default_model: str = "mock-small"
    default_routing_policy: str = "balanced"
    request_timeout_ms: int = Field(default=5000, gt=0)
    ollama_base_url: str = "http://localhost:11434"
    ollama_timeout_ms: int = Field(default=30000, gt=0)
    ollama_keep_alive: str = "5m"
    ollama_max_concurrent_requests: int = Field(default=2, ge=1)
    benchmark_max_tokens: int = Field(default=64, gt=0)
    mock_latency_ms: int = Field(default=0, ge=0)
    default_output_tokens: int = Field(default=32, gt=0)
    balanced_cost_weight: float = Field(default=0.65, ge=0)
    balanced_latency_weight: float = Field(default=0.35, ge=0)
    cache_enabled: bool = True
    cache_ttl_seconds: int = Field(default=3600, gt=0)
    semantic_cache_enabled: bool = False
    semantic_cache_similarity_threshold: float = Field(default=0.95, ge=0.0, le=1.0)
    semantic_cache_ttl_seconds: int = Field(default=3600, gt=0)
    ollama_embedding_model: str = "nomic-embed-text"
    ollama_embedding_timeout_ms: int = Field(default=10000, gt=0)
    semantic_cache_embedding_dimensions: int = Field(default=768, gt=0)
    task_classification_enabled: bool = True
    adaptive_ucb_exploration_weight: float = Field(default=0.35, ge=0.0)
    adaptive_quality_weight: float = Field(default=0.45, ge=0.0)
    adaptive_cost_weight: float = Field(default=0.25, ge=0.0)
    adaptive_latency_weight: float = Field(default=0.15, ge=0.0)
    adaptive_reliability_weight: float = Field(default=0.15, ge=0.0)
    adaptive_ema_alpha: float = Field(default=0.25, gt=0.0, le=1.0)
    adaptive_min_samples: int = Field(default=3, ge=1)
    adaptive_feedback_weight: float = Field(default=0.20, ge=0.0, le=0.5)
    model_cache_ttl_seconds: int = Field(default=30, ge=0)
    provider_encryption_key: str | None = None
    cloud_provider_timeout_ms: int = Field(default=30000, gt=0)
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()
