from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: str = "development"
    database_url: str = "postgresql+asyncpg://gr000kdz:change-me@postgres:5432/gr000kdz"
    telegram_bot_token: str | None = None
    nowpayments_api_key: str | None = None
    nowpayments_ipn_secret: str | None = None
    jwt_signing_key: str | None = None
    minimum_profit_rate: float = Field(default=0.15, ge=0, lt=1)
    log_level: str = "INFO"

    @model_validator(mode="after")
    def validate_production_configuration(self) -> "Settings":
        if self.app_env.lower() == "production":
            if not self.database_url or "change-me" in self.database_url.lower():
                raise ValueError("DATABASE_URL must be configured in production")
            if not self.jwt_signing_key or len(self.jwt_signing_key) < 32:
                raise ValueError("JWT_SIGNING_KEY must contain at least 32 characters in production")
        if bool(self.nowpayments_api_key) != bool(self.nowpayments_ipn_secret):
            raise ValueError(
                "NOWPAYMENTS_API_KEY and NOWPAYMENTS_IPN_SECRET must be configured together"
            )
        return self


settings = Settings()
