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
    mock_latency_ms: int = Field(default=0, ge=0)
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()
