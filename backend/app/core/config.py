"""Application configuration loaded from environment variables."""

from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed runtime settings validated at application startup."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: str = Field(default="development")
    app_name: str = Field(default="OmniClinic AI — Clinic Manager Platform")
    api_prefix: str = Field(default="/api/v1")
    log_level: str = Field(default="INFO")
    demo_tenant_slug: str = Field(default="nile-dental")

    # Security & JWT
    jwt_secret: str = Field(default="omniclinic_dev_jwt_secret_change_in_prod_32chars")
    jwt_expire_minutes: int = Field(default=720, ge=15, le=43200)
    rate_limit_per_minute: int = Field(default=180, ge=10, le=5000)

    # n8n Automation
    n8n_base_url: str = Field(default="http://localhost")
    n8n_api_key: str = Field(default="")

    database_url: str = Field(
        default="postgresql+asyncpg://omnisupport:omnisupport_dev_only@localhost:5433/omnisupport"
    )
    redis_url: str = Field(default="redis://localhost:6380/0")

    llm_provider: str = Field(default="auto")
    gemini_api_key: str = Field(default="")
    gemini_fast_model: str = Field(default="gemini-3.5-flash-lite")
    gemini_reasoning_model: str = Field(default="gemini-3.5-flash")
    gemini_fallback_models: str = Field(
        default="gemini-3.5-flash,gemini-3.5-flash-lite,gemini-3.1-flash-lite"
    )
    gemini_embedding_model: str = Field(default="gemini-embedding-001")
    llm_timeout_seconds: float = Field(default=20.0, gt=0.5, le=120.0)
    llm_max_tokens: int = Field(default=1024, ge=64, le=8192)
    escalation_confidence_threshold: float = Field(default=0.55, ge=0.0, le=1.0)

    cors_origins: str = Field(default="http://localhost:5173")

    # Omnichannel integrations (outbound delivery stays safely simulated unless enabled)
    outbound_delivery_enabled: bool = Field(default=False)
    evolution_api_url: str = Field(default="")
    evolution_api_key: str = Field(default="")
    evolution_instance: str = Field(default="")
    meta_app_secret: str = Field(default="")
    meta_access_token: str = Field(default="")
    meta_verify_token: str = Field(default="omnisupport_dev_verify_token")
    telegram_bot_token: str = Field(default="")
    telegram_webhook_secret: str = Field(default="")
    telegram_polling_enabled: bool = Field(default=False)
    generic_webhook_secret: str = Field(default="")
    n8n_escalation_webhook_url: str = Field(default="")

    @field_validator("llm_provider")
    @classmethod
    def validate_llm_provider(cls, value: str) -> str:
        """Restrict provider mode to supported options."""
        normalized = value.strip().lower()
        allowed = {"auto", "gemini", "mock"}
        if normalized not in allowed:
            raise ValueError(f"LLM_PROVIDER must be one of {sorted(allowed)}")
        return normalized

    @property
    def cors_origin_list(self) -> list[str]:
        """Return parsed CORS allowed origins."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def gemini_fallback_model_list(self) -> list[str]:
        """Return ordered Gemini fallback model identifiers."""
        return [m.strip() for m in self.gemini_fallback_models.split(",") if m.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
