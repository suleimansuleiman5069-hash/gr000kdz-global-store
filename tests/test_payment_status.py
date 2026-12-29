from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from cryptography.fernet import Fernet

from app.core import config
from app.core.config import settings
from app.modules.payments import router


@pytest.mark.asyncio
async def test_payment_status_separates_all_provider_gates_and_keeps_checkout_disabled(monkeypatch):
    monkeypatch.setattr(settings, "provider_secret_encryption_key", Fernet.generate_key().decode("ascii"))
    monkeypatch.setattr(settings, "payments_enabled", False)
    monkeypatch.setattr(config, "PAYMENT_LEDGER_POSTING_IMPLEMENTED", True)
    provider = SimpleNamespace(id="provider-id", status="active", environment="production")
    latest_test = SimpleNamespace(status="passed")
    session = AsyncMock()
    session.scalar = AsyncMock(side_effect=[provider, latest_test])
    monkeypatch.setattr(
        router, "get_provider_secret",
        AsyncMock(side_effect=["hidden-api-key", "hidden-ipn-secret"]),
    )
    result = await router.payment_status(session)
    assert result["engine_ready"] is True
    assert result["provider_active"] is True
    assert result["provider_credentials_ready"] is True
    assert result["payments_enabled"] is False
    assert result["live_collection_authorized"] is True
    assert result["checkout"] == "disabled"


@pytest.mark.asyncio
async def test_payment_status_credentials_are_independent_of_provider_activation(monkeypatch):
    monkeypatch.setattr(settings, "provider_secret_encryption_key", Fernet.generate_key().decode("ascii"))
    monkeypatch.setattr(settings, "payments_enabled", True)
    monkeypatch.setattr(config, "PAYMENT_LEDGER_POSTING_IMPLEMENTED", True)
    provider = SimpleNamespace(id="provider-id", status="draft", environment="production")
    latest_test = SimpleNamespace(status="passed")
    session = AsyncMock()
    session.scalar = AsyncMock(side_effect=[provider, latest_test])
    monkeypatch.setattr(
        router, "get_provider_secret",
        AsyncMock(side_effect=["hidden-api-key", "hidden-ipn-secret"]),
    )
    result = await router.payment_status(session)
    assert result["engine_ready"] is True
    assert result["provider_active"] is False
    assert result["provider_credentials_ready"] is True
    assert result["payments_enabled"] is True
    assert result["live_collection_authorized"] is False
    assert result["checkout"] == "disabled"


@pytest.mark.asyncio
async def test_payment_status_fails_closed_when_vault_credentials_or_test_are_unready(monkeypatch):
    monkeypatch.setattr(settings, "provider_secret_encryption_key", "invalid")
    monkeypatch.setattr(settings, "payments_enabled", True)
    monkeypatch.setattr(config, "PAYMENT_LEDGER_POSTING_IMPLEMENTED", True)
    provider = SimpleNamespace(id="provider-id", status="active", environment="production")
    latest_test = SimpleNamespace(status="failed")
    session = AsyncMock()
    session.scalar = AsyncMock(side_effect=[provider, latest_test])
    result = await router.payment_status(session)
    assert result["engine_ready"] is False
    assert result["provider_active"] is True
    assert result["provider_credentials_ready"] is False
    assert result["payments_enabled"] is True
    assert result["live_collection_authorized"] is False
    assert result["checkout"] == "disabled"
