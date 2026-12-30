"""Application configuration loaded from environment variables."""

from functools import lru_cache

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_DEV_JWT_SECRET = "omniclinic_dev_jwt_secret_change_in_prod_32chars"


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

    # Security, Auth & Request Protection
    jwt_secret: str = Field(default=DEFAULT_DEV_JWT_SECRET)
    jwt_expire_minutes: int = Field(default=720, ge=15, le=43200)
    enforce_auth: bool = Field(default=False)
    rate_limit_per_minute: int = Field(default=180, ge=10, le=50000)
    request_timeout_seconds: float = Field(default=30.0, gt=1.0, le=300.0)
    max_upload_bytes: int = Field(default=1_048_576, ge=1024, le=10_485_760)
    allow_private_webhook_urls: bool = Field(default=True)

    # n8n Automation
    n8n_base_url: str = Field(default="http://localhost")
    n8n_api_key: str = Field(default="")

    # Database & Connection Pool
    database_url: str = Field(
        default="postgresql+asyncpg://omnisupport:omnisupport_dev_only@localhost:5433/omnisupport"
    )
    db_pool_size: int = Field(default=10, ge=1, le=100)
    db_max_overflow: int = Field(default=20, ge=0, le=200)
    db_pool_timeout_seconds: float = Field(default=30.0, gt=0.5, le=120.0)
    db_pool_recycle_seconds: int = Field(default=1800, ge=60, le=86400)

    # Redis & Distributed Caching
    redis_url: str = Field(default="redis://localhost:6380/0")
    redis_socket_timeout_seconds: float = Field(default=1.5, gt=0.1, le=30.0)
    redis_cache_ttl_seconds: int = Field(default=60, ge=5, le=3600)

    # AI Provider & Resilience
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
    llm_max_retries: int = Field(default=2, ge=0, le=5)
    max_concurrent_llm_calls: int = Field(default=16, ge=1, le=256)
    circuit_breaker_failure_threshold: int = Field(default=5, ge=2, le=50)
    circuit_breaker_recovery_seconds: float = Field(default=30.0, gt=1.0, le=600.0)
    escalation_confidence_threshold: float = Field(default=0.55, ge=0.0, le=1.0)

    # Observability
    otel_service_name: str = Field(default="omniclinic-ai-backend")
    otel_exporter_otlp_endpoint: str = Field(default="")
    metrics_enabled: bool = Field(default=True)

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

    @model_validator(mode="after")
    def validate_production_invariants(self) -> "Settings":
        """Enforce non-negotiable security invariants in production environments."""
        if self.app_env.strip().lower() == "production":
            if self.jwt_secret == DEFAULT_DEV_JWT_SECRET or len(self.jwt_secret.strip()) < 32:
                raise ValueError(
                    "Production deployment requires a non-default JWT_SECRET >= 32 characters."
                )
            if "*" in self.cors_origin_list:
                raise ValueError("Wildcard '*' is forbidden in CORS_ORIGINS in production.")
        return self

    @property
    def effective_enforce_auth(self) -> bool:
        """Return True when strict JWT/RBAC enforcement is active."""
        return self.enforce_auth or self.app_env.strip().lower() == "production"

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
