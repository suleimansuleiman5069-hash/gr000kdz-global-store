from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    database_url: str = "postgresql+asyncpg://gr000kdz:change-me@localhost:5432/gr000kdz"
    telegram_bot_token: str | None = None
    jwt_signing_key: str = "development-only-key-change-before-deployment"
    minimum_profit_rate: float = Field(default=0.15, ge=0)
    log_level: str = "INFO"

    @model_validator(mode="after")
    def validate_production_settings(self) -> "Settings":
        if self.app_env.lower() == "production":
            if (
                self.jwt_signing_key == "development-only-key-change-before-deployment"
                or len(self.jwt_signing_key) < 32
            ):
                raise ValueError(
                    "production requires a non-default JWT_SIGNING_KEY of at least 32 characters"
                )
            if "change-me" in self.database_url or "localhost" in self.database_url:
                raise ValueError(
                    "production requires an explicitly configured non-local DATABASE_URL"
                )
        return self


settings = Settings()
