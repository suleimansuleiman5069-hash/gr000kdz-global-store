import pytest

from app.core.config import Settings


def test_production_settings_reject_default_credentials() -> None:
    with pytest.raises(ValueError, match="JWT_SIGNING_KEY"):
        Settings(app_env="production")


def test_production_settings_accept_explicit_strong_configuration() -> None:
    settings = Settings(
        app_env="production",
        database_url="postgresql+asyncpg://store:secure-db-host:5432/store",
        jwt_signing_key="a" * 48,
    )
    assert settings.app_env == "production"


def test_production_settings_reject_local_database() -> None:
    with pytest.raises(ValueError, match="DATABASE_URL"):
        Settings(
            app_env="production",
            database_url="postgresql+asyncpg://store:secure-db-host:5432/store",
            jwt_signing_key="a" * 48,
        )
