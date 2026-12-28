from cryptography.fernet import Fernet
import pytest

from app.core.config import settings
from app.modules.integrations.service import (
    ProviderError,
    _validate_provider_config,
    decrypt_provider_secret,
    encrypt_provider_secret,
)


def test_openai_compatible_provider_config_uses_allowlisted_https_endpoint():
    result = _validate_provider_config(
        "openai_compatible",
        "production",
        {"api_base_url": "https://api.openai.com/v1", "model": "gpt-4.1-mini"},
    )
    assert result == {
        "api_base_url": "https://api.openai.com/v1",
        "model": "gpt-4.1-mini",
    }


@pytest.mark.parametrize(
    "api_base_url",
    [
        "http://api.openai.com/v1",
        "https://localhost/v1",
        "https://127.0.0.1/v1",
        "https://attacker.example/v1",
        "https://api.openai.com.evil.example/v1",
    ],
)
def test_openai_compatible_provider_rejects_untrusted_endpoints(api_base_url):
    with pytest.raises(ProviderError):
        _validate_provider_config(
            "openai_compatible",
            "production",
            {"api_base_url": api_base_url, "model": "gpt-4.1-mini"},
        )


def test_openai_compatible_provider_rejects_invalid_model_identifier():
    with pytest.raises(ProviderError):
        _validate_provider_config(
            "openai_compatible",
            "production",
            {"api_base_url": "https://api.openai.com/v1", "model": "../secret"},
        )


def test_provider_secret_is_encrypted_and_round_trips(monkeypatch):
    key = Fernet.generate_key().decode("ascii")
    monkeypatch.setattr(settings, "provider_secret_encryption_key", key)
    plaintext = "sk-test-never-store-in-plaintext"
    ciphertext = encrypt_provider_secret(plaintext)
    assert plaintext not in ciphertext
    assert decrypt_provider_secret(ciphertext) == plaintext
