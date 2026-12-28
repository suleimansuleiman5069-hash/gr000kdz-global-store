from cryptography.fernet import Fernet
import pytest

from app.core.config import settings
from app.modules.integrations.service import (
    ProviderError,
    _validate_provider_config,
    decrypt_provider_secret,
    encrypt_provider_secret,
)


def test_provider_secret_vault_encrypts_and_decrypts(monkeypatch):
    monkeypatch.setattr(settings, "provider_secret_encryption_key", Fernet.generate_key().decode())
    encrypted = encrypt_provider_secret("NOWPAYMENTS_API_KEY_VALUE")
    assert encrypted != "NOWPAYMENTS_API_KEY_VALUE"
    assert decrypt_provider_secret(encrypted) == "NOWPAYMENTS_API_KEY_VALUE"


def test_provider_secret_vault_rejects_invalid_ciphertext(monkeypatch):
    monkeypatch.setattr(settings, "provider_secret_encryption_key", Fernet.generate_key().decode())
    with pytest.raises(ProviderError):
        decrypt_provider_secret("not-a-valid-fernet-token")


def test_nowpayments_provider_url_is_pinned_to_environment(monkeypatch):
    monkeypatch.setattr(settings, "public_api_base_url", "https://api.gr000kdz.example")
    config = _validate_provider_config(
        "nowpayments", "sandbox",
        {"api_base_url": "https://api-sandbox.nowpayments.io/v1"},
    )
    assert config["api_base_url"] == "https://api-sandbox.nowpayments.io/v1"
    assert config["ipn_callback_url"] == "https://api.gr000kdz.example/payments/ipn"
    with pytest.raises(ProviderError):
        _validate_provider_config(
            "nowpayments", "sandbox",
            {
                "api_base_url": "https://api-sandbox.nowpayments.io/v1",
                "ipn_callback_url": "https://attacker.example/collect",
            },
        )
    with pytest.raises(ProviderError):
        _validate_provider_config(
            "nowpayments", "production",
            {"api_base_url": "https://attacker.example/v1"},
        )
