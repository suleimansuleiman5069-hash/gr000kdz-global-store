from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    database_url: str = "postgresql+asyncpg://gr000kdz:change-me@localhost:5432/gr000kdz"
    telegram_bot_token: str | None = None
    jwt_signing_key: str = "development-only-key-change-before-deployment"
    jwt_issuer: str = "gr000kdz-identity"
    jwt_audience: str = "gr000kdz-api"
    minimum_profit_rate: float = Field(default=0.15, ge=0)
    log_level: str = "INFO"

    @field_validator("database_url", mode="before")
    @classmethod
    def normalize_async_database_url(cls, value: str) -> str:
        # Render provides a standard PostgreSQL URL; this app uses asyncpg.
        if value.startswith("postgres://"):
            return value.replace("postgres://", "postgresql+asyncpg://", 1)
        if value.startswith("postgresql://"):
            return value.replace("postgresql://", "postgresql+asyncpg://", 1)
        return value

    @model_validator(mode="after")
    def validate_deployment_secrets(self) -> "Settings":
        if self.app_env.lower() in {"staging", "production"}:
            if (
                self.jwt_signing_key == "development-only-key-change-before-deployment"
                or len(self.jwt_signing_key) < 32
            ):
                raise ValueError(
                    "JWT_SIGNING_KEY must be a unique secret of at least 32 characters "
                    "in staging and production"
                )
            if "change-me" in self.database_url:
                raise ValueError("DATABASE_URL must not contain development credentials")
        return self


settings = Settings()
