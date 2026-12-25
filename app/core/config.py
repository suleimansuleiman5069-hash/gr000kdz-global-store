from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    database_url: str = "postgresql+asyncpg://gr000kdz:change-me@localhost:5432/gr000kdz"
    telegram_bot_token: str | None = None
    jwt_signing_key: str = "development-only-key-change-before-deployment"
    minimum_profit_rate: float = Field(default=0.15, ge=0, le=1)
    log_level: str = "INFO"

    # Security & ops
    cors_origins: str = ""  # comma-separated; empty = no CORS in prod
    rate_limit_per_minute: int = Field(default=60, ge=1)
    idempotency_ttl_seconds: int = Field(default=86400, ge=60)

    # Payment placeholders (never hardcode secrets)
    nowpayments_api_key: str | None = None
    nowpayments_ipn_secret: str | None = None

    @field_validator("app_env")
    @classmethod
    def normalize_env(cls, v: str) -> str:
        return v.lower().strip()

    @property
    def is_production(self) -> bool:
        return self.app_env in {"production", "prod"}

    def require_production_secrets(self) -> None:
        """Call at startup in production to fail-fast on weak config."""
        if not self.is_production:
            return
        if self.jwt_signing_key.startswith("development") or len(self.jwt_signing_key) < 32:
            raise RuntimeError("JWT_SIGNING_KEY must be a strong secret in production")
        if "change-me" in self.database_url:
            raise RuntimeError("DATABASE_URL must not use default credentials in production")


settings = Settings()
