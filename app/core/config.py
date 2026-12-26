from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)

    app_env: str = "development"
    database_url: str = ""
    telegram_bot_token: str | None = None
    telegram_webhook_secret: str | None = None
    admin_api_key: str | None = None
    jwt_signing_key: str | None = None
    cors_allowed_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    minimum_profit_rate: float = Field(default=0.15, ge=0)
    log_level: str = "INFO"

    @property
    def cors_origins(self) -> list[str]:
        origins = [origin.strip() for origin in self.cors_allowed_origins.split(",") if origin.strip()]
        if self.app_env == "production" and (not origins or "*" in origins):
            raise ValueError("Production CORS must contain exact trusted origins; wildcard is forbidden")
        return origins


settings = Settings()
