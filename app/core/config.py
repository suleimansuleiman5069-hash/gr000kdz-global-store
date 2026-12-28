import pydantic
import pydantic_settings

# Double-entry capture and refund journals are implemented and covered by PostgreSQL integration tests.
PAYMENT_LEDGER_POSTING_IMPLEMENTED: bool = True


class Settings(pydantic_settings.BaseSettings):
    model_config = pydantic_settings.SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)

    app_env: str = "development"
    database_url: str = ""
    telegram_bot_token: str | None = None
    telegram_channel_username: str | None = None
    channel_publishing_enabled: bool = False
    telegram_webhook_secret: str | None = None
    admin_telegram_bot_token: str | None = None
    admin_telegram_mode: str = pydantic.Field(default="webhook", pattern="^(webhook|polling)$")
    admin_telegram_webhook_secret: str | None = None
    admin_mfa_encryption_key: str | None = None
    provider_secret_encryption_key: str | None = None
    public_api_base_url: str | None = None
    admin_bootstrap_token: str | None = None
    admin_api_key: str | None = None
    jwt_signing_key: str | None = None
    cors_allowed_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    minimum_profit_rate: float = pydantic.Field(default=0.15, gt=0, lt=1)
    log_level: str = "INFO"

    # Payments (NOWPayments)
    payments_enabled: bool = False
    supplier_dispatch_enabled: bool = False
    digital_delivery_enabled: bool = False
    nowpayments_api_key: str | None = None
    nowpayments_ipn_secret: str | None = None
    nowpayments_api_url: str = "https://api.nowpayments.io/v1"
    nowpayments_ipn_callback_url: str | None = None
    payment_success_url: str | None = None
    payment_cancel_url: str | None = None

    @property
    def cors_origins(self) -> list[str]:
        origins = [origin.strip() for origin in self.cors_allowed_origins.split(",") if origin.strip()]
        if self.app_env == "production" and "*" in origins:
            raise ValueError("Production CORS must contain exact trusted origins; wildcard is forbidden")
        return origins

    @property
    def payments_ready(self) -> bool:
        """Require the global kill switch and an explicitly verified ledger integration gate."""
        return bool(
            self.payments_enabled
            and PAYMENT_LEDGER_POSTING_IMPLEMENTED
        )


settings = Settings()
