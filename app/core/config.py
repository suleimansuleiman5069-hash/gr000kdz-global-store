from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    database_url: str = "postgresql+asyncpg://gr000kdz:change-me@localhost:5432/gr000kdz"
    telegram_bot_token: str | None = None
    jwt_signing_key: str = "development-only-key-change-before-deployment"
    minimum_profit_rate: float = Field(default=0.15, ge=0)
    log_level: str = "INFO"


settings = Settings()
