from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from cryptography.fernet import Fernet

from app.core import config
from app.core.config import settings
from app.modules.payments import router


@pytest.mark.asyncio
async def test_payment_status_separates_engine_provider_switch_and_live_authorization(monkeypatch):
    monkeypatch.setattr(settings, "provider_secret_encryption_key", Fernet.generate_key().decode("ascii"))
    monkeypatch.setattr(settings, "payments_enabled", False)
    monkeypatch.setattr(config, "PAYMENT_LEDGER_POSTING_IMPLEMENTED", True)
    provider = SimpleNamespace(status="active", environment="production")
    session = AsyncMock()
    session.scalar.return_value = provider
    monkeypatch.setattr(
        router, "get_active_nowpayments_runtime",
        AsyncMock(return_value={"api_key": "hidden", "ipn_secret": "hidden"}),
    )

    result = await router.payment_status(session)

    assert result["engine_ready"] is True
    assert result["provider_active"] is True
    assert result["provider_credentials_ready"] is True
    assert result["payments_enabled"] is False
    assert result["live_collection_authorized"] is True
    assert result["checkout"] == "disabled"


@pytest.mark.asyncio
async def test_payment_status_fails_closed_when_vault_or_provider_is_unready(monkeypatch):
    monkeypatch.setattr(settings, "provider_secret_encryption_key", "invalid")
    monkeypatch.setattr(settings, "payments_enabled", True)
    monkeypatch.setattr(config, "PAYMENT_LEDGER_POSTING_IMPLEMENTED", True)
    session = AsyncMock()
    session.scalar.return_value = SimpleNamespace(status="draft", environment="production")
    monkeypatch.setattr(
        router, "get_active_nowpayments_runtime",
        AsyncMock(return_value=None),
    )

    result = await router.payment_status(session)

    assert result["engine_ready"] is False
    assert result["provider_active"] is False
    assert result["provider_credentials_ready"] is False
    assert result["payments_enabled"] is True
    assert result["live_collection_authorized"] is False
    assert result["checkout"] == "disabled"
