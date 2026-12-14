from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: Literal["development", "test", "production"] = "development"
    database_url: str = "postgresql+psycopg://wolf:wolf@localhost:5432/wolfcapital"
    mongodb_uri: str = "mongodb://127.0.0.1:27017/?replicaSet=rs0&directConnection=true"
    mongodb_database: str = "wolfcapital"
    redis_url: str = "redis://127.0.0.1:6379/0"
    parquet_directory: Path = Path("data/parquet")
    owner_password_hash: SecretStr = SecretStr("")
    sec_user_agent: str = ""
    ai_provider: Literal["disabled", "openai", "claude", "gemini"] = "disabled"
    openai_api_key: SecretStr | None = None
    anthropic_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    openai_model: str = ""
    claude_model: str = ""
    gemini_model: str = ""
    ai_max_calls_per_report: int = Field(default=5, ge=1, le=5)
    ai_max_output_tokens: int = Field(default=1800, ge=128, le=4000)
    ai_max_reports_per_day: int = Field(default=5, ge=0, le=50)
    schedule_daily: str = "0 18 * * mon-fri"
    # Staggered after the daily price refresh so each stage reads the previous one's output.
    schedule_screening: str = "40 18 * * mon-fri"
    schedule_radar: str = "20 19 * * mon-fri"
    schedule_weekly: str = "0 10 * * sun"
    schedule_monthly: str = "0 10 1 * *"
    scheduler_timezone: str = "Europe/London"
    news_feed_urls: list[str] = Field(default_factory=list)
    api_requests_per_minute: int = Field(default=240, ge=10, le=10000)
    require_redis: bool = False
    # "inline" runs persisted jobs in the API process after the response (single-process
    # development and tests). "dramatiq" dispatches to dedicated workers through Redis.
    job_backend: Literal["dramatiq", "inline"] = "dramatiq"
    fx_provider_url: str = "https://api.frankfurter.dev/v1"
    api_token: SecretStr = SecretStr("")
    market_data_mode: Literal["live", "fixture"] = "live"
    coingecko_api_key: SecretStr | None = None
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])
    cache_ttl_seconds: int = Field(default=900, ge=1, le=86400)

    @model_validator(mode="after")
    def safe_environment(self) -> "Settings":
        if self.environment == "production":
            if self.market_data_mode != "live":
                raise ValueError("Fixture mode is disabled in production")
            if (
                not self.mongodb_uri.startswith("mongodb+srv://")
                and "tls=true" not in self.mongodb_uri
            ):
                raise ValueError("Production MongoDB requires TLS or an Atlas SRV URI")
            if not self.owner_password_hash.get_secret_value():
                raise ValueError("Production requires an owner password hash")
            if "*" in self.cors_origins:
                raise ValueError("Production requires explicit CORS origins")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
