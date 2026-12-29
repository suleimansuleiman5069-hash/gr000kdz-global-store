from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

import app.modules.admin.bot as admin_bot
from app.modules.admin.bot import _provider_status_fields


def _provider(*, environment: str = "production", status: str = "active"):
    return SimpleNamespace(
        adapter_code="nowpayments",
        category="payment",
        environment=environment,
        status=status,
    )


def test_provider_status_separates_credentials_readiness_engine_and_collection_authorization():
    result = _provider_status_fields(
        _provider(environment="production", status="active"),
        secret_names={"API_KEY", "IPN_SECRET"},
        test_status="passed",
        payments_enabled=False,
    )

    assert result == {
        "credentials": "complete",
        "readiness": "ready",
        "engine": "disabled",
        "live_collection": "authorized",
    }


def test_tested_production_provider_is_not_live_authorized_until_activation():
    result = _provider_status_fields(
        _provider(environment="production", status="tested"),
        secret_names={"API_KEY", "IPN_SECRET"},
        test_status="passed",
        payments_enabled=True,
    )

    assert result == {
        "credentials": "complete",
        "readiness": "ready",
        "engine": "enabled",
        "live_collection": "not-authorized",
    }


def test_sandbox_provider_never_reports_live_collection_authorization():
    result = _provider_status_fields(
        _provider(environment="sandbox", status="active"),
        secret_names={"API_KEY"},
        test_status="failed",
        payments_enabled=True,
    )

    assert result == {
        "credentials": "missing",
        "readiness": "not-ready",
        "engine": "enabled",
        "live_collection": "not-applicable-sandbox",
    }


def test_active_provider_with_failed_latest_test_is_not_live_authorized():
    result = _provider_status_fields(
        _provider(environment="production", status="active"),
        secret_names={"API_KEY", "IPN_SECRET"},
        test_status="failed",
        payments_enabled=True,
    )

    assert result == {
        "credentials": "complete",
        "readiness": "not-ready",
        "engine": "enabled",
        "live_collection": "not-authorized",
    }


@pytest.mark.asyncio
async def test_sensitive_admin_command_aborts_when_telegram_delete_fails(monkeypatch):
    class DeleteFailure(Exception):
        pass

    monkeypatch.setattr(admin_bot, "TelegramAPIError", DeleteFailure)
    message = SimpleNamespace(
        delete=AsyncMock(side_effect=DeleteFailure()),
        answer=AsyncMock(),
    )

    deleted = await admin_bot._delete_sensitive_admin_message(
        message, "Sensitive command was not accepted."
    )

    assert deleted is False
    message.answer.assert_awaited_once_with("Sensitive command was not accepted.")


@pytest.mark.asyncio
async def test_sensitive_admin_command_continues_only_after_successful_delete():
    message = SimpleNamespace(delete=AsyncMock(), answer=AsyncMock())

    deleted = await admin_bot._delete_sensitive_admin_message(
        message, "Sensitive command was not accepted."
    )

    assert deleted is True
    message.delete.assert_awaited_once()
    message.answer.assert_not_awaited()
